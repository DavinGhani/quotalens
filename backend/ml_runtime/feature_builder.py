"""Pure-Python feature engineering matching notebooks/quotalens_ml_pipeline.ipynb.

Transforms raw IBM Watson Sales-Win-Loss records or normalized QuotaLens deal
dictionaries into the exact 21-feature float vector expected by model_trees.json.
"""

from __future__ import annotations

from functools import lru_cache
import json
import math
from pathlib import Path
from typing import Any, Mapping

from backend.core.config import get_settings

REQUIRED_CSV_COLUMNS: tuple[str, ...] = (
    "Region",
    "Route To Market",
    "Competitor Type",
    "Supplies Group",
    "Supplies Subgroup",
    "Opportunity Amount USD",
    "Elapsed Days In Sales Stage",
    "Sales Stage Change Count",
    "Total Days Identified Through Closing",
    "Ratio Days Identified To Total Days",
    "Ratio Days Validated To Total Days",
    "Ratio Days Qualified To Total Days",
    "Client Size By Revenue",
    "Client Size By Employee Count",
    "Revenue From Client Past Two Years",
)

CAT_FEATURE_TO_SCHEMA_KEY: dict[str, str] = {
    "region": "Region",
    "route_to_market": "Route To Market",
    "competitor_type": "Competitor Type",
    "supplies_group": "Supplies Group",
    "supplies_subgroup": "Supplies Subgroup",
}


@lru_cache(maxsize=4)
def get_feature_schema(schema_path: str | None = None) -> dict[str, Any]:
    """Load and cache artifacts/feature_schema.json."""
    resolved = Path(schema_path) if schema_path else get_settings().feature_schema_path
    with resolved.open("r", encoding="utf-8") as fh:
        return json.load(fh)


def clear_feature_schema_cache() -> None:
    """Clear cached feature schema (useful for tests)."""
    get_feature_schema.cache_clear()


def _extract_value(raw: Mapping[str, Any], keys: tuple[str, ...], default: Any = None) -> Any:
    for key in keys:
        if key in raw and raw[key] is not None and raw[key] != "":
            return raw[key]
    return default


def _to_float(raw: Mapping[str, Any], keys: tuple[str, ...], field_label: str) -> float:
    value = _extract_value(raw, keys)
    if value is None:
        raise ValueError(f"Missing required numeric field: {field_label}")
    try:
        parsed = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"Invalid numeric value for {field_label}: {value!r}") from exc
    if math.isnan(parsed) or math.isinf(parsed):
        raise ValueError(f"Non-finite numeric value for {field_label}: {value!r}")
    return parsed


def _encode_category(
    raw: Mapping[str, Any],
    keys: tuple[str, ...],
    schema_key: str,
    categorical_mappings: Mapping[str, Mapping[str, int]],
) -> float:
    value = _extract_value(raw, keys, default="Unknown")
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return float(int(value))
    cleaned = str(value).strip()
    if not cleaned:
        cleaned = "Unknown"
    mapping = categorical_mappings.get(schema_key, {})
    return float(int(mapping.get(cleaned, 0)))


def build_feature_map(
    raw_deal: Mapping[str, Any],
    schema: Mapping[str, Any] | None = None,
) -> dict[str, float]:
    """Build a named dictionary of all 21 engineered features from a raw deal."""
    active_schema = schema or get_feature_schema()
    cat_mappings: Mapping[str, Mapping[str, int]] = active_schema["categorical_mappings"]

    elapsed = _to_float(
        raw_deal,
        ("elapsed_days_in_sales_stage", "Elapsed Days In Sales Stage"),
        "elapsed_days_in_sales_stage",
    )
    stage_chg = _to_float(
        raw_deal,
        ("sales_stage_change_count", "Sales Stage Change Count"),
        "sales_stage_change_count",
    )
    total_days = _to_float(
        raw_deal,
        (
            "total_days_identified",
            "total_days_identified_through_closing",
            "Total Days Identified Through Closing",
        ),
        "total_days_identified_through_closing",
    )
    r_id = _to_float(
        raw_deal,
        ("ratio_days_identified", "Ratio Days Identified To Total Days"),
        "ratio_days_identified",
    )
    r_val = _to_float(
        raw_deal,
        ("ratio_days_validated", "Ratio Days Validated To Total Days"),
        "ratio_days_validated",
    )
    r_qual = _to_float(
        raw_deal,
        ("ratio_days_qualified", "Ratio Days Qualified To Total Days"),
        "ratio_days_qualified",
    )

    amount_raw = _extract_value(
        raw_deal,
        ("amount_usd", "opportunity_amount_usd", "Opportunity Amount USD"),
    )
    if amount_raw is not None:
        try:
            amount = float(amount_raw)
        except (TypeError, ValueError) as exc:
            raise ValueError(f"Invalid numeric value for amount_usd: {amount_raw!r}") from exc
        if math.isnan(amount) or math.isinf(amount):
            raise ValueError(f"Non-finite numeric value for amount_usd: {amount_raw!r}")
        log_amt = math.log1p(max(amount, 0.0))
    else:
        log_amt = _to_float(raw_deal, ("log_opportunity_amount",), "amount_usd")

    c_rev = _to_float(
        raw_deal,
        ("client_size_by_revenue", "Client Size By Revenue"),
        "client_size_by_revenue",
    )
    c_emp = _to_float(
        raw_deal,
        ("client_size_by_employee_count", "Client Size By Employee Count"),
        "client_size_by_employee_count",
    )
    rev_2y = _to_float(
        raw_deal,
        (
            "revenue_past_two_years",
            "revenue_from_client_past_two_years",
            "Revenue From Client Past Two Years",
        ),
        "revenue_from_client_past_two_years",
    )

    region_code = _encode_category(raw_deal, ("region", "Region"), "Region", cat_mappings)
    rtm_code = _encode_category(
        raw_deal, ("route_to_market", "Route To Market"), "Route To Market", cat_mappings
    )
    comp_code = _encode_category(
        raw_deal, ("competitor_type", "Competitor Type"), "Competitor Type", cat_mappings
    )
    sg_code = _encode_category(
        raw_deal, ("supplies_group", "Supplies Group"), "Supplies Group", cat_mappings
    )
    ssg_code = _encode_category(
        raw_deal, ("supplies_subgroup", "Supplies Subgroup"), "Supplies Subgroup", cat_mappings
    )

    # 6 RevOps derived features (100% parity with notebooks/quotalens_ml_pipeline.ipynb)
    stage_stagnation_ratio = elapsed / (total_days + 1.0)
    days_per_stage_change = total_days / (stage_chg + 1.0)
    late_vs_early_ratio = r_qual - r_id
    deal_to_client_size_ratio = log_amt / (c_rev + 1.0)
    is_existing_client = 1.0 if rev_2y > 0 else 0.0
    high_stage_churn_flag = 1.0 if stage_chg >= 4 else 0.0

    return {
        "elapsed_days_in_sales_stage": elapsed,
        "sales_stage_change_count": stage_chg,
        "total_days_identified_through_closing": total_days,
        "ratio_days_identified": r_id,
        "ratio_days_validated": r_val,
        "ratio_days_qualified": r_qual,
        "log_opportunity_amount": log_amt,
        "client_size_by_revenue": c_rev,
        "client_size_by_employee_count": c_emp,
        "revenue_from_client_past_two_years": rev_2y,
        "region": region_code,
        "route_to_market": rtm_code,
        "competitor_type": comp_code,
        "supplies_group": sg_code,
        "supplies_subgroup": ssg_code,
        "stage_stagnation_ratio": stage_stagnation_ratio,
        "days_per_stage_change": days_per_stage_change,
        "late_vs_early_ratio": late_vs_early_ratio,
        "deal_to_client_size_ratio": deal_to_client_size_ratio,
        "is_existing_client": is_existing_client,
        "high_stage_churn_flag": high_stage_churn_flag,
    }


def build_feature_vector(
    raw_deal: Mapping[str, Any],
    schema: Mapping[str, Any] | None = None,
) -> list[float]:
    """Return the ordered 21-feature float vector matching feature_schema.json."""
    active_schema = schema or get_feature_schema()
    feature_map = build_feature_map(raw_deal, schema=active_schema)
    return [float(feature_map[name]) for name in active_schema["feature_names"]]


def reverse_categorical_label(
    feature_name: str,
    encoded_value: float,
    schema: Mapping[str, Any] | None = None,
) -> str:
    """Resolve an integer-encoded categorical feature back to its string label."""
    active_schema = schema or get_feature_schema()
    schema_key = CAT_FEATURE_TO_SCHEMA_KEY.get(feature_name)
    if not schema_key:
        return str(encoded_value)
    mapping: Mapping[str, int] = active_schema["categorical_mappings"].get(schema_key, {})
    target_code = int(round(encoded_value))
    for label, code in mapping.items():
        if int(code) == target_code:
            return label
    return "Unknown"


def classify_risk(prob: float, schema: Mapping[str, Any] | None = None) -> str:
    """Map calibrated win probability into High Risk, Watchlist, or Healthy."""
    active_schema = schema or get_feature_schema()
    thresholds = active_schema.get("risk_thresholds", {})
    high_risk_max = float(thresholds.get("high_risk_max", 0.35))
    watchlist_max = float(thresholds.get("watchlist_max", 0.65))
    if prob < high_risk_max:
        return "High Risk"
    if prob < watchlist_max:
        return "Watchlist"
    return "Healthy"


def map_crm_stage(
    ratio_days_identified: float,
    ratio_days_validated: float,
    ratio_days_qualified: float,
) -> tuple[str, float]:
    """Infer CRM stage label and standard CRM stage weight from stage time ratios."""
    if (
        ratio_days_qualified >= ratio_days_validated
        and ratio_days_qualified >= ratio_days_identified
    ):
        return "Qualification/Proposal", 0.75
    if ratio_days_validated >= ratio_days_identified:
        return "Validation", 0.50
    return "Discovery", 0.25
