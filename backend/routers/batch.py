"""Batch CSV scoring and forecast export endpoint."""

from __future__ import annotations

import csv
from datetime import datetime, timezone
import io
from typing import Any
from uuid import uuid4

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile, status

from backend.core.config import get_settings
from backend.core.sanitizer import sanitize_text
from backend.db.turso_client import TursoClient, get_db
from backend.ml_runtime.business_mapper import (
    get_english_label,
    summarize_top_risk_driver,
)
from backend.ml_runtime.feature_builder import (
    REQUIRED_CSV_COLUMNS,
    build_feature_map,
    get_feature_schema,
    map_crm_stage,
)
from backend.ml_runtime.tree_engine import get_tree_engine
from backend.schemas.batch import BatchScoreResponse, BatchScoredRow, BatchSummary

router = APIRouter(prefix="/api", tags=["batch"])

# Exact TreeSHAP runs on batches up to this size to keep serverless latency well
# below Vercel Hobby's 10-second execution limit; larger uploads still score
# 100% accurately via the tree ensemble and derive fast heuristic risk drivers.
EXACT_SHAP_BATCH_LIMIT = 100

EXPORT_FIELDNAMES: tuple[str, ...] = (
    "row_index",
    "opportunity_number",
    "region",
    "route_to_market",
    "competitor_type",
    "supplies_group",
    "supplies_subgroup",
    "crm_stage",
    "crm_stage_weight",
    "amount_usd",
    "elapsed_days_in_sales_stage",
    "sales_stage_change_count",
    "total_days_identified",
    "ml_win_probability",
    "risk_tier",
    "crm_expected_revenue_usd",
    "ml_expected_revenue_usd",
    "forecast_gap_usd",
    "top_risk_driver",
)


def _fast_risk_driver_summary(feature_map: dict[str, float], schema: dict[str, Any]) -> str:
    """Fast RevOps risk heuristic used for very large (>100 rows) CSV batches."""
    if feature_map["days_per_stage_change"] > 4.5:
        return sanitize_text(
            f"{get_english_label('days_per_stage_change', schema)}: reduces win prob"
        )
    if feature_map["high_stage_churn_flag"] >= 0.5:
        return sanitize_text(
            f"{get_english_label('high_stage_churn_flag', schema)}: reduces win prob"
        )
    if feature_map["elapsed_days_in_sales_stage"] >= 50.0:
        return sanitize_text(
            f"{get_english_label('elapsed_days_in_sales_stage', schema)}: reduces win prob"
        )
    if feature_map["is_existing_client"] < 0.5:
        return sanitize_text(
            f"{get_english_label('revenue_from_client_past_two_years', schema)}: reduces win prob"
        )
    if feature_map["ratio_days_qualified"] > 0.5:
        return sanitize_text(
            f"{get_english_label('ratio_days_qualified', schema)}: lifts win prob"
        )
    return sanitize_text(
        f"{get_english_label('stage_stagnation_ratio', schema)}: reduces win prob"
    )


def _parse_csv_text(raw_text: str, max_rows: int) -> list[dict[str, str]]:
    """Parse CSV text preserving literal strings such as 'None' and validating schema."""
    if not raw_text or not raw_text.strip():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="CSV file is empty.",
        )

    reader = csv.DictReader(io.StringIO(raw_text))
    if not reader.fieldnames:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="CSV header row is missing.",
        )

    cleaned_headers = [h.strip() for h in reader.fieldnames if h is not None]
    missing_cols = [col for col in REQUIRED_CSV_COLUMNS if col not in cleaned_headers]
    if missing_cols:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"CSV is missing required columns: {', '.join(missing_cols)}.",
        )

    parsed_rows: list[dict[str, str]] = []
    for raw_row in reader:
        normalized = {
            (k.strip() if k is not None else ""): (v.strip() if v is not None else "")
            for k, v in raw_row.items()
        }
        if not any(normalized.values()):
            continue
        parsed_rows.append(normalized)
        if len(parsed_rows) > max_rows:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"CSV exceeds maximum allowed limit of {max_rows} rows per request.",
            )

    if not parsed_rows:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="CSV contains no data rows to score.",
        )
    return parsed_rows


def _build_export_csv(scored_rows: list[BatchScoredRow]) -> str:
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=list(EXPORT_FIELDNAMES), lineterminator="\n")
    writer.writeheader()
    for row in scored_rows:
        writer.writerow(row.model_dump())
    return buffer.getvalue()


@router.post("/batch/score", response_model=BatchScoreResponse)
async def score_batch_csv(
    use_sample: bool = Query(
        default=False,
        description="Load the bundled 50-deal holdout sample CSV instead of uploading a file",
    ),
    file: UploadFile | None = File(default=None),
    db: TursoClient = Depends(get_db),
) -> BatchScoreResponse:
    """Score up to 500 deals from an uploaded CSV or the bundled 50-deal holdout sample."""
    settings = get_settings()

    if use_sample:
        sample_path = settings.sample_batch_csv_path
        if not sample_path.exists():
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Bundled sample_batch_upload.csv artifact is missing.",
            )
        raw_text = sample_path.read_text(encoding="utf-8-sig")
        filename = sample_path.name
        source = "sample_holdout"
    elif file is not None:
        raw_bytes = await file.read()
        try:
            raw_text = raw_bytes.decode("utf-8-sig")
        except UnicodeDecodeError as exc:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Uploaded file must be UTF-8 encoded CSV text.",
            ) from exc
        filename = sanitize_text(file.filename or "uploaded_batch.csv")
        source = "uploaded_csv"
    else:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Provide a multipart CSV file or pass ?use_sample=true.",
        )

    parsed_rows = _parse_csv_text(raw_text, max_rows=settings.max_batch_rows)
    engine = get_tree_engine()
    schema = get_feature_schema()
    compute_exact_shap = len(parsed_rows) <= EXACT_SHAP_BATCH_LIMIT

    scored_rows: list[BatchScoredRow] = []
    total_pipeline = 0.0
    crm_weighted_total = 0.0
    ml_calibrated_total = 0.0
    high_risk_count = 0
    watchlist_count = 0
    healthy_count = 0
    revenue_at_risk = 0.0

    for idx, row in enumerate(parsed_rows, start=1):
        try:
            amount_usd = float(row["Opportunity Amount USD"])
            if amount_usd <= 0:
                raise ValueError("Opportunity Amount USD must be greater than 0")
            elapsed_days = int(round(float(row["Elapsed Days In Sales Stage"])))
            stage_changes = int(round(float(row["Sales Stage Change Count"])))
            total_days = int(round(float(row["Total Days Identified Through Closing"])))
            r_id = float(row["Ratio Days Identified To Total Days"])
            r_val = float(row["Ratio Days Validated To Total Days"])
            r_qual = float(row["Ratio Days Qualified To Total Days"])

            feature_map = build_feature_map(row, schema=schema)
            feature_vec = [float(feature_map[name]) for name in schema["feature_names"]]
        except ValueError as exc:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Row {idx} validation error: {exc}.",
            ) from exc

        prediction = engine.score_vector(feature_vec, compute_shap=compute_exact_shap)
        crm_stage, crm_weight = map_crm_stage(r_id, r_val, r_qual)

        if compute_exact_shap and prediction.shap_values is not None:
            top_driver = summarize_top_risk_driver(prediction.shap_values, schema=schema)
        else:
            top_driver = _fast_risk_driver_summary(feature_map, schema=schema)

        crm_expected = amount_usd * crm_weight
        ml_expected = amount_usd * prediction.calibrated_prob
        gap = ml_expected - crm_expected

        total_pipeline += amount_usd
        crm_weighted_total += crm_expected
        ml_calibrated_total += ml_expected

        if prediction.risk_tier == "High Risk":
            high_risk_count += 1
            revenue_at_risk += amount_usd
        elif prediction.risk_tier == "Watchlist":
            watchlist_count += 1
        else:
            healthy_count += 1

        opp_num = row.get("Opportunity Number") or f"ROW-{idx:04d}"
        scored_rows.append(
            BatchScoredRow(
                row_index=idx,
                opportunity_number=sanitize_text(str(opp_num)),
                region=sanitize_text(row["Region"] or "Unknown"),
                route_to_market=sanitize_text(row["Route To Market"] or "Unknown"),
                competitor_type=sanitize_text(row["Competitor Type"] or "Unknown"),
                supplies_group=sanitize_text(row["Supplies Group"] or "Unknown"),
                supplies_subgroup=sanitize_text(row["Supplies Subgroup"] or "Unknown"),
                crm_stage=crm_stage,
                crm_stage_weight=round(crm_weight, 4),
                amount_usd=round(amount_usd, 2),
                elapsed_days_in_sales_stage=elapsed_days,
                sales_stage_change_count=stage_changes,
                total_days_identified=total_days,
                ml_win_probability=round(prediction.calibrated_prob, 4),
                risk_tier=prediction.risk_tier,
                crm_expected_revenue_usd=round(crm_expected, 2),
                ml_expected_revenue_usd=round(ml_expected, 2),
                forecast_gap_usd=round(gap, 2),
                top_risk_driver=top_driver,
            )
        )

    forecast_gap_total = ml_calibrated_total - crm_weighted_total
    forecast_gap_pct = (
        (forecast_gap_total / crm_weighted_total) * 100.0 if crm_weighted_total > 0.0 else 0.0
    )

    batch_id = f"batch-{uuid4().hex[:12]}"
    created_at = datetime.now(timezone.utc).isoformat()

    await db.execute(
        """
        INSERT INTO batch_jobs (
            batch_id,
            filename,
            row_count,
            crm_weighted_total,
            ml_calibrated_total,
            high_risk_count,
            created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?)
        """.strip(),
        [
            batch_id,
            filename,
            len(scored_rows),
            round(crm_weighted_total, 2),
            round(ml_calibrated_total, 2),
            high_risk_count,
            created_at,
        ],
    )

    summary = BatchSummary(
        row_count=len(scored_rows),
        total_pipeline_usd=round(total_pipeline, 2),
        crm_weighted_total=round(crm_weighted_total, 2),
        ml_calibrated_total=round(ml_calibrated_total, 2),
        forecast_gap_usd=round(forecast_gap_total, 2),
        forecast_gap_pct=round(forecast_gap_pct, 2),
        high_risk_count=high_risk_count,
        watchlist_count=watchlist_count,
        healthy_count=healthy_count,
        revenue_at_risk_usd=round(revenue_at_risk, 2),
    )

    return BatchScoreResponse(
        batch_id=batch_id,
        filename=filename,
        source=source,
        summary=summary,
        rows=scored_rows,
        csv_export=_build_export_csv(scored_rows),
        created_at=created_at,
    )
