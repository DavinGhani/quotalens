"""Business explainability mapper converting SHAP log-odds into clean English statements.

Scales SHAP log-odds proportionally to (calibrated_prob - base_prob) so feature
impacts sum additively to the probability delta, and guarantees zero em-dash
(U+2014) or en-dash (U+2013) characters in all human-readable descriptions.
"""

from __future__ import annotations

import math
from typing import Any, Mapping, Sequence

from backend.core.sanitizer import sanitize_text
from backend.ml_runtime.feature_builder import (
    CAT_FEATURE_TO_SCHEMA_KEY,
    get_feature_schema,
    reverse_categorical_label,
)

ENGLISH_BUSINESS_LABELS: dict[str, str] = {
    "elapsed_days_in_sales_stage": "Time in current stage",
    "sales_stage_change_count": "Stage change count",
    "total_days_identified_through_closing": "Total deal age",
    "ratio_days_identified": "Discovery stage share",
    "ratio_days_validated": "Validation stage share",
    "ratio_days_qualified": "Qualification stage share",
    "log_opportunity_amount": "Deal size (USD)",
    "client_size_by_revenue": "Client revenue tier",
    "client_size_by_employee_count": "Client headcount tier",
    "revenue_from_client_past_two_years": "Prior 2-year client revenue",
    "region": "Sales region",
    "route_to_market": "Route to market",
    "competitor_type": "Competitor presence",
    "supplies_group": "Product group",
    "supplies_subgroup": "Product line",
    "stage_stagnation_ratio": "Stage stagnation ratio",
    "days_per_stage_change": "Days per stage change",
    "late_vs_early_ratio": "Late vs early stage progress",
    "deal_to_client_size_ratio": "Deal size vs client tier",
    "is_existing_client": "Existing client status",
    "high_stage_churn_flag": "High stage churn (>= 4x)",
}

# Maps Indonesian labels stored in frozen Phase 1 seed JSON to clean English
_SEED_LABEL_TO_ENGLISH: dict[str, str] = {
    "Durasi tertahan di tahap saat ini": "Time in current stage",
    "Frekuensi perpindahan tahap deal": "Stage change count",
    "Total usia deal di pipeline": "Total deal age",
    "Proporsi waktu di tahap Discovery": "Discovery stage share",
    "Proporsi waktu di tahap Validation": "Validation stage share",
    "Proporsi waktu di tahap Qualification": "Qualification stage share",
    "Skala nilai penawaran (USD)": "Deal size (USD)",
    "Skala pendapatan perusahaan klien": "Client revenue tier",
    "Jumlah karyawan perusahaan klien": "Client headcount tier",
    "Riwayat pendapatan klien 2 tahun terakhir": "Prior 2-year client revenue",
    "Wilayah penjualan (Region)": "Sales region",
    "Kanal distribusi penjualan": "Route to market",
    "Tekanan kompetitor di deal": "Competitor presence",
    "Kategori lini produk utama": "Product group",
    "Subkategori produk penawaran": "Product line",
    "Rasio stagnasi pada tahap aktif": "Stage stagnation ratio",
    "Kecepatan progres antar tahap": "Days per stage change",
    "Kematangan progres tahap lanjut vs awal": "Late vs early stage progress",
    "Rasio nilai deal terhadap ukuran klien": "Deal size vs client tier",
    "Status akun klien eksisting vs baru": "Existing client status",
    "Indikator perubahan tahap berulang (>= 4x)": "High stage churn (>= 4x)",
}


def get_english_label(feature_name: str, schema: Mapping[str, Any] | None = None) -> str:
    """Return concise English business label for a model feature."""
    if feature_name in ENGLISH_BUSINESS_LABELS:
        return ENGLISH_BUSINESS_LABELS[feature_name]
    if schema:
        raw = str(schema.get("business_labels", {}).get(feature_name, ""))
        if raw in _SEED_LABEL_TO_ENGLISH:
            return _SEED_LABEL_TO_ENGLISH[raw]
    return feature_name.replace("_", " ").title()


def translate_driver_summary(raw_driver: str) -> str:
    """Normalize seeded Indonesian top_risk_driver strings into clean English."""
    cleaned = sanitize_text(str(raw_driver)).strip()
    if ":" not in cleaned:
        return _SEED_LABEL_TO_ENGLISH.get(cleaned, cleaned)

    label_part, direction_part = cleaned.split(":", 1)
    english_label = _SEED_LABEL_TO_ENGLISH.get(label_part.strip(), label_part.strip())
    dir_lower = direction_part.strip().lower()
    if dir_lower == "menekan peluang":
        english_dir = "reduces win prob"
    elif dir_lower == "mendukung peluang":
        english_dir = "lifts win prob"
    else:
        english_dir = direction_part.strip()
    return sanitize_text(f"{english_label}: {english_dir}")


def shap_log_odds_to_prob_impacts(
    shap_values: Sequence[float],
    calibrated_prob: float,
    base_prob: float,
    calibrator: Mapping[str, Any] | None = None,
) -> list[float]:
    """Scale SHAP log-odds to percentage-point probability impacts.

    Because Platt scaling is strictly monotonic increasing, delta_prob and
    sum(shap_values) always share the same sign, preserving every driver's sign
    while ensuring sum(impacts) == (calibrated_prob - base_prob) * 100.
    """
    delta_prob = float(calibrated_prob) - float(base_prob)
    total_shap = sum(float(v) for v in shap_values)

    if abs(total_shap) > 1e-9:
        scale = (delta_prob / total_shap) * 100.0
    else:
        slope = 1.0
        if calibrator and calibrator.get("method") == "platt":
            slope = float(calibrator.get("coef", 1.0))
        scale = slope * base_prob * (1.0 - base_prob) * 100.0

    return [float(v) * scale for v in shap_values]


def format_feature_value(
    feature_name: str,
    value: float,
    raw_deal: Mapping[str, Any] | None = None,
    schema: Mapping[str, Any] | None = None,
) -> str:
    """Format a model feature value into a concise English business string."""
    active_schema = schema or get_feature_schema()

    if feature_name in CAT_FEATURE_TO_SCHEMA_KEY:
        label = reverse_categorical_label(feature_name, value, schema=active_schema)
        return sanitize_text(label)

    if feature_name == "elapsed_days_in_sales_stage":
        return f"{int(round(value))} days"
    if feature_name == "sales_stage_change_count":
        return f"{int(round(value))} changes"
    if feature_name == "total_days_identified_through_closing":
        return f"{int(round(value))} days"
    if feature_name in (
        "ratio_days_identified",
        "ratio_days_validated",
        "ratio_days_qualified",
    ):
        return f"{value * 100.0:.1f}%"
    if feature_name == "log_opportunity_amount":
        amount = None
        if raw_deal is not None:
            for key in ("amount_usd", "opportunity_amount_usd", "Opportunity Amount USD"):
                if raw_deal.get(key) is not None:
                    amount = float(raw_deal[key])
                    break
        if amount is None:
            amount = max(math.expm1(value), 0.0)
        return f"${amount:,.0f}"
    if feature_name == "client_size_by_revenue":
        return f"Tier {int(round(value))}/5"
    if feature_name == "client_size_by_employee_count":
        return f"Tier {int(round(value))}/5"
    if feature_name == "revenue_from_client_past_two_years":
        tier = int(round(value))
        return "None (new account)" if tier == 0 else f"Tier {tier}"
    if feature_name == "stage_stagnation_ratio":
        if value <= 1.0:
            return f"{value * 100.0:.0f}% of deal age"
        return f"{value:.2f}x deal age"
    if feature_name == "days_per_stage_change":
        return f"{value:.1f} days/stage"
    if feature_name == "late_vs_early_ratio":
        return f"{value * 100.0:+.1f}%"
    if feature_name == "deal_to_client_size_ratio":
        return f"{value:.2f} index"
    if feature_name == "is_existing_client":
        return "Existing client" if value >= 0.5 else "New prospect"
    if feature_name == "high_stage_churn_flag":
        return "High churn (>= 4x)" if value >= 0.5 else "Stable (< 4x)"

    return sanitize_text(f"{value:.2f}")


def map_shap_drivers(
    feature_vector: Sequence[float],
    shap_values: Sequence[float],
    calibrated_prob: float,
    base_prob: float,
    *,
    raw_deal: Mapping[str, Any] | None = None,
    schema: Mapping[str, Any] | None = None,
    calibrator: Mapping[str, Any] | None = None,
    top_n: int | None = None,
) -> list[dict[str, Any]]:
    """Map all 21 SHAP feature attributions into ranked English business driver objects."""
    active_schema = schema or get_feature_schema()
    feature_names: Sequence[str] = active_schema["feature_names"]

    prob_impacts = shap_log_odds_to_prob_impacts(
        shap_values=shap_values,
        calibrated_prob=calibrated_prob,
        base_prob=base_prob,
        calibrator=calibrator,
    )

    drivers: list[dict[str, Any]] = []
    for idx, fname in enumerate(feature_names):
        raw_val = float(feature_vector[idx])
        shap_val = float(shap_values[idx])
        impact_pct = float(prob_impacts[idx])
        label = sanitize_text(get_english_label(fname, schema=active_schema))
        display_val = sanitize_text(
            format_feature_value(fname, raw_val, raw_deal=raw_deal, schema=active_schema)
        )
        direction = "positive" if shap_val >= 0.0 else "negative"
        sentence = sanitize_text(f"{label} ({display_val}): {impact_pct:+.1f}% win prob")

        drivers.append(
            {
                "feature": fname,
                "label": label,
                "display_value": display_val,
                "raw_value": round(raw_val, 6),
                "shap_log_odds": round(shap_val, 6),
                "impact_pct": round(impact_pct, 2),
                "direction": direction,
                "business_sentence": sentence,
            }
        )

    drivers.sort(
        key=lambda item: (abs(item["impact_pct"]), abs(item["shap_log_odds"])),
        reverse=True,
    )
    if top_n is not None:
        return drivers[:top_n]
    return drivers


def summarize_top_risk_driver(
    shap_values: Sequence[float],
    schema: Mapping[str, Any] | None = None,
) -> str:
    """Return concise single-line English top risk driver summary."""
    active_schema = schema or get_feature_schema()
    feature_names: Sequence[str] = active_schema["feature_names"]

    min_idx = min(range(len(shap_values)), key=lambda i: shap_values[i])
    top_feat = feature_names[min_idx]
    top_label = sanitize_text(get_english_label(top_feat, schema=active_schema))
    direction = "reduces win prob" if shap_values[min_idx] < 0 else "lifts win prob"
    return sanitize_text(f"{top_label}: {direction}")
