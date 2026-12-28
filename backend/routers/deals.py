"""Active deals listing, SHAP deal inspector, and real-time What-If simulator."""

from __future__ import annotations

import math
from typing import Any

from fastapi import APIRouter, Body, Depends, HTTPException, Query, status

from backend.core.rate_limit import rate_limit_dependency
from backend.core.sanitizer import sanitize_text
from backend.db.turso_client import TursoClient, get_db
from backend.ml_runtime.business_mapper import map_shap_drivers
from backend.ml_runtime.feature_builder import CAT_FEATURE_TO_SCHEMA_KEY, get_feature_schema
from backend.ml_runtime.tree_engine import get_tree_engine
from backend.schemas.deals import (
    DealDetailResponse,
    DealsListResponse,
    ShapDriver,
    SimulateRequest,
    SimulateResponse,
    SliderBound,
)
from backend.schemas.rescue import RescuePlanRequest, RescuePlanResponse
from backend.services.gemini_service import generate_rescue_plan
from backend.services.overview_service import row_to_deal_summary

router = APIRouter(prefix="/api", tags=["deals"])

SORT_EXPRESSIONS: dict[str, str] = {
    "risk_desc": "ml_win_probability ASC, amount_usd DESC",
    "risk_asc": "ml_win_probability DESC, amount_usd DESC",
    "prob_asc": "ml_win_probability ASC, amount_usd DESC",
    "prob_desc": "ml_win_probability DESC, amount_usd DESC",
    "revenue_at_risk_desc": (
        "CASE WHEN risk_tier = 'High Risk' THEN 1 ELSE 0 END DESC, "
        "(amount_usd * (1.0 - ml_win_probability)) DESC, amount_usd DESC"
    ),
    "amount_desc": "amount_usd DESC, ml_win_probability ASC",
    "amount_asc": "amount_usd ASC, ml_win_probability ASC",
    "elapsed_desc": "elapsed_days_in_sales_stage DESC, amount_usd DESC",
    "elapsed_asc": "elapsed_days_in_sales_stage ASC, amount_usd DESC",
    "close_date_asc": "expected_close_date ASC, amount_usd DESC",
}


def _extract_categorical_options(schema: dict[str, Any]) -> dict[str, list[str]]:
    mappings = schema.get("categorical_mappings", {})
    return {
        feat_key: sorted(mappings.get(schema_key, {}).keys())
        for feat_key, schema_key in CAT_FEATURE_TO_SCHEMA_KEY.items()
    }


def _extract_slider_bounds(schema: dict[str, Any]) -> dict[str, SliderBound]:
    raw_bounds = schema.get("slider_bounds", {})
    return {
        key: SliderBound(
            min=int(val["min"]),
            max=int(val["max"]),
            median=int(val["median"]),
        )
        for key, val in raw_bounds.items()
    }


@router.get("/deals", response_model=DealsListResponse)
async def list_deals(
    search: str | None = Query(default=None, description="Search deal ID, company, deal name, or AE"),
    region: str | None = Query(default=None, description="Filter by sales region"),
    route_to_market: str | None = Query(default=None, description="Filter by route to market"),
    risk_tier: str | None = Query(default=None, description="Filter by risk tier"),
    crm_stage: str | None = Query(default=None, description="Filter by CRM stage"),
    sort_by: str = Query(
        default="risk_desc",
        description="Sort order: risk_desc, risk_asc, revenue_at_risk_desc, amount_desc, amount_asc, prob_asc, prob_desc, elapsed_desc, close_date_asc",
    ),
    page: int = Query(default=1, ge=1),
    limit: int = Query(default=20, ge=1, le=200),
    db: TursoClient = Depends(get_db),
) -> DealsListResponse:
    """Return paginated, filtered, and sorted active pipeline deals."""
    order_clause = SORT_EXPRESSIONS.get(sort_by)
    if order_clause is None:
        allowed = ", ".join(sorted(SORT_EXPRESSIONS.keys()))
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid sort_by value '{sort_by}'. Allowed values: {allowed}.",
        )

    where_clauses: list[str] = []
    params: list[Any] = []

    if search and search.strip():
        pattern = f"%{search.strip().lower()}%"
        where_clauses.append(
            "(LOWER(deal_id) LIKE ? OR LOWER(company_name) LIKE ? "
            "OR LOWER(deal_name) LIKE ? OR LOWER(owner_name) LIKE ? "
            "OR LOWER(supplies_subgroup) LIKE ?)"
        )
        params.extend([pattern, pattern, pattern, pattern, pattern])

    if region:
        where_clauses.append("region = ?")
        params.append(region.strip())
    if route_to_market:
        where_clauses.append("route_to_market = ?")
        params.append(route_to_market.strip())
    if risk_tier:
        where_clauses.append("risk_tier = ?")
        params.append(risk_tier.strip())
    if crm_stage:
        where_clauses.append("crm_stage = ?")
        params.append(crm_stage.strip())

    where_sql = (" WHERE " + " AND ".join(where_clauses)) if where_clauses else ""

    count_row = await db.fetch_one(f"SELECT COUNT(*) AS total FROM deals{where_sql}", params)
    total = int(count_row["total"]) if count_row else 0
    total_pages = max(1, math.ceil(total / limit)) if total > 0 else 0
    offset = (page - 1) * limit

    rows = await db.fetch_all(
        f"SELECT * FROM deals{where_sql} ORDER BY {order_clause} LIMIT ? OFFSET ?",
        [*params, limit, offset],
    )
    items = [row_to_deal_summary(row) for row in rows]

    return DealsListResponse(
        items=items,
        total=total,
        page=page,
        limit=limit,
        total_pages=total_pages,
    )


@router.get("/deals/{deal_id}", response_model=DealDetailResponse)
async def get_deal_detail(
    deal_id: str,
    db: TursoClient = Depends(get_db),
) -> DealDetailResponse:
    """Return full deal profile, exact TreeSHAP business drivers, and simulator bounds."""
    row = await db.fetch_one("SELECT * FROM deals WHERE deal_id = ?", [deal_id])
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Deal '{deal_id}' was not found.",
        )

    engine = get_tree_engine()
    schema = get_feature_schema()
    prediction = engine.score_deal(row, compute_shap=True)
    assert prediction.shap_values is not None

    all_drivers_raw = map_shap_drivers(
        feature_vector=prediction.feature_vector,
        shap_values=prediction.shap_values,
        calibrated_prob=prediction.calibrated_prob,
        base_prob=prediction.base_probability,
        raw_deal=row,
        schema=schema,
        calibrator=engine.calibrator,
    )
    all_drivers = [ShapDriver.model_validate(d) for d in all_drivers_raw]
    summary = row_to_deal_summary(row)

    return DealDetailResponse(
        **summary.model_dump(),
        ratio_days_identified=round(float(row["ratio_days_identified"]), 4),
        ratio_days_validated=round(float(row["ratio_days_validated"]), 4),
        ratio_days_qualified=round(float(row["ratio_days_qualified"]), 4),
        client_size_by_revenue=int(row["client_size_by_revenue"]),
        client_size_by_employee_count=int(row["client_size_by_employee_count"]),
        revenue_past_two_years=int(row["revenue_past_two_years"]),
        base_probability=round(prediction.base_probability, 6),
        calibrated_probability=round(prediction.calibrated_prob, 6),
        raw_margin=round(prediction.raw_margin, 6),
        top_shap_drivers=all_drivers[:5],
        all_shap_drivers=all_drivers,
        slider_bounds=_extract_slider_bounds(schema),
        categorical_options=_extract_categorical_options(schema),
    )


@router.post("/deals/{deal_id}/simulate", response_model=SimulateResponse)
async def simulate_deal(
    deal_id: str,
    payload: SimulateRequest,
    db: TursoClient = Depends(get_db),
) -> SimulateResponse:
    """Run real-time What-If probability and SHAP simulation without mutating the database."""
    row = await db.fetch_one("SELECT * FROM deals WHERE deal_id = ?", [deal_id])
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Deal '{deal_id}' was not found.",
        )

    schema = get_feature_schema()
    cat_mappings = schema.get("categorical_mappings", {})
    overrides = payload.model_dump(exclude_none=True)

    # Validate categorical overrides cleanly against feature_schema.json
    for feat_key, schema_key in CAT_FEATURE_TO_SCHEMA_KEY.items():
        if feat_key in overrides:
            allowed_values = cat_mappings.get(schema_key, {})
            candidate = str(overrides[feat_key]).strip()
            if candidate not in allowed_values:
                valid_list = ", ".join(sorted(allowed_values.keys()))
                raise HTTPException(
                    status_code=422,
                    detail=(
                        f"Invalid value '{candidate}' for '{feat_key}'. "
                        f"Allowed values: {valid_list}."
                    ),
                )
            overrides[feat_key] = candidate

    engine = get_tree_engine()

    # Baseline inference from persisted deal state
    baseline_pred = engine.score_deal(row, compute_shap=False)
    baseline_amount = float(row["amount_usd"])
    baseline_expected_rev = baseline_amount * baseline_pred.calibrated_prob

    # Simulated copy in memory only (database is never modified)
    simulated_deal = dict(row)
    simulated_deal.update(overrides)
    sim_pred = engine.score_deal(simulated_deal, compute_shap=True)
    assert sim_pred.shap_values is not None

    simulated_amount = float(simulated_deal["amount_usd"])
    simulated_expected_rev = simulated_amount * sim_pred.calibrated_prob

    delta_prob = sim_pred.calibrated_prob - baseline_pred.calibrated_prob
    delta_expected_rev = simulated_expected_rev - baseline_expected_rev

    sim_drivers_raw = map_shap_drivers(
        feature_vector=sim_pred.feature_vector,
        shap_values=sim_pred.shap_values,
        calibrated_prob=sim_pred.calibrated_prob,
        base_prob=sim_pred.base_probability,
        raw_deal=simulated_deal,
        schema=schema,
        calibrator=engine.calibrator,
        top_n=5,
    )
    sim_drivers = [ShapDriver.model_validate(d) for d in sim_drivers_raw]

    sanitized_overrides = {
        k: (sanitize_text(v) if isinstance(v, str) else v) for k, v in overrides.items()
    }

    return SimulateResponse(
        deal_id=deal_id,
        base_probability=round(sim_pred.base_probability, 6),
        baseline_prob=round(baseline_pred.calibrated_prob, 6),
        simulated_prob=round(sim_pred.calibrated_prob, 6),
        delta_prob=round(delta_prob, 6),
        delta_prob_pct=round(delta_prob * 100.0, 2),
        baseline_risk_tier=baseline_pred.risk_tier,
        simulated_risk_tier=sim_pred.risk_tier,
        baseline_expected_revenue=round(baseline_expected_rev, 2),
        simulated_expected_revenue=round(simulated_expected_rev, 2),
        delta_expected_revenue=round(delta_expected_rev, 2),
        overrides_applied=sanitized_overrides,
        simulated_shap_drivers=sim_drivers,
    )


@router.post(
    "/deals/{deal_id}/rescue-plan",
    response_model=RescuePlanResponse,
    dependencies=[Depends(rate_limit_dependency("rescue_plan"))],
)
async def create_or_fetch_rescue_plan(
    deal_id: str,
    payload: RescuePlanRequest | None = Body(default=None),
    db: TursoClient = Depends(get_db),
) -> RescuePlanResponse:
    """Generate or fetch cached AI Rescue Playbook for a deal."""
    row = await db.fetch_one("SELECT * FROM deals WHERE deal_id = ?", [deal_id])
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Deal '{deal_id}' was not found.",
        )

    req = payload or RescuePlanRequest()
    return await generate_rescue_plan(
        db,
        row,
        force_regenerate=req.force_regenerate,
    )
