"""Closed-loop CRM integration endpoints (HubSpot, Discord) and Sync Audit Logs."""

from __future__ import annotations

import json
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, status

from backend.core.rate_limit import rate_limit_dependency
from backend.core.sanitizer import sanitize_payload, sanitize_text
from backend.db.turso_client import TursoClient, get_db
from backend.schemas.integrations import (
    AuditLogItem,
    AuditLogsResponse,
    DiscordEscalateRequest,
    DiscordEscalateResponse,
    HubSpotSyncRequest,
    HubSpotSyncResponse,
)
from backend.services.discord_service import escalate_deal_to_discord
from backend.services.hubspot_service import sync_deal_to_hubspot

router = APIRouter(prefix="/api", tags=["integrations"])


@router.post(
    "/integrations/hubspot/sync",
    response_model=HubSpotSyncResponse,
    dependencies=[Depends(rate_limit_dependency("hubspot_sync"))],
)
async def hubspot_sync_deal(
    payload: HubSpotSyncRequest,
    db: TursoClient = Depends(get_db),
) -> HubSpotSyncResponse:
    """Push calibrated ML risk properties and optional rescue task to HubSpot idempotently."""
    row = await db.fetch_one("SELECT * FROM deals WHERE deal_id = ?", [payload.deal_id])
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Deal '{payload.deal_id}' was not found.",
        )

    return await sync_deal_to_hubspot(
        db,
        row,
        include_rescue_task=payload.include_rescue_task,
    )


@router.post(
    "/integrations/discord/escalate",
    response_model=DiscordEscalateResponse,
    dependencies=[Depends(rate_limit_dependency("discord_escalate"))],
)
async def discord_escalate_deal(
    payload: DiscordEscalateRequest,
    db: TursoClient = Depends(get_db),
) -> DiscordEscalateResponse:
    """Send a Deal Desk escalation Rich Embed to Discord idempotently."""
    row = await db.fetch_one("SELECT * FROM deals WHERE deal_id = ?", [payload.deal_id])
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Deal '{payload.deal_id}' was not found.",
        )

    return await escalate_deal_to_discord(
        db,
        row,
        note=payload.note,
    )


@router.get("/audit-logs", response_model=AuditLogsResponse)
async def list_audit_logs(
    target_system: str | None = Query(
        default=None,
        description="Optional filter by target system (hubspot or discord)",
    ),
    execution_mode: str | None = Query(
        default=None,
        description="Optional filter by execution mode (DRY_RUN or LIVE)",
    ),
    deal_id: str | None = Query(
        default=None,
        description="Optional filter by deal_id",
    ),
    limit: int = Query(default=50, ge=1, le=200),
    db: TursoClient = Depends(get_db),
) -> AuditLogsResponse:
    """Return chronological sync audit logs stored in sync_audit_logs."""
    where_clauses: list[str] = []
    params: list[Any] = []

    if target_system and target_system.strip().lower() not in {"", "all"}:
        where_clauses.append("LOWER(target_system) = ?")
        params.append(target_system.strip().lower())

    if execution_mode and execution_mode.strip().upper() not in {"", "ALL"}:
        where_clauses.append("UPPER(execution_mode) = ?")
        params.append(execution_mode.strip().upper())

    if deal_id and deal_id.strip():
        where_clauses.append("deal_id = ?")
        params.append(deal_id.strip())

    where_sql = (" WHERE " + " AND ".join(where_clauses)) if where_clauses else ""

    count_row = await db.fetch_one(
        f"SELECT COUNT(*) AS total FROM sync_audit_logs{where_sql}",
        params,
    )
    total = int(count_row["total"]) if count_row else 0

    rows = await db.fetch_all(
        f"SELECT * FROM sync_audit_logs{where_sql} ORDER BY id DESC LIMIT ?",
        [*params, limit],
    )

    items: list[AuditLogItem] = []
    for row in rows:
        try:
            decoded_payload = json.loads(str(row["payload_json"]))
        except json.JSONDecodeError:
            decoded_payload = {"raw": str(row["payload_json"])}
        items.append(
            AuditLogItem(
                id=int(row["id"]),
                idempotency_key=str(row["idempotency_key"]),
                deal_id=str(row["deal_id"]),
                target_system=sanitize_text(str(row["target_system"])),
                action_type=sanitize_text(str(row["action_type"])),
                execution_mode=sanitize_text(str(row["execution_mode"])),
                status=sanitize_text(str(row["status"])),
                http_status=int(row["http_status"]) if row.get("http_status") is not None else None,
                payload=sanitize_payload(decoded_payload),
                response_summary=sanitize_text(str(row["response_summary"])),
                created_at=str(row["created_at"]),
            )
        )

    return AuditLogsResponse(items=items, total=total, limit=limit)
