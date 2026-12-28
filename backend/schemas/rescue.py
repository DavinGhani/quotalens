"""Pydantic v2 request and response contracts for AI Rescue Playbook generation."""

from __future__ import annotations

from pydantic import BaseModel, Field, field_validator


class RescuePlanRequest(BaseModel):
    """Optional request body for POST /api/deals/{deal_id}/rescue-plan."""

    force_regenerate: bool = False


class RescuePlaybookDraft(BaseModel):
    """Strict structured output contract validated against Gemini JSON responses."""

    diagnosis: str = Field(..., min_length=10)
    ae_action_steps: list[str] = Field(..., min_length=3, max_length=5)
    reengagement_subject: str = Field(..., min_length=3)
    reengagement_body: str = Field(..., min_length=20)

    @field_validator("diagnosis", "reengagement_subject", "reengagement_body", mode="before")
    @classmethod
    def _strip_text(cls, value: object) -> str:
        if not isinstance(value, str):
            raise ValueError("Expected string value.")
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("String field cannot be blank.")
        return cleaned

    @field_validator("ae_action_steps", mode="before")
    @classmethod
    def _clean_steps(cls, value: object) -> list[str]:
        if not isinstance(value, list):
            raise ValueError("ae_action_steps must be a list of strings.")
        cleaned = [str(item).strip() for item in value if str(item).strip()]
        if len(cleaned) < 3:
            raise ValueError("ae_action_steps must contain at least 3 concrete steps.")
        return cleaned[:5]


class RescuePlanResponse(BaseModel):
    """Response payload for POST /api/deals/{deal_id}/rescue-plan."""

    deal_id: str
    diagnosis: str
    ae_action_steps: list[str]
    reengagement_subject: str
    reengagement_body: str
    provider: str
    cached: bool
    created_at: str
