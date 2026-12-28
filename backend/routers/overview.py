"""Health check and Executive Overview endpoints."""

from __future__ import annotations

from functools import lru_cache
import json
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, Query

from backend.core.config import get_settings
from backend.db.turso_client import TursoClient, get_db
from backend.schemas.deals import HealthResponse, ModelBenchmark, OverviewResponse
from backend.services.overview_service import build_overview

router = APIRouter(prefix="/api", tags=["overview"])


@lru_cache(maxsize=2)
def _load_eval_metrics(metrics_path: str) -> dict[str, Any]:
    with Path(metrics_path).open("r", encoding="utf-8") as fh:
        return json.load(fh)


@router.get("/health", response_model=HealthResponse)
async def get_health() -> HealthResponse:
    """Return service status, integration mode, model version, and holdout metrics."""
    settings = get_settings()
    metrics = _load_eval_metrics(str(settings.eval_metrics_path))
    raw_benchmarks = metrics["holdout_benchmarks"]
    benchmarks = {
        name: ModelBenchmark.model_validate(payload)
        for name, payload in raw_benchmarks.items()
    }
    return HealthResponse(
        status="ok",
        integration_mode=settings.integration_mode,
        model_version=settings.model_version,
        selected_calibrator=str(metrics.get("selected_calibrator", "platt")),
        dataset=str(metrics.get("dataset", "IBM Watson Sales-Win-Loss")),
        total_cleaned_rows=int(metrics.get("total_cleaned_rows", 0)),
        holdout_metrics=benchmarks["production_selected"],
        holdout_benchmarks=benchmarks,
    )


@router.get("/overview", response_model=OverviewResponse)
async def get_overview(
    region: str | None = Query(default=None, description="Filter by sales region"),
    route_to_market: str | None = Query(default=None, description="Filter by channel"),
    risk_tier: str | None = Query(default=None, description="Filter by risk tier"),
    db: TursoClient = Depends(get_db),
) -> OverviewResponse:
    """Return Executive Overview KPIs, stage breakdown, risk distribution, and priority deals."""
    return await build_overview(
        db,
        region=region,
        route_to_market=route_to_market,
        risk_tier=risk_tier,
    )
