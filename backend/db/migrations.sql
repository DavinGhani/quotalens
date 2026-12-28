CREATE TABLE IF NOT EXISTS deals (
    deal_id TEXT PRIMARY KEY,
    hubspot_deal_id TEXT,
    company_name TEXT NOT NULL,
    deal_name TEXT NOT NULL,
    owner_name TEXT NOT NULL,
    region TEXT NOT NULL,
    route_to_market TEXT NOT NULL,
    competitor_type TEXT NOT NULL,
    supplies_group TEXT NOT NULL,
    supplies_subgroup TEXT NOT NULL,
    crm_stage TEXT NOT NULL,
    crm_stage_weight REAL NOT NULL,
    amount_usd REAL NOT NULL,
    elapsed_days_in_sales_stage INTEGER NOT NULL,
    sales_stage_change_count INTEGER NOT NULL,
    total_days_identified INTEGER NOT NULL,
    ratio_days_identified REAL NOT NULL,
    ratio_days_validated REAL NOT NULL,
    ratio_days_qualified REAL NOT NULL,
    client_size_by_revenue INTEGER NOT NULL,
    client_size_by_employee_count INTEGER NOT NULL,
    revenue_past_two_years INTEGER NOT NULL,
    ml_win_probability REAL NOT NULL,
    risk_tier TEXT NOT NULL,
    top_risk_driver TEXT NOT NULL,
    expected_close_date TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS rescue_plans (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    deal_id TEXT NOT NULL,
    diagnosis TEXT NOT NULL,
    ae_action_steps_json TEXT NOT NULL,
    reengagement_subject TEXT NOT NULL,
    reengagement_body TEXT NOT NULL,
    provider TEXT NOT NULL,
    created_at TEXT NOT NULL,
    FOREIGN KEY (deal_id) REFERENCES deals(deal_id)
);

CREATE TABLE IF NOT EXISTS sync_audit_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    idempotency_key TEXT NOT NULL UNIQUE,
    deal_id TEXT NOT NULL,
    target_system TEXT NOT NULL,
    action_type TEXT NOT NULL,
    execution_mode TEXT NOT NULL,
    status TEXT NOT NULL,
    http_status INTEGER,
    payload_json TEXT NOT NULL,
    response_summary TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS batch_jobs (
    batch_id TEXT PRIMARY KEY,
    filename TEXT NOT NULL,
    row_count INTEGER NOT NULL,
    crm_weighted_total REAL NOT NULL,
    ml_calibrated_total REAL NOT NULL,
    high_risk_count INTEGER NOT NULL,
    created_at TEXT NOT NULL
);
