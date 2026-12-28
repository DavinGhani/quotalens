"""Parity tests verifying pure-Python LightGBM + TreeSHAP against LightGBM/SHAP fixtures."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from backend.core.config import get_settings
from backend.core.sanitizer import contains_forbidden_dash
from backend.ml_runtime.business_mapper import map_shap_drivers, shap_log_odds_to_prob_impacts
from backend.ml_runtime.feature_builder import build_feature_vector, get_feature_schema
from backend.ml_runtime.tree_engine import calibrate_margin, get_tree_engine

PARITY_TOLERANCE = 1e-5


def _load_parity_fixtures() -> dict:
    fixtures_path: Path = get_settings().parity_test_fixtures_path
    with fixtures_path.open("r", encoding="utf-8") as fh:
        return json.load(fh)


def test_categorical_thresholds_preconverted_to_sets() -> None:
    """Ensure every categorical split node uses a Python set/frozenset for O(1) lookup."""
    engine = get_tree_engine()
    cat_nodes_checked = 0

    def walk(node: dict) -> None:
        nonlocal cat_nodes_checked
        if "v" in node:
            return
        if node["dt"] == "==":
            assert isinstance(node["t"], (set, frozenset))
            cat_nodes_checked += 1
        walk(node["l"])
        walk(node["r"])

    for tree in engine.trees:
        walk(tree)

    assert engine.num_trees == 150
    assert cat_nodes_checked > 0


def test_base_log_odds_parity() -> None:
    """Verify engine base_log_odds matches SHAP TreeExplainer expected_value."""
    fixtures = _load_parity_fixtures()
    engine = get_tree_engine()
    assert abs(engine.base_log_odds - fixtures["base_log_odds"]) < PARITY_TOLERANCE


@pytest.mark.parametrize("case_idx", list(range(20)))
def test_twenty_holdout_parity_cases(case_idx: int) -> None:
    """Verify raw_margin, calibrated_prob, and all 21 TreeSHAP values within < 1e-5."""
    fixtures = _load_parity_fixtures()
    cases = fixtures["cases"]
    assert len(cases) == 20
    case = cases[case_idx]

    engine = get_tree_engine()
    result = engine.score_vector(case["features"], compute_shap=True)
    assert result.shap_values is not None
    assert len(result.shap_values) == 21

    raw_diff = abs(result.raw_margin - case["expected_raw_margin"])
    prob_diff = abs(result.calibrated_prob - case["expected_calibrated_prob"])
    max_shap_diff = max(
        abs(actual - expected)
        for actual, expected in zip(result.shap_values, case["expected_shap"])
    )
    efficiency_err = abs(
        (engine.base_log_odds + sum(result.shap_values)) - result.raw_margin
    )

    assert raw_diff < PARITY_TOLERANCE, f"Case {case_idx} raw_margin diff={raw_diff}"
    assert prob_diff < PARITY_TOLERANCE, f"Case {case_idx} calibrated_prob diff={prob_diff}"
    assert max_shap_diff < PARITY_TOLERANCE, f"Case {case_idx} max_shap_diff={max_shap_diff}"
    assert efficiency_err < PARITY_TOLERANCE, f"Case {case_idx} efficiency_err={efficiency_err}"


def test_isotonic_calibrator_fallback() -> None:
    """Verify calibrate_margin supports isotonic piecewise interpolation fallback."""
    iso_cal = {
        "method": "isotonic",
        "x_thresholds": [0.1, 0.5, 0.9],
        "y_thresholds": [0.05, 0.45, 0.95],
    }
    # raw_margin=0.0 -> raw_prob=0.5 -> exact midpoint 0.45
    assert abs(calibrate_margin(0.0, iso_cal) - 0.45) < 1e-9
    # Clamps below lower bound and above upper bound
    assert abs(calibrate_margin(-10.0, iso_cal) - 0.05) < 1e-9
    assert abs(calibrate_margin(10.0, iso_cal) - 0.95) < 1e-9


def test_feature_builder_and_business_mapper_parity_on_seed_deals() -> None:
    """Verify feature_builder + tree_engine reproduce seeded probabilities and clean text."""
    settings = get_settings()
    with settings.active_pipeline_seed_path.open("r", encoding="utf-8") as fh:
        seed_deals = json.load(fh)

    engine = get_tree_engine()
    schema = get_feature_schema()

    for deal in seed_deals[:10]:
        vec = build_feature_vector(deal, schema=schema)
        assert len(vec) == 21
        res = engine.score_vector(vec, compute_shap=True)
        assert res.shap_values is not None

        # Seed JSON rounds ratio_days_* to 4 decimals, so allow tiny tolerance (~2e-3)
        assert abs(res.calibrated_prob - deal["ml_win_probability"]) < 5e-3

        impacts = shap_log_odds_to_prob_impacts(
            res.shap_values,
            res.calibrated_prob,
            res.base_probability,
            calibrator=engine.calibrator,
        )
        expected_delta_pct = (res.calibrated_prob - res.base_probability) * 100.0
        assert abs(sum(impacts) - expected_delta_pct) < 1e-6

        drivers = map_shap_drivers(
            feature_vector=vec,
            shap_values=res.shap_values,
            calibrated_prob=res.calibrated_prob,
            base_prob=res.base_probability,
            raw_deal=deal,
            schema=schema,
            calibrator=engine.calibrator,
        )
        assert len(drivers) == 21
        assert not contains_forbidden_dash(drivers)
