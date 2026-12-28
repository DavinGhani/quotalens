"""Pydantic v2 contracts for batch CSV scoring and forecast export."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel


class BatchScoredRow(BaseModel):
    """Single scored deal row from batch CSV upload or sample holdout batch."""

    row_index: int
    opportunity_number: str
    region: str
    route_to_market: str
    competitor_type: str
    supplies_group: str
    supplies_subgroup: str
    crm_stage: str
    crm_stage_weight: float
    amount_usd: float
    elapsed_days_in_sales_stage: int
    sales_stage_change_count: int
    total_days_identified: int
    ml_win_probability: float
    risk_tier: str
    crm_expected_revenue_usd: float
    ml_expected_revenue_usd: float
    forecast_gap_usd: float
    top_risk_driver: str


class BatchSummary(BaseModel):
    """Aggregate forecast comparison and risk summary for a scored CSV batch."""

    row_count: int
    total_pipeline_usd: float
    crm_weighted_total: float
    ml_calibrated_total: float
    forecast_gap_usd: float
    forecast_gap_pct: float
    high_risk_count: int
    watchlist_count: int
    healthy_count: int
    revenue_at_risk_usd: float


class BatchScoreResponse(BaseModel):
    """Response payload for POST /api/batch/score."""

    batch_id: str
    filename: str
    source: Literal["uploaded_csv", "sample_holdout"]
    summary: BatchSummary
    rows: list[BatchScoredRow]
    csv_export: str
    created_at: str
