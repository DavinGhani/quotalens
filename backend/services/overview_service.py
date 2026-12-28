"""Executive forecast aggregation, pipeline health KPIs, and stage/risk breakdowns."""

from __future__ import annotations

import statistics
from typing import Any, Mapping

from backend.core.sanitizer import sanitize_text
from backend.db.turso_client import TursoClient
from backend.ml_runtime.business_mapper import translate_driver_summary
from backend.schemas.deals import (
    DealSummary,
    OverviewFilterOptions,
    OverviewFilters,
    OverviewKPIs,
    OverviewResponse,
    RiskDistributionItem,
    StageBreakdownItem,
)

CANONICAL_STAGE_ORDER: tuple[str, ...] = (
    "Discovery",
    "Validation",
    "Qualification/Proposal",
)
CANONICAL_RISK_TIERS: tuple[str, ...] = ("Healthy", "Watchlist", "High Risk")


def row_to_deal_summary(row: Mapping[str, Any]) -> DealSummary:
    """Convert a database deal row into a validated DealSummary model."""
    amount = float(row["amount_usd"])
    crm_weight = float(row["crm_stage_weight"])
    ml_prob = float(row["ml_win_probability"])
    risk_tier = sanitize_text(str(row["risk_tier"]))

    crm_expected = round(amount * crm_weight, 2)
    ml_expected = round(amount * ml_prob, 2)
    rev_at_risk = round(amount, 2) if risk_tier == "High Risk" else 0.0

    return DealSummary(
        deal_id=str(row["deal_id"]),
        hubspot_deal_id=row.get("hubspot_deal_id"),
        company_name=sanitize_text(str(row["company_name"])),
        deal_name=sanitize_text(str(row["deal_name"])),
        owner_name=sanitize_text(str(row["owner_name"])),
        region=sanitize_text(str(row["region"])),
        route_to_market=sanitize_text(str(row["route_to_market"])),
        competitor_type=sanitize_text(str(row["competitor_type"])),
        supplies_group=sanitize_text(str(row["supplies_group"])),
        supplies_subgroup=sanitize_text(str(row["supplies_subgroup"])),
        crm_stage=sanitize_text(str(row["crm_stage"])),
        crm_stage_weight=round(crm_weight, 4),
        amount_usd=round(amount, 2),
        elapsed_days_in_sales_stage=int(row["elapsed_days_in_sales_stage"]),
        sales_stage_change_count=int(row["sales_stage_change_count"]),
        total_days_identified=int(row["total_days_identified"]),
        ml_win_probability=round(ml_prob, 4),
        crm_expected_revenue_usd=crm_expected,
        ml_expected_revenue_usd=ml_expected,
        revenue_at_risk_usd=rev_at_risk,
        risk_tier=risk_tier,
        top_risk_driver=translate_driver_summary(str(row["top_risk_driver"])),
        expected_close_date=str(row["expected_close_date"]),
        updated_at=str(row["updated_at"]),
    )


async def get_filter_options(db: TursoClient) -> OverviewFilterOptions:
    """Retrieve available region and route_to_market values from the deals table."""
    region_rows = await db.fetch_all("SELECT DISTINCT region FROM deals ORDER BY region ASC")
    rtm_rows = await db.fetch_all(
        "SELECT DISTINCT route_to_market FROM deals ORDER BY route_to_market ASC"
    )
    return OverviewFilterOptions(
        regions=[sanitize_text(str(r["region"])) for r in region_rows],
        route_to_markets=[sanitize_text(str(r["route_to_market"])) for r in rtm_rows],
        risk_tiers=list(CANONICAL_RISK_TIERS),
    )


async def build_overview(
    db: TursoClient,
    *,
    region: str | None = None,
    route_to_market: str | None = None,
    risk_tier: str | None = None,
    priority_limit: int = 10,
) -> OverviewResponse:
    """Compute executive KPIs, stage breakdown, risk distribution, and priority deals."""
    where_clauses: list[str] = []
    params: list[Any] = []

    if region:
        where_clauses.append("region = ?")
        params.append(region.strip())
    if route_to_market:
        where_clauses.append("route_to_market = ?")
        params.append(route_to_market.strip())
    if risk_tier:
        where_clauses.append("risk_tier = ?")
        params.append(risk_tier.strip())

    sql = "SELECT * FROM deals"
    if where_clauses:
        sql += " WHERE " + " AND ".join(where_clauses)

    rows = await db.fetch_all(sql, params)
    filter_options = await get_filter_options(db)

    open_count = len(rows)
    total_pipeline = sum(float(r["amount_usd"]) for r in rows)
    crm_weighted = sum(float(r["amount_usd"]) * float(r["crm_stage_weight"]) for r in rows)
    ml_calibrated = sum(float(r["amount_usd"]) * float(r["ml_win_probability"]) for r in rows)
    forecast_gap = ml_calibrated - crm_weighted
    forecast_gap_pct = (forecast_gap / crm_weighted * 100.0) if crm_weighted > 0.0 else 0.0

    high_risk_rows = [r for r in rows if str(r["risk_tier"]) == "High Risk"]
    revenue_at_risk = sum(float(r["amount_usd"]) for r in high_risk_rows)
    high_risk_count = len(high_risk_rows)

    if open_count > 0:
        avg_deal_size = total_pipeline / open_count
        predicted_win_rate = sum(float(r["ml_win_probability"]) for r in rows) / open_count
        median_cycle = float(statistics.median(int(r["total_days_identified"]) for r in rows))
        sales_velocity = (open_count * avg_deal_size * predicted_win_rate) / max(median_cycle, 1.0)
    else:
        avg_deal_size = 0.0
        predicted_win_rate = 0.0
        median_cycle = 0.0
        sales_velocity = 0.0

    kpis = OverviewKPIs(
        total_open_pipeline_usd=round(total_pipeline, 2),
        open_deal_count=open_count,
        crm_weighted_forecast_usd=round(crm_weighted, 2),
        ml_calibrated_forecast_usd=round(ml_calibrated, 2),
        forecast_gap_usd=round(forecast_gap, 2),
        forecast_gap_pct=round(forecast_gap_pct, 2),
        revenue_at_risk_usd=round(revenue_at_risk, 2),
        high_risk_deal_count=high_risk_count,
        sales_velocity_usd_per_day=round(sales_velocity, 2),
        average_deal_size_usd=round(avg_deal_size, 2),
        predicted_win_rate=round(predicted_win_rate, 4),
        median_sales_cycle_days=round(median_cycle, 1),
    )

    # Stage breakdown
    stage_buckets: dict[str, dict[str, float]] = {
        stage: {"count": 0, "pipeline": 0.0, "crm": 0.0, "ml": 0.0}
        for stage in CANONICAL_STAGE_ORDER
    }
    for row in rows:
        stage = sanitize_text(str(row["crm_stage"]))
        if stage not in stage_buckets:
            stage_buckets[stage] = {"count": 0, "pipeline": 0.0, "crm": 0.0, "ml": 0.0}
        amt = float(row["amount_usd"])
        stage_buckets[stage]["count"] += 1
        stage_buckets[stage]["pipeline"] += amt
        stage_buckets[stage]["crm"] += amt * float(row["crm_stage_weight"])
        stage_buckets[stage]["ml"] += amt * float(row["ml_win_probability"])

    stage_breakdown = [
        StageBreakdownItem(
            stage=stage,
            deal_count=int(stats["count"]),
            open_pipeline_usd=round(stats["pipeline"], 2),
            crm_weighted_usd=round(stats["crm"], 2),
            ml_calibrated_usd=round(stats["ml"], 2),
            forecast_gap_usd=round(stats["ml"] - stats["crm"], 2),
        )
        for stage, stats in stage_buckets.items()
    ]

    # Risk distribution
    risk_buckets: dict[str, dict[str, float]] = {
        tier: {"count": 0, "amount": 0.0} for tier in CANONICAL_RISK_TIERS
    }
    for row in rows:
        tier = sanitize_text(str(row["risk_tier"]))
        if tier not in risk_buckets:
            risk_buckets[tier] = {"count": 0, "amount": 0.0}
        risk_buckets[tier]["count"] += 1
        risk_buckets[tier]["amount"] += float(row["amount_usd"])

    risk_distribution = [
        RiskDistributionItem(
            risk_tier=tier,
            deal_count=int(stats["count"]),
            amount_usd=round(stats["amount"], 2),
            pct_of_pipeline=(
                round((stats["amount"] / total_pipeline) * 100.0, 2)
                if total_pipeline > 0.0
                else 0.0
            ),
        )
        for tier, stats in risk_buckets.items()
    ]

    # Priority deals requiring immediate action (highest Revenue at Risk first)
    summaries = [row_to_deal_summary(row) for row in rows]
    summaries.sort(
        key=lambda d: (
            1 if d.risk_tier == "High Risk" else 0,
            d.amount_usd * (1.0 - d.ml_win_probability),
            d.amount_usd,
        ),
        reverse=True,
    )

    return OverviewResponse(
        kpis=kpis,
        filters_applied=OverviewFilters(
            region=region.strip() if region else None,
            route_to_market=route_to_market.strip() if route_to_market else None,
            risk_tier=risk_tier.strip() if risk_tier else None,
        ),
        filter_options=filter_options,
        stage_breakdown=stage_breakdown,
        risk_distribution=risk_distribution,
        priority_deals=summaries[:priority_limit],
    )
