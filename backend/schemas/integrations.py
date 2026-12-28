"""Pydantic v2 contracts for HubSpot sync, Discord escalation, and audit logs."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field


class HubSpotSyncRequest(BaseModel):
    """Request payload for POST /api/integrations/hubspot/sync."""

    deal_id: str = Field(..., min_length=1)
    include_rescue_task: bool = True


class HubSpotSyncResponse(BaseModel):
    """Response payload for POST /api/integrations/hubspot/sync."""

    deal_id: str
    target_system: Literal["hubspot"] = "hubspot"
    action_type: str
    execution_mode: Literal["DRY_RUN", "LIVE"]
    status: Literal["SYNCED", "DRY_RUN_LOGGED", "DUPLICATE_SKIPPED", "FAILED"]
    http_status: int | None = None
    idempotency_key: str
    payload: dict[str, Any]
    response_summary: str
    created_at: str


class DiscordEscalateRequest(BaseModel):
    """Request payload for POST /api/integrations/discord/escalate."""

    deal_id: str = Field(..., min_length=1)
    note: str | None = Field(default=None, max_length=500)


class DiscordEscalateResponse(BaseModel):
    """Response payload for POST /api/integrations/discord/escalate."""

    deal_id: str
    target_system: Literal["discord"] = "discord"
    action_type: str = "deal_risk_escalation"
    execution_mode: Literal["DRY_RUN", "LIVE"]
    status: Literal["SENT", "SYNCED", "DRY_RUN_LOGGED", "DUPLICATE_SKIPPED", "FAILED"]
    http_status: int | None = None
    idempotency_key: str
    payload: dict[str, Any]
    response_summary: str
    created_at: str


class AuditLogItem(BaseModel):
    """Single chronological sync audit log entry stored in sync_audit_logs."""

    id: int
    idempotency_key: str
    deal_id: str
    target_system: str
    action_type: str
    execution_mode: str
    status: str
    http_status: int | None = None
    payload: dict[str, Any]
    response_summary: str
    created_at: str


class AuditLogsResponse(BaseModel):
    """Response payload for GET /api/audit-logs."""

    items: list[AuditLogItem]
    total: int
    limit: int
