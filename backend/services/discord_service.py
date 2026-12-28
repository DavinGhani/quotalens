"""Idempotent Discord Webhook escalation service with Dual-Mode (DRY_RUN / LIVE).

Formats a Discord Rich Embed alert card containing company name, deal_id, deal
value (USD), calibrated win probability, risk tier, Top 2 SHAP risk drivers, and
an optional AE escalation note, then logs every dispatch in sync_audit_logs.
"""

from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
from typing import Any, Mapping, Sequence

import httpx

from backend.core.config import Settings, get_settings
from backend.core.sanitizer import sanitize_payload, sanitize_text
from backend.db.turso_client import TursoClient
from backend.ml_runtime.business_mapper import map_shap_drivers
from backend.ml_runtime.feature_builder import get_feature_schema
from backend.ml_runtime.tree_engine import get_tree_engine
from backend.schemas.integrations import DiscordEscalateResponse
from backend.services.gemini_service import select_top_risk_drivers

DISCORD_SUCCESS_STATUSES = frozenset({"SENT", "SYNCED", "DRY_RUN_LOGGED"})

RISK_TIER_EMBED_COLORS: dict[str, int] = {
    "High Risk": 0xDC2626,
    "Watchlist": 0xD97706,
    "Healthy": 0x059669,
}


def compute_discord_idempotency_key(
    deal_id: str,
    ml_win_probability: float,
    risk_tier: str,
    note: str | None = None,
) -> str:
    """Compute deterministic 24-char SHA-256 idempotency key for Discord escalation."""
    normalized_note = sanitize_text((note or "").strip())
    raw = (
        f"discord:{deal_id}:{round(float(ml_win_probability), 3)}:"
        f"{risk_tier}:{normalized_note}"
    )
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:24]


def _build_discord_embed_payload(
    deal: Mapping[str, Any],
    top2_drivers: Sequence[Mapping[str, Any]],
    *,
    note: str | None,
    timestamp_iso: str,
) -> dict[str, Any]:
    deal_id = str(deal["deal_id"])
    company_name = sanitize_text(str(deal["company_name"]))
    owner_name = sanitize_text(str(deal["owner_name"]))
    region = sanitize_text(str(deal["region"]))
    crm_stage = sanitize_text(str(deal["crm_stage"]))
    crm_weight_pct = float(deal["crm_stage_weight"]) * 100.0
    amount_usd = float(deal["amount_usd"])
    prob_pct = float(deal["ml_win_probability"]) * 100.0
    risk_tier = sanitize_text(str(deal["risk_tier"]))

    driver_lines = [
        f"- {sanitize_text(str(driver['business_sentence']))}" for driver in top2_drivers[:2]
    ]
    drivers_text = "\n".join(driver_lines) if driver_lines else f"- {deal['top_risk_driver']}"

    fields: list[dict[str, Any]] = [
        {"name": "Deal ID", "value": deal_id, "inline": True},
        {"name": "Deal Value (USD)", "value": f"${amount_usd:,.0f}", "inline": True},
        {"name": "ML Win Probability", "value": f"{prob_pct:.1f}%", "inline": True},
        {"name": "Risk Tier", "value": risk_tier, "inline": True},
        {"name": "CRM Stage", "value": f"{crm_stage} ({crm_weight_pct:.0f}%)", "inline": True},
        {"name": "AE Owner", "value": f"{owner_name} ({region})", "inline": True},
        {"name": "Top 2 SHAP Risk Drivers", "value": drivers_text, "inline": False},
    ]

    clean_note = sanitize_text((note or "").strip())
    if clean_note:
        fields.append({"name": "AE Escalation Note", "value": clean_note, "inline": False})

    embed = {
        "title": f"[{risk_tier}] {company_name} ({deal_id})",
        "description": (
            f"Pipeline risk alert for {deal['deal_name']} via {deal['route_to_market']}."
        ),
        "color": RISK_TIER_EMBED_COLORS.get(risk_tier, 0x2563EB),
        "fields": fields,
        "footer": {"text": "QuotaLens Pipeline Intelligence | #revops-deal-desk"},
        "timestamp": timestamp_iso,
    }

    payload = {
        "username": "QuotaLens Deal Desk",
        "content": (
            f"Deal Desk Escalation: {company_name} ({deal_id}) | "
            f"${amount_usd:,.0f} | ML Win Prob {prob_pct:.1f}% ({risk_tier})"
        ),
        "embeds": [embed],
    }
    return sanitize_payload(payload)


async def _upsert_discord_audit_log(
    db: TursoClient,
    *,
    existing_id: int | None,
    idempotency_key: str,
    deal_id: str,
    execution_mode: str,
    status: str,
    http_status: int | None,
    payload: Mapping[str, Any],
    response_summary: str,
    created_at: str,
) -> None:
    payload_json = json.dumps(payload, ensure_ascii=False)
    clean_summary = sanitize_text(response_summary)

    if existing_id is not None:
        await db.execute(
            """
            UPDATE sync_audit_logs
            SET execution_mode = ?,
                status = ?,
                http_status = ?,
                payload_json = ?,
                response_summary = ?,
                created_at = ?
            WHERE id = ?
            """.strip(),
            [
                execution_mode,
                status,
                http_status,
                payload_json,
                clean_summary,
                created_at,
                existing_id,
            ],
        )
        return

    await db.execute(
        """
        INSERT INTO sync_audit_logs (
            idempotency_key,
            deal_id,
            target_system,
            action_type,
            execution_mode,
            status,
            http_status,
            payload_json,
            response_summary,
            created_at
        ) VALUES (?, ?, 'discord', 'deal_risk_escalation', ?, ?, ?, ?, ?, ?)
        """.strip(),
        [
            idempotency_key,
            deal_id,
            execution_mode,
            status,
            http_status,
            payload_json,
            clean_summary,
            created_at,
        ],
    )


async def _dispatch_discord_live(
    payload: Mapping[str, Any],
    *,
    settings: Settings,
    http_client: httpx.AsyncClient | None = None,
) -> tuple[str, int | None, str]:
    webhook_url = settings.discord_webhook_url.strip()
    if not webhook_url:
        return (
            "FAILED",
            None,
            "DISCORD_WEBHOOK_URL is not configured for LIVE mode.",
        )

    try:
        if http_client is not None:
            response = await http_client.post(
                webhook_url,
                json=payload,
                timeout=settings.external_http_timeout_seconds,
            )
        else:
            async with httpx.AsyncClient(timeout=settings.external_http_timeout_seconds) as client:
                response = await client.post(webhook_url, json=payload)

        if 200 <= response.status_code < 300:
            return (
                "SENT",
                response.status_code,
                f"Escalation card sent to Discord webhook (HTTP {response.status_code}).",
            )
        return (
            "FAILED",
            response.status_code,
            f"Discord webhook rejected payload (HTTP {response.status_code}): {response.text[:200]}",
        )
    except httpx.TimeoutException:
        return ("FAILED", 504, "Discord webhook request timed out.")
    except httpx.HTTPError as exc:
        return ("FAILED", None, f"Failed to send Discord webhook: {exc}")


async def escalate_deal_to_discord(
    db: TursoClient,
    deal: Mapping[str, Any],
    *,
    note: str | None = None,
    settings: Settings | None = None,
    http_client: httpx.AsyncClient | None = None,
) -> DiscordEscalateResponse:
    """Escalate a high-risk deal to Discord #revops-deal-desk with idempotency and audit log."""
    cfg = settings or get_settings()
    deal_id = str(deal["deal_id"])
    prob = float(deal["ml_win_probability"])
    risk_tier = sanitize_text(str(deal["risk_tier"]))

    idem_key = compute_discord_idempotency_key(
        deal_id=deal_id,
        ml_win_probability=prob,
        risk_tier=risk_tier,
        note=note,
    )

    existing = await db.fetch_one(
        "SELECT * FROM sync_audit_logs WHERE idempotency_key = ? LIMIT 1",
        [idem_key],
    )
    if existing is not None and str(existing["status"]) in DISCORD_SUCCESS_STATUSES:
        cached_payload = sanitize_payload(json.loads(str(existing["payload_json"])))
        return DiscordEscalateResponse(
            deal_id=deal_id,
            execution_mode=str(existing["execution_mode"]),  # type: ignore[arg-type]
            status="DUPLICATE_SKIPPED",
            http_status=existing.get("http_status"),
            idempotency_key=idem_key,
            payload=cached_payload,
            response_summary=(
                "Discord escalation already recorded: duplicate skipped via idempotency key."
            ),
            created_at=str(existing["created_at"]),
        )

    engine = get_tree_engine()
    schema = get_feature_schema()
    prediction = engine.score_deal(deal, compute_shap=True)
    assert prediction.shap_values is not None

    all_drivers = map_shap_drivers(
        feature_vector=prediction.feature_vector,
        shap_values=prediction.shap_values,
        calibrated_prob=prediction.calibrated_prob,
        base_prob=prediction.base_probability,
        raw_deal=deal,
        schema=schema,
        calibrator=engine.calibrator,
    )
    top2_drivers = select_top_risk_drivers(all_drivers, limit=2)

    now_iso = datetime.now(timezone.utc).isoformat()
    payload = _build_discord_embed_payload(
        deal,
        top2_drivers,
        note=note,
        timestamp_iso=now_iso,
    )

    execution_mode = cfg.integration_mode
    if execution_mode == "DRY_RUN":
        dispatch_status = "DRY_RUN_LOGGED"
        http_status: int | None = 200
        summary = (
            f"Dry-run logged: Discord escalation card for {deal_id} recorded in audit logs "
            "without calling external webhooks."
        )
    else:
        dispatch_status, http_status, summary = await _dispatch_discord_live(
            payload,
            settings=cfg,
            http_client=http_client,
        )

    clean_summary = sanitize_text(summary)
    await _upsert_discord_audit_log(
        db,
        existing_id=int(existing["id"]) if existing is not None else None,
        idempotency_key=idem_key,
        deal_id=deal_id,
        execution_mode=execution_mode,
        status=dispatch_status,
        http_status=http_status,
        payload=payload,
        response_summary=clean_summary,
        created_at=now_iso,
    )

    return DiscordEscalateResponse(
        deal_id=deal_id,
        execution_mode=execution_mode,
        status=dispatch_status,  # type: ignore[arg-type]
        http_status=http_status,
        idempotency_key=idem_key,
        payload=payload,
        response_summary=clean_summary,
        created_at=now_iso,
    )
