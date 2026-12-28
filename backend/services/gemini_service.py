"""AI Rescue Playbook service powered by Google Gemini REST API via httpx.

Uses lightweight REST calls (zero heavy SDKs) with strict JSON schema validation,
typography sanitization (blocking U+2014 and U+2013), Turso/SQLite caching per
deal, and a deterministic rule-based fallback when Gemini is unavailable.
"""

from __future__ import annotations

from datetime import datetime, timezone
import asyncio
import json
import re
from typing import Any, Mapping, Sequence

import httpx
from pydantic import ValidationError

from backend.core.config import Settings, get_settings
from backend.core.sanitizer import sanitize_payload, sanitize_text
from backend.db.turso_client import TursoClient
from backend.ml_runtime.business_mapper import map_shap_drivers
from backend.ml_runtime.feature_builder import get_feature_schema
from backend.ml_runtime.tree_engine import get_tree_engine
from backend.schemas.rescue import RescuePlanResponse, RescuePlaybookDraft

SYSTEM_INSTRUCTION = (
    "You are a Senior Revenue Operations (RevOps) Strategist helping B2B Account Executives "
    "rescue high-risk deals. Return ONLY valid JSON matching the exact schema with keys: "
    "diagnosis (string), ae_action_steps (array of exactly 3 concrete tactical action strings), "
    "reengagement_subject (string), and reengagement_body (string). "
    "STRICT TYPOGRAPHY RULE: NEVER use em-dash (U+2014) or en-dash (U+2013) anywhere in your "
    "output. Use standard ASCII hyphen (-), colon (:), commas, or periods instead. "
    "Write concise, actionable B2B guidance in clear English without raw ML variable names."
)

_FEATURE_ACTION_TEMPLATES: dict[str, str] = {
    "days_per_stage_change": (
        "Schedule a 20-minute mutual action plan review with the client champion to lock in "
        "concrete next-stage milestone dates."
    ),
    "elapsed_days_in_sales_stage": (
        "Run a direct executive check-in with the economic buyer to surface approval blockers "
        "holding the deal in the current stage."
    ),
    "stage_stagnation_ratio": (
        "Audit stage exit criteria with the Sales Manager and set a firm 7-day decision "
        "checkpoint to prevent pipeline slippage."
    ),
    "sales_stage_change_count": (
        "Reconfirm deal scope and stakeholder sign-off in a single written summary to stop "
        "repeated stage churn."
    ),
    "high_stage_churn_flag": (
        "Review root causes of repeated stage reversals with Solutions Engineering and secure "
        "written agreement on core requirements before revising pricing."
    ),
    "log_opportunity_amount": (
        "Prepare a phased rollout option with a 90-day ROI breakdown to reduce budget "
        "approval friction at the current contract value."
    ),
    "competitor_type": (
        "Share a concise differentiation battlecard and relevant customer proof points to "
        "address competitive evaluation concerns."
    ),
    "revenue_from_client_past_two_years": (
        "Offer a scoped pilot or peer customer reference to build buyer confidence for an "
        "account with no prior transaction history."
    ),
    "is_existing_client": (
        "Bring in an executive sponsor or customer success peer to demonstrate proven "
        "implementation outcomes for a new logo."
    ),
    "route_to_market": (
        "Align co-selling responsibilities with partner or field sales leads to speed up "
        "technical and commercial follow-through."
    ),
    "ratio_days_identified": (
        "Accelerate progression from Discovery to Validation by confirming measurable "
        "evaluation criteria with the buying team."
    ),
    "ratio_days_validated": (
        "Close remaining technical validation items in one focused working session so the deal "
        "can move into commercial negotiation."
    ),
    "ratio_days_qualified": (
        "Confirm legal and procurement review dates in parallel to protect the target close date."
    ),
}

_FENCE_RE = re.compile(r"^```(?:json)?\s*|\s*```$", re.IGNORECASE)


def select_top_risk_drivers(
    all_drivers: Sequence[Mapping[str, Any]],
    limit: int = 3,
) -> list[dict[str, Any]]:
    """Select the top risk drivers, prioritizing negative SHAP impacts first."""
    negative = sorted(
        (dict(d) for d in all_drivers if float(d["shap_log_odds"]) < 0.0),
        key=lambda item: float(item["shap_log_odds"]),
    )
    if len(negative) >= limit:
        return negative[:limit]

    selected_features = {d["feature"] for d in negative}
    extras = [dict(d) for d in all_drivers if d["feature"] not in selected_features]
    return (negative + extras)[:limit]


def _build_user_prompt(
    deal: Mapping[str, Any],
    top_drivers: Sequence[Mapping[str, Any]],
) -> str:
    prob_pct = float(deal["ml_win_probability"]) * 100.0
    crm_pct = float(deal["crm_stage_weight"]) * 100.0
    driver_lines = "\n".join(
        f"{idx}. {d['business_sentence']}" for idx, d in enumerate(top_drivers, start=1)
    )
    return sanitize_text(
        f"B2B Deal Profile:\n"
        f"- Deal ID: {deal['deal_id']}\n"
        f"- Company: {deal['company_name']}\n"
        f"- Deal Name: {deal['deal_name']}\n"
        f"- AE Owner: {deal['owner_name']}\n"
        f"- CRM Stage: {deal['crm_stage']} (CRM weight {crm_pct:.0f}%)\n"
        f"- Deal Amount: ${float(deal['amount_usd']):,.0f}\n"
        f"- ML Win Probability: {prob_pct:.1f}% (Risk Tier: {deal['risk_tier']})\n"
        f"- Elapsed Days in Stage: {deal['elapsed_days_in_sales_stage']} days\n"
        f"- Stage Change Count: {deal['sales_stage_change_count']}\n"
        f"- Route to Market: {deal['route_to_market']}\n"
        f"- Competitor Type: {deal['competitor_type']}\n"
        f"- Product Line: {deal['supplies_group']} ({deal['supplies_subgroup']})\n"
        f"\nTop 3 SHAP Drivers:\n{driver_lines}\n"
        f"\nGenerate the Rescue Playbook in valid English JSON with zero em-dash or en-dash characters."
    )


def build_rule_based_fallback(
    deal: Mapping[str, Any],
    top_drivers: Sequence[Mapping[str, Any]],
) -> RescuePlaybookDraft:
    """Construct a deterministic, SHAP-grounded English Rescue Playbook without external calls."""
    company = sanitize_text(str(deal["company_name"]))
    owner = sanitize_text(str(deal["owner_name"]))
    stage = sanitize_text(str(deal["crm_stage"]))
    subgroup = sanitize_text(str(deal["supplies_subgroup"]))
    amount = float(deal["amount_usd"])
    prob_pct = float(deal["ml_win_probability"]) * 100.0
    risk_tier = sanitize_text(str(deal["risk_tier"]))
    elapsed = int(deal["elapsed_days_in_sales_stage"])

    top_sentences = [sanitize_text(str(d["business_sentence"])) for d in top_drivers[:3]]
    driver_summary = "; ".join(top_sentences) if top_sentences else sanitize_text(
        str(deal["top_risk_driver"])
    )

    diagnosis = sanitize_text(
        f"{company} (${amount:,.0f}, {stage}) is classified as {risk_tier} with a calibrated "
        f"win probability of {prob_pct:.1f}% after {elapsed} days in the current stage. "
        f"Primary drivers: {driver_summary}."
    )

    steps: list[str] = []
    for driver in top_drivers:
        feature_key = str(driver["feature"])
        template = _FEATURE_ACTION_TEMPLATES.get(feature_key)
        if template and template not in steps:
            steps.append(sanitize_text(template))
        if len(steps) == 3:
            break

    default_steps = [
        (
            f"Reconfirm business priorities and budget sponsorship with {company} on a "
            "15-minute alignment call this week."
        ),
        (
            f"Draft a shared mutual action plan with clear sign-off dates for the "
            f"{subgroup} rollout."
        ),
        (
            "Escalate with the Sales Manager if no concrete decision milestone is confirmed "
            "within 5 business days."
        ),
    ]
    for fallback_step in default_steps:
        if len(steps) >= 3:
            break
        cleaned = sanitize_text(fallback_step)
        if cleaned not in steps:
            steps.append(cleaned)

    subject = sanitize_text(f"Next steps on {subgroup} rollout for {company}")
    body = sanitize_text(
        f"Hi {company} team,\n\n"
        f"Thank you for our discussions so far regarding {subgroup} during the {stage} stage. "
        f"To help your team align on the best path for this quarter, I put together a concise "
        f"summary of open decision items along with a phased rollout option.\n\n"
        f"Would you have 15 minutes on Tuesday or Thursday this week to review priorities and "
        f"confirm our next milestone?\n\n"
        f"Best regards,\n"
        f"{owner}"
    )

    return RescuePlaybookDraft(
        diagnosis=diagnosis,
        ae_action_steps=steps[:3],
        reengagement_subject=subject,
        reengagement_body=body,
    )


def _extract_gemini_json_text(response_json: Mapping[str, Any]) -> str:
    """Extract concatenated text parts from a Gemini generateContent REST response."""
    candidates = response_json.get("candidates")
    if not isinstance(candidates, list) or not candidates:
        raise ValueError("Gemini response missing candidates.")
    content = candidates[0].get("content", {})
    parts = content.get("parts")
    if not isinstance(parts, list) or not parts:
        raise ValueError("Gemini response missing content parts.")
    text = "".join(str(part.get("text", "")) for part in parts if isinstance(part, Mapping)).strip()
    if not text:
        raise ValueError("Gemini response text is empty.")
    return _FENCE_RE.sub("", text).strip()


_BACKUP_MODELS_ON_503: tuple[str, ...] = ("gemini-3.8-flash",)


async def _call_gemini_rest(
    prompt_text: str,
    settings: Settings,
    http_client: httpx.AsyncClient | None = None,
    *,
    model_override: str | None = None,
) -> RescuePlaybookDraft:
    """Invoke Gemini generateContent REST endpoint via httpx and validate JSON output."""
    model = model_override or settings.gemini_model
    url = f"{settings.gemini_api_base_url.rstrip('/')}/models/{model}:generateContent"
    headers = {
        "Content-Type": "application/json",
        "x-goog-api-key": settings.gemini_api_key,
    }
    request_body = {
        "systemInstruction": {"parts": [{"text": SYSTEM_INSTRUCTION}]},
        "contents": [{"role": "user", "parts": [{"text": prompt_text}]}],
        "generationConfig": {
            "temperature": 0.3,
            "responseMimeType": "application/json",
            "responseSchema": {
                "type": "OBJECT",
                "properties": {
                    "diagnosis": {"type": "STRING"},
                    "ae_action_steps": {
                        "type": "ARRAY",
                        "items": {"type": "STRING"},
                    },
                    "reengagement_subject": {"type": "STRING"},
                    "reengagement_body": {"type": "STRING"},
                },
                "required": [
                    "diagnosis",
                    "ae_action_steps",
                    "reengagement_subject",
                    "reengagement_body",
                ],
            },
        },
    }

    if http_client is not None:
        response = await http_client.post(
            url,
            headers=headers,
            json=request_body,
            timeout=settings.external_http_timeout_seconds,
        )
    else:
        async with httpx.AsyncClient(timeout=settings.external_http_timeout_seconds) as client:
            response = await client.post(url, headers=headers, json=request_body)

    if response.status_code != 200:
        raise httpx.HTTPStatusError(
            f"Gemini API returned HTTP {response.status_code}",
            request=response.request,
            response=response,
        )

    raw_json_text = _extract_gemini_json_text(response.json())
    parsed = json.loads(raw_json_text)
    sanitized = sanitize_payload(parsed)
    return RescuePlaybookDraft.model_validate(sanitized)


async def generate_rescue_plan(
    db: TursoClient,
    deal: Mapping[str, Any],
    *,
    force_regenerate: bool = False,
    settings: Settings | None = None,
    http_client: httpx.AsyncClient | None = None,
) -> RescuePlanResponse:
    """Return cached or freshly generated AI Rescue Playbook for a deal."""
    cfg = settings or get_settings()
    deal_id = str(deal["deal_id"])

    if not force_regenerate:
        cached_row = await db.fetch_one(
            "SELECT * FROM rescue_plans WHERE deal_id = ? ORDER BY id DESC LIMIT 1",
            [deal_id],
        )
        if cached_row is not None:
            steps = json.loads(str(cached_row["ae_action_steps_json"]))
            sanitized_steps = [sanitize_text(str(s)) for s in steps]
            return RescuePlanResponse(
                deal_id=deal_id,
                diagnosis=sanitize_text(str(cached_row["diagnosis"])),
                ae_action_steps=sanitized_steps,
                reengagement_subject=sanitize_text(str(cached_row["reengagement_subject"])),
                reengagement_body=sanitize_text(str(cached_row["reengagement_body"])),
                provider=sanitize_text(str(cached_row["provider"])),
                cached=True,
                created_at=str(cached_row["created_at"]),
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
    top3_drivers = select_top_risk_drivers(all_drivers, limit=3)

    provider = "rule_based_fallback"
    draft: RescuePlaybookDraft

    if cfg.gemini_api_key.strip():
        prompt = _build_user_prompt(deal, top3_drivers)
        # Try primary model, retry once on transient 503, then try current backup model
        attempt_models: list[str] = [cfg.gemini_model, cfg.gemini_model]
        for backup in _BACKUP_MODELS_ON_503:
            if backup != cfg.gemini_model:
                attempt_models.append(backup)

        draft_resolved: RescuePlaybookDraft | None = None
        for idx, model_name in enumerate(attempt_models):
            try:
                draft_resolved = await _call_gemini_rest(
                    prompt,
                    cfg,
                    http_client=http_client,
                    model_override=model_name,
                )
                provider = model_name
                break
            except httpx.HTTPStatusError as exc:
                status_code = exc.response.status_code if exc.response is not None else 0
                if status_code in {503, 404} and idx + 1 < len(attempt_models):
                    if http_client is None and status_code == 503:
                        await asyncio.sleep(0.8)
                    continue
                break
            except (
                httpx.HTTPError,
                httpx.TimeoutException,
                json.JSONDecodeError,
                ValidationError,
                ValueError,
            ):
                break

        if draft_resolved is not None:
            draft = draft_resolved
        else:
            draft = build_rule_based_fallback(deal, top3_drivers)
            provider = "rule_based_fallback"
    else:
        draft = build_rule_based_fallback(deal, top3_drivers)
        provider = "rule_based_fallback"

    # Double-sanitize before persisting and returning to guarantee typography compliance
    clean_diagnosis = sanitize_text(draft.diagnosis)
    clean_steps = [sanitize_text(step) for step in draft.ae_action_steps]
    clean_subject = sanitize_text(draft.reengagement_subject)
    clean_body = sanitize_text(draft.reengagement_body)
    clean_provider = sanitize_text(provider)
    created_at = datetime.now(timezone.utc).isoformat()

    await db.execute(
        """
        INSERT INTO rescue_plans (
            deal_id,
            diagnosis,
            ae_action_steps_json,
            reengagement_subject,
            reengagement_body,
            provider,
            created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?)
        """.strip(),
        [
            deal_id,
            clean_diagnosis,
            json.dumps(clean_steps, ensure_ascii=False),
            clean_subject,
            clean_body,
            clean_provider,
            created_at,
        ],
    )

    return RescuePlanResponse(
        deal_id=deal_id,
        diagnosis=clean_diagnosis,
        ae_action_steps=clean_steps,
        reengagement_subject=clean_subject,
        reengagement_body=clean_body,
        provider=clean_provider,
        cached=False,
        created_at=created_at,
    )
