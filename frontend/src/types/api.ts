/**
 * TypeScript API contracts matching FastAPI Pydantic v2 schemas in api/schemas/.
 */

export type IntegrationMode = "DRY_RUN" | "LIVE";
export type RiskTier = "Healthy" | "Watchlist" | "High Risk" | string;

export interface ModelBenchmark {
  model: string;
  roc_auc: number;
  pr_auc: number;
  log_loss: number;
  brier_score: number;
  ece: number;
}

export interface HealthResponse {
  status: "ok";
  integration_mode: IntegrationMode;
  model_version: string;
  selected_calibrator: string;
  dataset: string;
  total_cleaned_rows: number;
  holdout_metrics: ModelBenchmark;
  holdout_benchmarks: Record<string, ModelBenchmark>;
}

export interface OverviewKPIs {
  total_open_pipeline_usd: number;
  open_deal_count: number;
  crm_weighted_forecast_usd: number;
  ml_calibrated_forecast_usd: number;
  forecast_gap_usd: number;
  forecast_gap_pct: number;
  revenue_at_risk_usd: number;
  high_risk_deal_count: number;
  sales_velocity_usd_per_day: number;
  average_deal_size_usd: number;
  predicted_win_rate: number;
  median_sales_cycle_days: number;
}

export interface StageBreakdownItem {
  stage: string;
  deal_count: number;
  open_pipeline_usd: number;
  crm_weighted_usd: number;
  ml_calibrated_usd: number;
  forecast_gap_usd: number;
}

export interface RiskDistributionItem {
  risk_tier: RiskTier;
  deal_count: number;
  amount_usd: number;
  pct_of_pipeline: number;
}

export interface OverviewFilters {
  region: string | null;
  route_to_market: string | null;
  risk_tier: string | null;
}

export interface OverviewFilterOptions {
  regions: string[];
  route_to_markets: string[];
  risk_tiers: string[];
}

export interface DealSummary {
  deal_id: string;
  hubspot_deal_id: string | null;
  company_name: string;
  deal_name: string;
  owner_name: string;
  region: string;
  route_to_market: string;
  competitor_type: string;
  supplies_group: string;
  supplies_subgroup: string;
  crm_stage: string;
  crm_stage_weight: number;
  amount_usd: number;
  elapsed_days_in_sales_stage: number;
  sales_stage_change_count: number;
  total_days_identified: number;
  ml_win_probability: number;
  crm_expected_revenue_usd: number;
  ml_expected_revenue_usd: number;
  revenue_at_risk_usd: number;
  risk_tier: RiskTier;
  top_risk_driver: string;
  expected_close_date: string;
  updated_at: string;
}

export interface OverviewResponse {
  kpis: OverviewKPIs;
  filters_applied: OverviewFilters;
  filter_options: OverviewFilterOptions;
  stage_breakdown: StageBreakdownItem[];
  risk_distribution: RiskDistributionItem[];
  priority_deals: DealSummary[];
}

export interface DealsListResponse {
  items: DealSummary[];
  total: number;
  page: number;
  limit: number;
  total_pages: number;
}

export interface ShapDriver {
  feature: string;
  label: string;
  display_value: string;
  raw_value: number;
  shap_log_odds: number;
  impact_pct: number;
  direction: "positive" | "negative";
  business_sentence: string;
}

export interface SliderBound {
  min: number;
  max: number;
  median: number;
}

export interface DealDetailResponse extends DealSummary {
  ratio_days_identified: number;
  ratio_days_validated: number;
  ratio_days_qualified: number;
  client_size_by_revenue: number;
  client_size_by_employee_count: number;
  revenue_past_two_years: number;
  base_probability: number;
  calibrated_probability: number;
  raw_margin: number;
  top_shap_drivers: ShapDriver[];
  all_shap_drivers: ShapDriver[];
  slider_bounds: Record<string, SliderBound>;
  categorical_options: Record<string, string[]>;
}

export interface SimulateRequest {
  elapsed_days_in_sales_stage?: number;
  sales_stage_change_count?: number;
  amount_usd?: number;
  route_to_market?: string;
  competitor_type?: string;
  total_days_identified?: number;
  region?: string;
  supplies_group?: string;
  supplies_subgroup?: string;
}

export interface SimulateResponse {
  deal_id: string;
  base_probability: number;
  baseline_prob: number;
  simulated_prob: number;
  delta_prob: number;
  delta_prob_pct: number;
  baseline_risk_tier: RiskTier;
  simulated_risk_tier: RiskTier;
  baseline_expected_revenue: number;
  simulated_expected_revenue: number;
  delta_expected_revenue: number;
  overrides_applied: Record<string, unknown>;
  simulated_shap_drivers: ShapDriver[];
}

export interface RescuePlanRequest {
  force_regenerate?: boolean;
}

export interface RescuePlanResponse {
  deal_id: string;
  diagnosis: string;
  ae_action_steps: string[];
  reengagement_subject: string;
  reengagement_body: string;
  provider: string;
  cached: boolean;
  created_at: string;
}

export interface HubSpotSyncRequest {
  deal_id: string;
  include_rescue_task?: boolean;
}

export interface HubSpotSyncResponse {
  deal_id: string;
  target_system: "hubspot";
  action_type: string;
  execution_mode: IntegrationMode;
  status: "SYNCED" | "DRY_RUN_LOGGED" | "DUPLICATE_SKIPPED" | "FAILED";
  http_status: number | null;
  idempotency_key: string;
  payload: Record<string, unknown>;
  response_summary: string;
  created_at: string;
}

export interface DiscordEscalateRequest {
  deal_id: string;
  note?: string;
}

export interface DiscordEscalateResponse {
  deal_id: string;
  target_system: "discord";
  action_type: string;
  execution_mode: IntegrationMode;
  status: "SENT" | "SYNCED" | "DRY_RUN_LOGGED" | "DUPLICATE_SKIPPED" | "FAILED";
  http_status: number | null;
  idempotency_key: string;
  payload: Record<string, unknown>;
  response_summary: string;
  created_at: string;
}

export interface AuditLogItem {
  id: number;
  idempotency_key: string;
  deal_id: string;
  target_system: string;
  action_type: string;
  execution_mode: string;
  status: string;
  http_status: number | null;
  payload: Record<string, unknown>;
  response_summary: string;
  created_at: string;
}

export interface AuditLogsResponse {
  items: AuditLogItem[];
  total: number;
  limit: number;
}

export interface BatchScoredRow {
  row_index: number;
  opportunity_number: string;
  region: string;
  route_to_market: string;
  competitor_type: string;
  supplies_group: string;
  supplies_subgroup: string;
  crm_stage: string;
  crm_stage_weight: number;
  amount_usd: number;
  elapsed_days_in_sales_stage: number;
  sales_stage_change_count: number;
  total_days_identified: number;
  ml_win_probability: number;
  risk_tier: RiskTier;
  crm_expected_revenue_usd: number;
  ml_expected_revenue_usd: number;
  forecast_gap_usd: number;
  top_risk_driver: string;
}

export interface BatchSummary {
  row_count: number;
  total_pipeline_usd: number;
  crm_weighted_total: number;
  ml_calibrated_total: number;
  forecast_gap_usd: number;
  forecast_gap_pct: number;
  high_risk_count: number;
  watchlist_count: number;
  healthy_count: number;
  revenue_at_risk_usd: number;
}

export interface BatchScoreResponse {
  batch_id: string;
  filename: string;
  source: "uploaded_csv" | "sample_holdout";
  summary: BatchSummary;
  rows: BatchScoredRow[];
  csv_export: string;
  created_at: string;
}
