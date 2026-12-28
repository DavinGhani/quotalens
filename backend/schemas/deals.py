"""Pydantic v2 contracts for health, executive overview, deals, and What-If simulation."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field


class ModelBenchmark(BaseModel):
    """Holdout evaluation metrics for a model variant."""

    model: str
    roc_auc: float
    pr_auc: float
    log_loss: float
    brier_score: float
    ece: float


class HealthResponse(BaseModel):
    """Response payload for GET /api/health."""

    status: Literal["ok"] = "ok"
    integration_mode: Literal["DRY_RUN", "LIVE"]
    model_version: str
    selected_calibrator: str
    dataset: str
    total_cleaned_rows: int
    holdout_metrics: ModelBenchmark
    holdout_benchmarks: dict[str, ModelBenchmark]


class OverviewKPIs(BaseModel):
    """Executive pipeline health and forecast KPIs."""

    total_open_pipeline_usd: float
    open_deal_count: int
    crm_weighted_forecast_usd: float
    ml_calibrated_forecast_usd: float
    forecast_gap_usd: float
    forecast_gap_pct: float
    revenue_at_risk_usd: float
    high_risk_deal_count: int
    sales_velocity_usd_per_day: float
    average_deal_size_usd: float
    predicted_win_rate: float
    median_sales_cycle_days: float


class StageBreakdownItem(BaseModel):
    """Stage-level comparison between CRM Weighted and ML Calibrated Forecast."""

    stage: str
    deal_count: int
    open_pipeline_usd: float
    crm_weighted_usd: float
    ml_calibrated_usd: float
    forecast_gap_usd: float


class RiskDistributionItem(BaseModel):
    """Pipeline distribution across Healthy, Watchlist, and High Risk tiers."""

    risk_tier: str
    deal_count: int
    amount_usd: float
    pct_of_pipeline: float


class OverviewFilters(BaseModel):
    """Echo of active query filters."""

    region: str | None = None
    route_to_market: str | None = None
    risk_tier: str | None = None


class OverviewFilterOptions(BaseModel):
    """Available filter values for dashboard dropdowns."""

    regions: list[str]
    route_to_markets: list[str]
    risk_tiers: list[str]


class DealSummary(BaseModel):
    """Summary representation of an active pipeline deal."""

    deal_id: str
    hubspot_deal_id: str | None = None
    company_name: str
    deal_name: str
    owner_name: str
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
    crm_expected_revenue_usd: float
    ml_expected_revenue_usd: float
    revenue_at_risk_usd: float
    risk_tier: str
    top_risk_driver: str
    expected_close_date: str
    updated_at: str


class OverviewResponse(BaseModel):
    """Response payload for GET /api/overview."""

    kpis: OverviewKPIs
    filters_applied: OverviewFilters
    filter_options: OverviewFilterOptions
    stage_breakdown: list[StageBreakdownItem]
    risk_distribution: list[RiskDistributionItem]
    priority_deals: list[DealSummary]


class DealsListResponse(BaseModel):
    """Paginated response payload for GET /api/deals."""

    items: list[DealSummary]
    total: int
    page: int
    limit: int
    total_pages: int


class ShapDriver(BaseModel):
    """Single feature attribution translated to business-readable probability impact."""

    feature: str
    label: str
    display_value: str
    raw_value: float
    shap_log_odds: float
    impact_pct: float
    direction: Literal["positive", "negative"]
    business_sentence: str


class SliderBound(BaseModel):
    """Min, max, and median bounds for What-If simulator sliders."""

    min: int
    max: int
    median: int


class DealDetailResponse(DealSummary):
    """Detailed deal profile with exact TreeSHAP drivers and simulator metadata."""

    ratio_days_identified: float
    ratio_days_validated: float
    ratio_days_qualified: float
    client_size_by_revenue: int
    client_size_by_employee_count: int
    revenue_past_two_years: int
    base_probability: float
    calibrated_probability: float
    raw_margin: float
    top_shap_drivers: list[ShapDriver]
    all_shap_drivers: list[ShapDriver]
    slider_bounds: dict[str, SliderBound]
    categorical_options: dict[str, list[str]]


class SimulateRequest(BaseModel):
    """What-If simulator overrides (none of these mutate persisted database state)."""

    elapsed_days_in_sales_stage: int | None = Field(default=None, ge=0, le=365)
    sales_stage_change_count: int | None = Field(default=None, ge=0, le=50)
    amount_usd: float | None = Field(default=None, gt=0, le=50_000_000)
    route_to_market: str | None = None
    competitor_type: str | None = None
    total_days_identified: int | None = Field(default=None, ge=0, le=730)
    region: str | None = None
    supplies_group: str | None = None
    supplies_subgroup: str | None = None


class SimulateResponse(BaseModel):
    """Response payload for POST /api/deals/{deal_id}/simulate."""

    deal_id: str
    base_probability: float
    baseline_prob: float
    simulated_prob: float
    delta_prob: float
    delta_prob_pct: float
    baseline_risk_tier: str
    simulated_risk_tier: str
    baseline_expected_revenue: float
    simulated_expected_revenue: float
    delta_expected_revenue: float
    overrides_applied: dict[str, Any]
    simulated_shap_drivers: list[ShapDriver]
