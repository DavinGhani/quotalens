"""CLI utility to configure, seed, and verify QuotaLens LIVE integrations.

Supports:
  --check                   Check .env connectivity for Turso, Gemini, HubSpot, Discord.
  --seed-turso              Apply migrations and seed 200 deals into the configured DB.
  --setup-hubspot           Create QuotaLens custom deal properties in HubSpot CRM v3.
  --link-deals N            Create & link top N High Risk deals in HubSpot (default: 5).
  --test-live-sync DEAL_ID  Run an end-to-end LIVE test (Gemini + HubSpot + Discord).

Never prints raw secrets or tokens to stdout.
"""

from __future__ import annotations

import argparse
import asyncio
from datetime import datetime, timezone
from pathlib import Path
import sys
from typing import Any

import httpx

_REPO_ROOT = Path(__file__).resolve().parents[1]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from backend.core.config import Settings, get_settings
from backend.core.sanitizer import contains_forbidden_dash, sanitize_text
from backend.db.seed import seed_database
from backend.db.turso_client import TursoClient, create_db_client
from backend.ml_runtime.business_mapper import translate_driver_summary
from backend.services.discord_service import escalate_deal_to_discord
from backend.services.gemini_service import generate_rescue_plan
from backend.services.hubspot_service import (
    _hubspot_dealstage_for_crm_stage,
    sync_deal_to_hubspot,
)

HUBSPOT_CUSTOM_PROPERTIES: list[dict[str, Any]] = [
    {
        "name": "ml_win_probability",
        "label": "ML Win Probability",
        "type": "number",
        "fieldType": "number",
        "groupName": "dealinformation",
        "description": "Calibrated LightGBM + Platt win probability (0.0 to 1.0) synced by QuotaLens.",
    },
    {
        "name": "risk_tier",
        "label": "QuotaLens Risk Tier",
        "type": "string",
        "fieldType": "text",
        "groupName": "dealinformation",
        "description": "Deal risk classification (High Risk, Watchlist, Healthy) synced by QuotaLens.",
    },
    {
        "name": "top_risk_driver",
        "label": "Top ML Risk Driver",
        "type": "string",
        "fieldType": "text",
        "groupName": "dealinformation",
        "description": "Primary TreeSHAP feature driving deal risk, synced by QuotaLens.",
    },
]


def _status_line(name: str, ok: bool, detail: str) -> str:
    tag = "OK" if ok else "WARN"
    return f"[{tag:<4}] {name:<14}: {detail}"


async def check_all(settings: Settings) -> None:
    print(f"QuotaLens Integration Check (INTEGRATION_MODE={settings.integration_mode})")
    print("-" * 72)

    # 1. Database (Turso Cloud or Local SQLite)
    db = create_db_client(settings)
    try:
        row = await db.fetch_one("SELECT COUNT(*) AS cnt FROM deals")
        cnt = int(row["cnt"]) if row else 0
        target = f"Local SQLite ({db.sqlite_path})" if db.is_local else f"Turso Cloud ({db.pipeline_url})"
        print(_status_line("Database", True, f"{target} | {cnt} deals found"))
    except Exception as exc:
        print(_status_line("Database", False, f"Connection or schema check failed: {exc}"))
    finally:
        await db.close()

    async with httpx.AsyncClient(timeout=settings.external_http_timeout_seconds) as client:
        # 2. Google Gemini API
        if not settings.gemini_api_key.strip():
            print(_status_line("Gemini API", False, "GEMINI_API_KEY not set (will use rule_based_fallback)"))
        else:
            url = (
                f"{settings.gemini_api_base_url.rstrip('/')}/models/"
                f"{settings.gemini_model}"
            )
            try:
                resp = await client.get(url, headers={"x-goog-api-key": settings.gemini_api_key})
                if resp.status_code == 200:
                    print(_status_line("Gemini API", True, f"Model '{settings.gemini_model}' reachable (HTTP 200)"))
                else:
                    print(_status_line("Gemini API", False, f"HTTP {resp.status_code}: {resp.text[:140]}"))
            except httpx.HTTPError as exc:
                print(_status_line("Gemini API", False, f"Request failed: {exc}"))

        # 3. HubSpot CRM v3
        if not settings.hubspot_access_token.strip():
            print(_status_line("HubSpot CRM", False, "HUBSPOT_ACCESS_TOKEN not set"))
        else:
            headers = {"Authorization": f"Bearer {settings.hubspot_access_token}"}
            base = settings.hubspot_api_base_url.rstrip("/")
            try:
                resp = await client.get(f"{base}/crm/v3/objects/deals?limit=1", headers=headers)
                if resp.status_code == 200:
                    missing_props: list[str] = []
                    for prop in HUBSPOT_CUSTOM_PROPERTIES:
                        p_resp = await client.get(
                            f"{base}/crm/v3/properties/deals/{prop['name']}",
                            headers=headers,
                        )
                        if p_resp.status_code != 200:
                            missing_props.append(prop["name"])
                    if missing_props:
                        print(
                            _status_line(
                                "HubSpot CRM",
                                False,
                                f"Token valid, missing custom properties: {', '.join(missing_props)} "
                                "(run --setup-hubspot)",
                            )
                        )
                    else:
                        print(
                            _status_line(
                                "HubSpot CRM",
                                True,
                                "Token valid and all 3 QuotaLens deal properties exist",
                            )
                        )
                else:
                    print(_status_line("HubSpot CRM", False, f"HTTP {resp.status_code}: {resp.text[:140]}"))
            except httpx.HTTPError as exc:
                print(_status_line("HubSpot CRM", False, f"Request failed: {exc}"))

        # 4. Discord Webhook
        if not settings.discord_webhook_url.strip():
            print(_status_line("Discord", False, "DISCORD_WEBHOOK_URL not set"))
        else:
            try:
                resp = await client.get(settings.discord_webhook_url.strip())
                if resp.status_code == 200:
                    data = resp.json()
                    hook_name = sanitize_text(str(data.get("name") or "Webhook"))
                    print(_status_line("Discord", True, f"Webhook verified: '{hook_name}' (HTTP 200)"))
                else:
                    print(_status_line("Discord", False, f"HTTP {resp.status_code}: {resp.text[:140]}"))
            except httpx.HTTPError as exc:
                print(_status_line("Discord", False, f"Request failed: {exc}"))


async def run_seed(settings: Settings) -> None:
    db = create_db_client(settings)
    try:
        count = await seed_database(db=db)
        target = db.sqlite_path if db.is_local else db.pipeline_url
        print(_status_line("Seed", True, f"Applied migrations and seeded {count} deals into {target}"))
    finally:
        await db.close()


async def setup_hubspot(settings: Settings, link_deals: int) -> None:
    token = settings.hubspot_access_token.strip()
    if not token:
        print(_status_line("HubSpot Setup", False, "Set HUBSPOT_ACCESS_TOKEN in .env first."))
        return

    base = settings.hubspot_api_base_url.rstrip("/")
    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
    }

    async with httpx.AsyncClient(timeout=settings.external_http_timeout_seconds) as client:
        for prop in HUBSPOT_CUSTOM_PROPERTIES:
            resp = await client.post(
                f"{base}/crm/v3/properties/deals",
                headers=headers,
                json=prop,
            )
            if resp.status_code == 201:
                print(_status_line("HS Property", True, f"Created deal property '{prop['name']}'"))
            elif resp.status_code == 409:
                print(_status_line("HS Property", True, f"Property '{prop['name']}' already exists"))
            else:
                print(
                    _status_line(
                        "HS Property",
                        False,
                        f"Failed creating '{prop['name']}' (HTTP {resp.status_code}): {resp.text[:180]}",
                    )
                )
                return

        if link_deals <= 0:
            return

        db = create_db_client(settings)
        try:
            rows = await db.fetch_all(
                """
                SELECT * FROM deals
                WHERE hubspot_deal_id IS NULL OR TRIM(hubspot_deal_id) = ''
                ORDER BY
                    CASE WHEN risk_tier = 'High Risk' THEN 1 ELSE 0 END DESC,
                    (amount_usd * (1.0 - ml_win_probability)) DESC
                LIMIT ?
                """.strip(),
                [link_deals],
            )
            if not rows:
                print(_status_line("HS Link", True, "Top deals already have hubspot_deal_id assigned."))
                return

            now_iso = datetime.now(timezone.utc).isoformat()
            for deal in rows:
                props = {
                    "dealname": sanitize_text(str(deal["deal_name"])),
                    "amount": str(round(float(deal["amount_usd"]), 2)),
                    "closedate": str(deal["expected_close_date"]),
                    "pipeline": "default",
                    "dealstage": _hubspot_dealstage_for_crm_stage(str(deal["crm_stage"])),
                    "ml_win_probability": round(float(deal["ml_win_probability"]), 4),
                    "risk_tier": sanitize_text(str(deal["risk_tier"])),
                    "top_risk_driver": translate_driver_summary(str(deal["top_risk_driver"])),
                }
                c_resp = await client.post(
                    f"{base}/crm/v3/objects/deals",
                    headers=headers,
                    json={"properties": props},
                )
                if c_resp.status_code in (200, 201):
                    hs_id = str(c_resp.json()["id"])
                    await db.execute(
                        "UPDATE deals SET hubspot_deal_id = ?, updated_at = ? WHERE deal_id = ?",
                        [hs_id, now_iso, deal["deal_id"]],
                    )
                    print(
                        _status_line(
                            "HS Link",
                            True,
                            f"{deal['deal_id']} ({deal['company_name']}) -> HubSpot Deal ID {hs_id}",
                        )
                    )
                else:
                    print(
                        _status_line(
                            "HS Link",
                            False,
                            f"Failed creating {deal['deal_id']} (HTTP {c_resp.status_code}): {c_resp.text[:160]}",
                        )
                    )
        finally:
            await db.close()


async def run_live_smoke_test(settings: Settings, deal_id: str) -> None:
    db: TursoClient = create_db_client(settings)
    try:
        deal = await db.fetch_one("SELECT * FROM deals WHERE deal_id = ?", [deal_id])
        if deal is None:
            print(_status_line("Live Test", False, f"Deal '{deal_id}' not found in database."))
            return

        print(f"Running LIVE end-to-end verification for {deal_id} ({deal['company_name']})")
        print("-" * 72)

        # 1. Gemini Rescue Playbook
        plan = await generate_rescue_plan(db, deal, force_regenerate=True, settings=settings)
        clean_ok = not contains_forbidden_dash(plan)
        print(
            _status_line(
                "Gemini Plan",
                plan.provider != "rule_based_fallback" and clean_ok,
                f"provider={plan.provider} | steps={len(plan.ae_action_steps)} | clean_typography={clean_ok}",
            )
        )

        # Force LIVE settings instance for explicit smoke testing when credentials exist
        live_cfg = settings.model_copy(update={"integration_mode": "LIVE"})

        # 2. HubSpot Live Sync
        if live_cfg.hubspot_access_token.strip():
            hs_res = await sync_deal_to_hubspot(
                db, deal, include_rescue_task=True, settings=live_cfg
            )
            print(
                _status_line(
                    "HubSpot Sync",
                    hs_res.status in {"SYNCED", "DUPLICATE_SKIPPED"},
                    f"status={hs_res.status} | http={hs_res.http_status} | "
                    f"hs_deal_id={hs_res.payload.get('hubspot_deal_id')} | key={hs_res.idempotency_key}",
                )
            )
        else:
            print(_status_line("HubSpot Sync", False, "Skipped (HUBSPOT_ACCESS_TOKEN not set)"))

        # 3. Discord Live Escalation
        if live_cfg.discord_webhook_url.strip():
            dc_res = await escalate_deal_to_discord(
                db,
                deal,
                note="Live integration verification from QuotaLens Deal Desk.",
                settings=live_cfg,
            )
            print(
                _status_line(
                    "Discord Alert",
                    dc_res.status in {"SENT", "DUPLICATE_SKIPPED"},
                    f"status={dc_res.status} | http={dc_res.http_status} | key={dc_res.idempotency_key}",
                )
            )
        else:
            print(_status_line("Discord Alert", False, "Skipped (DISCORD_WEBHOOK_URL not set)"))
    finally:
        await db.close()


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Configure, seed, and verify QuotaLens LIVE integrations."
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="Verify database, Gemini, HubSpot, and Discord configuration and connectivity.",
    )
    parser.add_argument(
        "--seed-turso",
        action="store_true",
        help="Run migrations and seed 200 active deals into the configured database.",
    )
    parser.add_argument(
        "--setup-hubspot",
        action="store_true",
        help="Create the 3 QuotaLens custom deal properties in HubSpot CRM v3.",
    )
    parser.add_argument(
        "--link-deals",
        type=int,
        default=5,
        help="Number of top High Risk deals to create & link when running --setup-hubspot (default: 5).",
    )
    parser.add_argument(
        "--test-live-sync",
        default="",
        metavar="DEAL_ID",
        help="Run end-to-end LIVE verification (Gemini + HubSpot + Discord) on a deal (e.g. RP-1001).",
    )
    args = parser.parse_args()

    if not any([args.check, args.seed_turso, args.setup_hubspot, args.test_live_sync]):
        parser.print_help()
        return

    settings = get_settings()

    if args.seed_turso:
        asyncio.run(run_seed(settings))
    if args.setup_hubspot:
        asyncio.run(setup_hubspot(settings, link_deals=args.link_deals))
    if args.check:
        asyncio.run(check_all(settings))
    if args.test_live_sync:
        asyncio.run(run_live_smoke_test(settings, deal_id=args.test_live_sync.strip()))


if __name__ == "__main__":
    main()
