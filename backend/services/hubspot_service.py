"""Idempotent HubSpot CRM v3 write-back service with Dual-Mode (DRY_RUN / LIVE).

Updates custom deal properties (ml_win_probability, risk_tier, top_risk_driver),
optionally attaches a follow-up Task/Note derived from the latest rescue plan,
prevents duplicate dispatches via deterministic SHA-256 idempotency keys, and
records every attempt in sync_audit_logs.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import hashlib
import json
from typing import Any, Mapping

import httpx

from backend.core.config import Settings, get_settings
from backend.core.sanitizer import sanitize_payload, sanitize_text
from backend.db.turso_client import TursoClient
from backend.ml_runtime.business_mapper import translate_driver_summary
from backend.schemas.integrations import HubSpotSyncResponse

SUCCESS_STATUSES = frozenset({"SYNCED", "DRY_RUN_LOGGED"})

HUBSPOT_TASK_TO_DEAL_ASSOCIATION_TYPE_ID = 216

CRM_STAGE_TO_HUBSPOT_STAGE: dict[str, str] = {
    "Discovery": "appointmentscheduled",
    "Validation": "qualifiedtobuy",
    "Qualification/Proposal": "presentationscheduled",
    "Negotiation": "decisionmakerboughtin",
}


def _hubspot_dealstage_for_crm_stage(crm_stage: str) -> str:
    return CRM_STAGE_TO_HUBSPOT_STAGE.get(crm_stage.strip(), "qualifiedtobuy")


def compute_hubspot_idempotency_key(
    deal_id: str,
    ml_win_probability: float,
    risk_tier: str,
    include_rescue_task: bool,
) -> str:
    """Compute deterministic 24-char SHA-256 idempotency key for HubSpot sync."""
    raw = (
        f"hubspot:{deal_id}:{round(float(ml_win_probability), 3)}:"
        f"{risk_tier}:{include_rescue_task}"
    )
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:24]


def _task_priority_for_tier(risk_tier: str) -> str:
    if risk_tier == "High Risk":
        return "HIGH"
    if risk_tier == "Watchlist":
        return "MEDIUM"
    return "LOW"


def _build_hubspot_payload(
    deal: Mapping[str, Any],
    *,
    include_rescue_task: bool,
    rescue_plan: Mapping[str, Any] | None,
    timestamp_iso: str,
) -> dict[str, Any]:
    deal_id = str(deal["deal_id"])
    hubspot_deal_id = str(deal.get("hubspot_deal_id") or deal_id)
    prob = round(float(deal["ml_win_probability"]), 4)
    risk_tier = sanitize_text(str(deal["risk_tier"]))
    top_driver = translate_driver_summary(str(deal["top_risk_driver"]))

    deal_properties = {
        "properties": {
            "ml_win_probability": prob,
            "risk_tier": risk_tier,
            "top_risk_driver": top_driver,
        }
    }

    payload: dict[str, Any] = {
        "hubspot_deal_id": hubspot_deal_id,
        "deal_update": deal_properties,
    }

    if include_rescue_task:
        if rescue_plan is not None:
            steps = json.loads(str(rescue_plan["ae_action_steps_json"]))
            bullet_steps = "\n".join(f"{idx}. {s}" for idx, s in enumerate(steps, start=1))
            task_body = (
                f"Diagnosis: {rescue_plan['diagnosis']}\n\n"
                f"AE Action Steps:\n{bullet_steps}\n\n"
                f"Email Subject: {rescue_plan['reengagement_subject']}"
            )
            source_plan_id = rescue_plan.get("id")
        else:
            task_body = (
                f"Review deal {deal['company_name']} ({deal_id}) with {prob * 100.0:.1f}% "
                f"win probability ({risk_tier}). Top risk driver: {top_driver}."
            )
            source_plan_id = None

        payload["task_object"] = {
            "properties": {
                "hs_task_subject": (
                    f"[QuotaLens {risk_tier}] Follow up on {deal['company_name']} ({deal_id})"
                ),
                "hs_task_body": task_body,
                "hs_task_status": "NOT_STARTED",
                "hs_task_priority": _task_priority_for_tier(risk_tier),
                "hs_task_type": "TODO",
                "hs_timestamp": timestamp_iso,
            },
            "associated_deal_id": hubspot_deal_id,
            "source_rescue_plan_id": source_plan_id,
        }

    return sanitize_payload(payload)


async def _upsert_audit_log(
    db: TursoClient,
    *,
    existing_id: int | None,
    idempotency_key: str,
    deal_id: str,
    action_type: str,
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
            SET action_type = ?,
                execution_mode = ?,
                status = ?,
                http_status = ?,
                payload_json = ?,
                response_summary = ?,
                created_at = ?
            WHERE id = ?
            """.strip(),
            [
                action_type,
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
        ) VALUES (?, ?, 'hubspot', ?, ?, ?, ?, ?, ?, ?)
        """.strip(),
        [
            idempotency_key,
            deal_id,
            action_type,
            execution_mode,
            status,
            http_status,
            payload_json,
            clean_summary,
            created_at,
        ],
    )


async def _dispatch_hubspot_live(
    deal: Mapping[str, Any],
    payload: dict[str, Any],
    *,
    include_rescue_task: bool,
    settings: Settings,
    http_client: httpx.AsyncClient | None = None,
) -> tuple[str, int | None, str, str | None]:
    """Execute HubSpot CRM v3 PATCH (or auto-create on 404) + optional associated Task POST."""
    token = settings.hubspot_access_token.strip()
    if not token:
        return (
            "FAILED",
            None,
            "HUBSPOT_ACCESS_TOKEN is not configured for LIVE mode.",
            None,
        )

    base_url = settings.hubspot_api_base_url.rstrip("/")
    hs_deal_id = str(payload["hubspot_deal_id"])
    has_existing_hs_id = bool(str(deal.get("hubspot_deal_id") or "").strip())
    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
    }

    async def _send(client: httpx.AsyncClient) -> tuple[str, int | None, str, str | None]:
        effective_hs_deal_id = hs_deal_id
        newly_created_hs_id: str | None = None
        deal_action = "updated"

        deal_resp = await client.patch(
            f"{base_url}/crm/v3/objects/deals/{effective_hs_deal_id}",
            headers=headers,
            json=payload["deal_update"],
            timeout=settings.external_http_timeout_seconds,
        )

        # If the deal is not linked in HubSpot yet and PATCH returns 404, create it automatically
        if deal_resp.status_code == 404 and not has_existing_hs_id:
            create_props = {
                "dealname": sanitize_text(str(deal["deal_name"])),
                "amount": str(round(float(deal["amount_usd"]), 2)),
                "closedate": str(deal["expected_close_date"]),
                "pipeline": "default",
                "dealstage": _hubspot_dealstage_for_crm_stage(str(deal["crm_stage"])),
                **payload["deal_update"]["properties"],
            }
            deal_resp = await client.post(
                f"{base_url}/crm/v3/objects/deals",
                headers=headers,
                json={"properties": create_props},
                timeout=settings.external_http_timeout_seconds,
            )
            if deal_resp.status_code >= 300:
                return (
                    "FAILED",
                    deal_resp.status_code,
                    f"HubSpot deal auto-create failed (HTTP {deal_resp.status_code}): {deal_resp.text[:200]}",
                    None,
                )
            created_body = deal_resp.json()
            effective_hs_deal_id = str(created_body.get("id") or effective_hs_deal_id)
            newly_created_hs_id = effective_hs_deal_id
            payload["hubspot_deal_id"] = effective_hs_deal_id
            if "task_object" in payload and isinstance(payload["task_object"], dict):
                payload["task_object"]["associated_deal_id"] = effective_hs_deal_id
            deal_action = "created"
        elif deal_resp.status_code >= 300:
            return (
                "FAILED",
                deal_resp.status_code,
                f"HubSpot deal update failed (HTTP {deal_resp.status_code}): {deal_resp.text[:200]}",
                None,
            )

        if include_rescue_task and "task_object" in payload:
            task_body: dict[str, Any] = {"properties": payload["task_object"]["properties"]}
            if effective_hs_deal_id.isdigit():
                task_body["associations"] = [
                    {
                        "to": {"id": effective_hs_deal_id},
                        "types": [
                            {
                                "associationCategory": "HUBSPOT_DEFINED",
                                "associationTypeId": HUBSPOT_TASK_TO_DEAL_ASSOCIATION_TYPE_ID,
                            }
                        ],
                    }
                ]
            task_resp = await client.post(
                f"{base_url}/crm/v3/objects/tasks",
                headers=headers,
                json=task_body,
                timeout=settings.external_http_timeout_seconds,
            )
            if task_resp.status_code >= 300:
                return (
                    "FAILED",
                    task_resp.status_code,
                    (
                        f"HubSpot deal {deal_action} (HTTP {deal_resp.status_code}), "
                        f"but task creation failed (HTTP {task_resp.status_code}): "
                        f"{task_resp.text[:160]}"
                    ),
                    newly_created_hs_id,
                )
            return (
                "SYNCED",
                task_resp.status_code,
                (
                    f"HubSpot deal {effective_hs_deal_id} {deal_action} and follow-up task created "
                    f"(HTTP {deal_resp.status_code}/{task_resp.status_code})."
                ),
                newly_created_hs_id,
            )

        return (
            "SYNCED",
            deal_resp.status_code,
            f"HubSpot deal {effective_hs_deal_id} {deal_action} (HTTP {deal_resp.status_code}).",
            newly_created_hs_id,
        )

    try:
        if http_client is not None:
            return await _send(http_client)
        async with httpx.AsyncClient(timeout=settings.external_http_timeout_seconds) as client:
            return await _send(client)
    except httpx.TimeoutException:
        return ("FAILED", 504, "HubSpot CRM API request timed out.", None)
    except httpx.HTTPError as exc:
        return ("FAILED", None, f"Failed to reach HubSpot CRM API: {exc}", None)


async def sync_deal_to_hubspot(
    db: TursoClient,
    deal: Mapping[str, Any],
    *,
    include_rescue_task: bool = True,
    settings: Settings | None = None,
    http_client: httpx.AsyncClient | None = None,
) -> HubSpotSyncResponse:
    """Sync ML risk score and optional rescue task to HubSpot with strict idempotency."""
    cfg = settings or get_settings()
    deal_id = str(deal["deal_id"])
    prob = float(deal["ml_win_probability"])
    risk_tier = sanitize_text(str(deal["risk_tier"]))
    action_type = "deal_update_and_task" if include_rescue_task else "deal_property_update"

    idem_key = compute_hubspot_idempotency_key(
        deal_id=deal_id,
        ml_win_probability=prob,
        risk_tier=risk_tier,
        include_rescue_task=include_rescue_task,
    )

    existing = await db.fetch_one(
        "SELECT * FROM sync_audit_logs WHERE idempotency_key = ? LIMIT 1",
        [idem_key],
    )
    if existing is not None and str(existing["status"]) in SUCCESS_STATUSES:
        cached_payload = sanitize_payload(json.loads(str(existing["payload_json"])))
        return HubSpotSyncResponse(
            deal_id=deal_id,
            action_type=str(existing["action_type"]),
            execution_mode=str(existing["execution_mode"]),  # type: ignore[arg-type]
            status="DUPLICATE_SKIPPED",
            http_status=existing.get("http_status"),
            idempotency_key=idem_key,
            payload=cached_payload,
            response_summary=(
                "Sync already recorded: duplicate skipped via idempotency key."
            ),
            created_at=str(existing["created_at"]),
        )

    rescue_plan: Mapping[str, Any] | None = None
    if include_rescue_task:
        rescue_plan = await db.fetch_one(
            "SELECT * FROM rescue_plans WHERE deal_id = ? ORDER BY id DESC LIMIT 1",
            [deal_id],
        )

    now_dt = datetime.now(timezone.utc)
    now_iso = now_dt.isoformat()
    task_due_iso = (now_dt + timedelta(hours=24)).isoformat()
    payload = _build_hubspot_payload(
        deal,
        include_rescue_task=include_rescue_task,
        rescue_plan=rescue_plan,
        timestamp_iso=task_due_iso,
    )

    execution_mode = cfg.integration_mode
    if execution_mode == "DRY_RUN":
        sync_status = "DRY_RUN_LOGGED"
        http_status: int | None = 200
        summary = (
            f"Dry-run logged: HubSpot CRM payload for {deal_id} recorded in audit logs "
            "without calling external APIs."
        )
    else:
        sync_status, http_status, summary, newly_created_hs_id = await _dispatch_hubspot_live(
            deal,
            payload,
            include_rescue_task=include_rescue_task,
            settings=cfg,
            http_client=http_client,
        )
        if newly_created_hs_id:
            await db.execute(
                "UPDATE deals SET hubspot_deal_id = ?, updated_at = ? WHERE deal_id = ?",
                [newly_created_hs_id, now_iso, deal_id],
            )

    clean_summary = sanitize_text(summary)
    await _upsert_audit_log(
        db,
        existing_id=int(existing["id"]) if existing is not None else None,
        idempotency_key=idem_key,
        deal_id=deal_id,
        action_type=action_type,
        execution_mode=execution_mode,
        status=sync_status,
        http_status=http_status,
        payload=payload,
        response_summary=clean_summary,
        created_at=now_iso,
    )

    return HubSpotSyncResponse(
        deal_id=deal_id,
        action_type=action_type,
        execution_mode=execution_mode,
        status=sync_status,  # type: ignore[arg-type]
        http_status=http_status,
        idempotency_key=idem_key,
        payload=payload,
        response_summary=clean_summary,
        created_at=now_iso,
    )
