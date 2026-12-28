"""Idempotent CLI migration and seed script for Turso / local SQLite.

Runs api/db/migrations.sql and imports 200 holdout active pipeline deals from
artifacts/active_pipeline_seed.json using INSERT OR REPLACE.
"""

from __future__ import annotations

import argparse
import asyncio
from datetime import datetime, timezone
import json
from pathlib import Path
import sys
from typing import Any

# Ensure repo root is importable when invoked directly as `python api/db/seed.py`
_REPO_ROOT = Path(__file__).resolve().parents[2]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from backend.core.config import get_settings
from backend.core.sanitizer import sanitize_text
from backend.db.turso_client import TursoClient, create_db_client
from backend.ml_runtime.business_mapper import translate_driver_summary

DEFAULT_MIGRATIONS_PATH = Path(__file__).resolve().parent / "migrations.sql"

UPSERT_DEAL_SQL = """
INSERT INTO deals (
    deal_id,
    hubspot_deal_id,
    company_name,
    deal_name,
    owner_name,
    region,
    route_to_market,
    competitor_type,
    supplies_group,
    supplies_subgroup,
    crm_stage,
    crm_stage_weight,
    amount_usd,
    elapsed_days_in_sales_stage,
    sales_stage_change_count,
    total_days_identified,
    ratio_days_identified,
    ratio_days_validated,
    ratio_days_qualified,
    client_size_by_revenue,
    client_size_by_employee_count,
    revenue_past_two_years,
    ml_win_probability,
    risk_tier,
    top_risk_driver,
    expected_close_date,
    updated_at
) VALUES (
    ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?
)
ON CONFLICT(deal_id) DO UPDATE SET
    hubspot_deal_id = COALESCE(deals.hubspot_deal_id, excluded.hubspot_deal_id),
    company_name = excluded.company_name,
    deal_name = excluded.deal_name,
    owner_name = excluded.owner_name,
    region = excluded.region,
    route_to_market = excluded.route_to_market,
    competitor_type = excluded.competitor_type,
    supplies_group = excluded.supplies_group,
    supplies_subgroup = excluded.supplies_subgroup,
    crm_stage = excluded.crm_stage,
    crm_stage_weight = excluded.crm_stage_weight,
    amount_usd = excluded.amount_usd,
    elapsed_days_in_sales_stage = excluded.elapsed_days_in_sales_stage,
    sales_stage_change_count = excluded.sales_stage_change_count,
    total_days_identified = excluded.total_days_identified,
    ratio_days_identified = excluded.ratio_days_identified,
    ratio_days_validated = excluded.ratio_days_validated,
    ratio_days_qualified = excluded.ratio_days_qualified,
    client_size_by_revenue = excluded.client_size_by_revenue,
    client_size_by_employee_count = excluded.client_size_by_employee_count,
    revenue_past_two_years = excluded.revenue_past_two_years,
    ml_win_probability = excluded.ml_win_probability,
    risk_tier = excluded.risk_tier,
    top_risk_driver = excluded.top_risk_driver,
    expected_close_date = excluded.expected_close_date,
    updated_at = excluded.updated_at
""".strip()


async def apply_migrations(
    db: TursoClient,
    migrations_path: Path | None = None,
) -> None:
    """Execute DDL migrations from api/db/migrations.sql."""
    sql_path = migrations_path or DEFAULT_MIGRATIONS_PATH
    sql_script = sql_path.read_text(encoding="utf-8")
    await db.execute_script(sql_script)


def _deal_to_params(deal: dict[str, Any], updated_at: str) -> tuple[Any, ...]:
    return (
        str(deal["deal_id"]),
        deal.get("hubspot_deal_id"),
        sanitize_text(str(deal["company_name"])),
        sanitize_text(str(deal["deal_name"])),
        sanitize_text(str(deal["owner_name"])),
        sanitize_text(str(deal["region"])),
        sanitize_text(str(deal["route_to_market"])),
        sanitize_text(str(deal["competitor_type"])),
        sanitize_text(str(deal["supplies_group"])),
        sanitize_text(str(deal["supplies_subgroup"])),
        sanitize_text(str(deal["crm_stage"])),
        float(deal["crm_stage_weight"]),
        float(deal["amount_usd"]),
        int(deal["elapsed_days_in_sales_stage"]),
        int(deal["sales_stage_change_count"]),
        int(deal["total_days_identified"]),
        float(deal["ratio_days_identified"]),
        float(deal["ratio_days_validated"]),
        float(deal["ratio_days_qualified"]),
        int(deal["client_size_by_revenue"]),
        int(deal["client_size_by_employee_count"]),
        int(deal["revenue_past_two_years"]),
        float(deal["ml_win_probability"]),
        sanitize_text(str(deal["risk_tier"])),
        translate_driver_summary(str(deal["top_risk_driver"])),
        str(deal["expected_close_date"]),
        updated_at,
    )


async def seed_deals(
    db: TursoClient,
    seed_path: Path | None = None,
    batch_size: int = 50,
) -> int:
    """Idempotently load deals from artifacts/active_pipeline_seed.json into DB."""
    settings = get_settings()
    resolved_seed = seed_path or settings.active_pipeline_seed_path
    with resolved_seed.open("r", encoding="utf-8") as fh:
        deals: list[dict[str, Any]] = json.load(fh)

    now_iso = datetime.now(timezone.utc).isoformat()
    statements = [(UPSERT_DEAL_SQL, _deal_to_params(deal, now_iso)) for deal in deals]

    for start in range(0, len(statements), batch_size):
        chunk = statements[start : start + batch_size]
        await db.execute_batch(chunk)

    return len(deals)


async def seed_database(
    db: TursoClient | None = None,
    seed_path: Path | None = None,
    migrations_path: Path | None = None,
) -> int:
    """Run migrations and seed active pipeline deals in one idempotent operation."""
    owns_client = db is None
    client = db or create_db_client()
    try:
        await apply_migrations(client, migrations_path=migrations_path)
        count = await seed_deals(client, seed_path=seed_path)
        return count
    finally:
        if owns_client:
            await client.close()


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Run QuotaLens SQLite/Turso migrations and seed 200 active deals."
    )
    parser.add_argument(
        "--db-url",
        default="",
        help="Optional Turso or sqlite:// database URL override.",
    )
    parser.add_argument(
        "--auth-token",
        default="",
        help="Optional Turso auth token override.",
    )
    parser.add_argument(
        "--seed-file",
        default="",
        help="Optional path to active_pipeline_seed.json.",
    )
    return parser.parse_args()


def main() -> None:
    args = _parse_args()
    settings = get_settings()
    db_url = args.db_url or settings.turso_database_url
    auth_token = args.auth_token or settings.turso_auth_token
    seed_path = Path(args.seed_file) if args.seed_file else settings.active_pipeline_seed_path

    client = TursoClient(
        database_url=db_url,
        auth_token=auth_token,
        local_sqlite_path=settings.local_sqlite_path,
    )
    target_desc = client.sqlite_path if client.is_local else client.pipeline_url
    count = asyncio.run(seed_database(db=client, seed_path=seed_path))
    asyncio.run(client.close())
    print(f"Migrations applied and {count} deals seeded idempotently into {target_desc}.")


if __name__ == "__main__":
    main()
