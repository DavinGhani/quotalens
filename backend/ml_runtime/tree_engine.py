"""Pure-Python LightGBM inference engine, flat-list TreeSHAP, and probability calibrator.

Zero dependency on lightgbm, shap, numpy, scipy, or pandas. Preserves full
IEEE-754 float64 precision and honors LightGBM missing_type (mt) and
default_left (dl) routing rules for exact parity (< 1e-5) with LightGBM + SHAP.
"""

from __future__ import annotations

from bisect import bisect_right
from dataclasses import dataclass
from functools import lru_cache
import json
import math
from pathlib import Path
from typing import Any, Mapping, Sequence

from backend.core.config import get_settings
from backend.ml_runtime.feature_builder import (
    build_feature_vector,
    classify_risk,
    get_feature_schema,
)


def _convert_categorical_sets(node: dict[str, Any]) -> None:
    """In-place convert categorical split thresholds ('==') into frozensets for O(1) lookup."""
    if "v" in node:
        return
    if node["dt"] == "==":
        node["t"] = frozenset(int(x) for x in node["t"])
    _convert_categorical_sets(node["l"])
    _convert_categorical_sets(node["r"])


def _go_left(val: Any, node: Mapping[str, Any]) -> bool:
    """Evaluate a LightGBM split node respecting missing_type (mt) and default_left (dl)."""
    if val is None or (isinstance(val, float) and math.isnan(val)):
        return bool(node["dl"])
    if node.get("mt") == "Zero" and val == 0:
        return bool(node["dl"])
    if node["dt"] == "==":
        return int(val) in node["t"]
    return float(val) <= node["t"]


def _extend_path(
    pd_: list[int],
    pz_: list[float],
    po_: list[float],
    pw_: list[float],
    p_z: float,
    p_o: float,
    p_i: int,
) -> tuple[list[int], list[float], list[float], list[float]]:
    """Extend Lundberg TreeSHAP path weights using flat parallel lists."""
    length = len(pd_)
    md = pd_ + [p_i]
    mz = pz_ + [p_z]
    mo = po_ + [p_o]
    mw = pw_ + [1.0 if length == 0 else 0.0]
    inv_l1 = 1.0 / (length + 1)
    for i in range(length - 1, -1, -1):
        w_i = mw[i]
        mw[i + 1] += p_o * w_i * (i + 1) * inv_l1
        mw[i] = p_z * w_i * (length - i) * inv_l1
    return md, mz, mo, mw


def _unwound_weight_sum(
    pz_: list[float],
    po_: list[float],
    pw_: list[float],
    idx: int,
) -> float:
    """Compute sum of unwound subset weights for feature at path index idx."""
    length = len(pw_) - 1
    n = pw_[length]
    d_z = pz_[idx]
    d_o = po_[idx]
    total = 0.0
    l1 = length + 1
    if d_o != 0.0:
        for i in range(length - 1, -1, -1):
            t = pw_[i]
            w_new = (n * l1) / ((i + 1) * d_o)
            total += w_new
            n = t - w_new * d_z * (length - i) / l1
    else:
        for i in range(length - 1, -1, -1):
            total += (pw_[i] * l1) / (d_z * (length - i))
    return total


def _unwind_path(
    pd_: list[int],
    pz_: list[float],
    po_: list[float],
    pw_: list[float],
    idx: int,
) -> tuple[list[int], list[float], list[float], list[float]]:
    """Remove duplicate feature encounter at index idx from the active path."""
    length = len(pd_) - 1
    md = pd_[:idx] + pd_[idx + 1 :]
    mz = pz_[:idx] + pz_[idx + 1 :]
    mo = po_[:idx] + po_[idx + 1 :]
    mw = pw_[:length]
    n = pw_[length]
    d_z = pz_[idx]
    d_o = po_[idx]
    l1 = length + 1
    if d_o != 0.0:
        for i in range(length - 1, -1, -1):
            t = mw[i]
            w_new = (n * l1) / ((i + 1) * d_o)
            mw[i] = w_new
            n = t - w_new * d_z * (length - i) / l1
    else:
        for i in range(length - 1, -1, -1):
            mw[i] = (mw[i] * l1) / (d_z * (length - i))
    return md, mz, mo, mw


def calibrate_margin(raw_margin: float, calibrator: Mapping[str, Any]) -> float:
    """Calibrate raw log-odds using Platt Scaling (or Isotonic Regression fallback)."""
    method = calibrator.get("method", "platt")
    if method == "platt":
        z = float(calibrator["coef"]) * raw_margin + float(calibrator["intercept"])
        clamped = max(min(z, 35.0), -35.0)
        return 1.0 / (1.0 + math.exp(-clamped))

    if method == "isotonic":
        clamped = max(min(raw_margin, 35.0), -35.0)
        raw_prob = 1.0 / (1.0 + math.exp(-clamped))
        xs = calibrator["x_thresholds"]
        ys = calibrator["y_thresholds"]
        if raw_prob <= xs[0]:
            return float(ys[0])
        if raw_prob >= xs[-1]:
            return float(ys[-1])
        pos = bisect_right(xs, raw_prob)
        x0, x1 = float(xs[pos - 1]), float(xs[pos])
        y0, y1 = float(ys[pos - 1]), float(ys[pos])
        frac = (raw_prob - x0) / (x1 - x0) if x1 != x0 else 0.0
        return float(y0 + frac * (y1 - y0))

    raise ValueError(f"Unsupported calibration method: {method!r}")


@dataclass(frozen=True)
class PredictionResult:
    """Output bundle from a pure-Python LightGBM + TreeSHAP inference call."""

    feature_vector: list[float]
    raw_margin: float
    base_log_odds: float
    base_probability: float
    calibrated_prob: float
    risk_tier: str
    shap_values: list[float] | None = None


class TreeEngine:
    """Pure-Python ensemble predictor and exact path-dependent TreeSHAP engine."""

    def __init__(
        self,
        trees_payload: Mapping[str, Any],
        calibrator_payload: Mapping[str, Any],
        feature_schema: Mapping[str, Any] | None = None,
    ) -> None:
        self.model_version: str = str(trees_payload.get("model_version", "quotalens-lgbm-v1"))
        self.feature_names: list[str] = list(trees_payload["feature_names"])
        self.num_features: int = len(self.feature_names)
        self.base_log_odds: float = float(trees_payload["base_log_odds"])
        self.calibrator: dict[str, Any] = dict(calibrator_payload)
        self.feature_schema: dict[str, Any] = dict(feature_schema or get_feature_schema())

        # Deep copy via json round-trip is unnecessary on freshly loaded JSON,
        # convert categorical thresholds in-place to frozensets for O(1) lookup.
        self.trees: list[dict[str, Any]] = list(trees_payload["trees"])
        for tree in self.trees:
            _convert_categorical_sets(tree)

        self.num_trees: int = len(self.trees)
        self.base_probability: float = self.calibrate(self.base_log_odds)

    def predict_raw(self, x_vec: Sequence[float]) -> float:
        """Traverse all trees in float64 precision and sum raw leaf log-odds."""
        total = 0.0
        for tree in self.trees:
            node = tree
            while "v" not in node:
                node = node["l"] if _go_left(x_vec[node["f"]], node) else node["r"]
            total += node["v"]
        return total

    def calibrate(self, raw_margin: float) -> float:
        """Convert raw log-odds margin into a calibrated win probability [0, 1]."""
        return calibrate_margin(raw_margin, self.calibrator)

    def tree_shap(self, x_vec: Sequence[float]) -> list[float]:
        """Compute exact path-dependent TreeSHAP values in log-odds space."""
        phi = [0.0] * self.num_features

        def recurse(
            node: dict[str, Any],
            pd_: list[int],
            pz_: list[float],
            po_: list[float],
            pw_: list[float],
            p_z: float,
            p_o: float,
            p_i: int,
        ) -> None:
            md, mz, mo, mw = _extend_path(pd_, pz_, po_, pw_, p_z, p_o, p_i)
            if "v" in node:
                leaf_val = node["v"]
                for idx in range(1, len(md)):
                    w_sum = _unwound_weight_sum(mz, mo, mw, idx)
                    phi[md[idx]] += w_sum * (mo[idx] - mz[idx]) * leaf_val
                return

            d = node["f"]
            left_is_hot = _go_left(x_vec[d], node)
            hot = node["l"] if left_is_hot else node["r"]
            cold = node["r"] if left_is_hot else node["l"]

            k = -1
            for idx in range(1, len(md)):
                if md[idx] == d:
                    k = idx
                    break

            iz, io = 1.0, 1.0
            if k != -1:
                iz = mz[k]
                io = mo[k]
                md, mz, mo, mw = _unwind_path(md, mz, mo, mw, k)

            inv_c = 1.0 / float(node["c"])
            recurse(hot, md, mz, mo, mw, iz * (float(hot["c"]) * inv_c), io, d)
            recurse(cold, md, mz, mo, mw, iz * (float(cold["c"]) * inv_c), 0.0, d)

        for tree in self.trees:
            recurse(tree, [], [], [], [], 1.0, 1.0, -1)
        return phi

    def score_vector(
        self,
        x_vec: Sequence[float],
        *,
        compute_shap: bool = True,
    ) -> PredictionResult:
        """Score an already-engineered 21-feature vector."""
        vec = [float(v) for v in x_vec]
        raw_margin = self.predict_raw(vec)
        cal_prob = self.calibrate(raw_margin)
        shap_vals = self.tree_shap(vec) if compute_shap else None
        risk_tier = classify_risk(cal_prob, schema=self.feature_schema)
        return PredictionResult(
            feature_vector=vec,
            raw_margin=raw_margin,
            base_log_odds=self.base_log_odds,
            base_probability=self.base_probability,
            calibrated_prob=cal_prob,
            risk_tier=risk_tier,
            shap_values=shap_vals,
        )

    def score_deal(
        self,
        raw_deal: Mapping[str, Any],
        *,
        compute_shap: bool = True,
    ) -> PredictionResult:
        """Transform a raw deal dictionary and run inference (+ optional TreeSHAP)."""
        x_vec = build_feature_vector(raw_deal, schema=self.feature_schema)
        return self.score_vector(x_vec, compute_shap=compute_shap)


@lru_cache(maxsize=2)
def get_tree_engine(
    trees_path: str | None = None,
    calibrator_path: str | None = None,
    schema_path: str | None = None,
) -> TreeEngine:
    """Load model_trees.json and calibrator.json once and return cached TreeEngine."""
    settings = get_settings()
    resolved_trees = Path(trees_path) if trees_path else settings.model_trees_path
    resolved_cal = Path(calibrator_path) if calibrator_path else settings.calibrator_path

    with resolved_trees.open("r", encoding="utf-8") as fh:
        trees_payload = json.load(fh)
    with resolved_cal.open("r", encoding="utf-8") as fh:
        calibrator_payload = json.load(fh)
    schema = get_feature_schema(schema_path)

    return TreeEngine(
        trees_payload=trees_payload,
        calibrator_payload=calibrator_payload,
        feature_schema=schema,
    )


def clear_engine_cache() -> None:
    """Clear cached TreeEngine singleton (useful for tests)."""
    get_tree_engine.cache_clear()
