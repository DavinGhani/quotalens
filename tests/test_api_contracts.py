"""Contract tests for all Phase 2 FastAPI endpoints, SQLite fallback, and rate limiter."""

from __future__ import annotations

import asyncio
import csv
import io
from pathlib import Path

from fastapi.testclient import TestClient
import httpx
import pytest

from backend.core.rate_limit import SlidingWindowRateLimiter
from backend.core.sanitizer import contains_forbidden_dash
from backend.db.seed import seed_database
from backend.db.turso_client import TursoClient, get_db
from api.index import create_app


@pytest.fixture()
def test_db(tmp_path: Path) -> TursoClient:
    """Create a temporary SQLite database, run migrations, and seed 200 holdout deals."""
    db_file = tmp_path / "quotalens_test.db"
    client = TursoClient(database_url=f"sqlite:///{db_file.as_posix()}")
    seeded = asyncio.run(seed_database(db=client))
    assert seeded == 200
    yield client
    asyncio.run(client.close())


@pytest.fixture()
def client(test_db: TursoClient) -> TestClient:
    """FastAPI TestClient wired to the isolated temporary SQLite database."""
    app = create_app()
    app.dependency_overrides[get_db] = lambda: test_db
    with TestClient(app) as tc:
        yield tc
    app.dependency_overrides.clear()


def test_seed_is_idempotent(test_db: TursoClient) -> None:
    """Running seed_database multiple times keeps exactly 200 deals without duplicates."""
    second_count = asyncio.run(seed_database(db=test_db))
    assert second_count == 200
    row = asyncio.run(test_db.fetch_one("SELECT COUNT(*) AS cnt FROM deals"))
    assert row is not None
    assert row["cnt"] == 200


def test_health_endpoint(client: TestClient) -> None:
    resp = client.get("/api/health")
    assert resp.status_code == 200
    data = resp.json()

    assert data["status"] == "ok"
    assert data["integration_mode"] == "DRY_RUN"
    assert data["model_version"] == "quotalens-lgbm-v1"
    assert data["selected_calibrator"] == "platt"
    assert data["holdout_metrics"]["roc_auc"] == pytest.approx(0.93027, abs=1e-5)
    assert data["holdout_metrics"]["brier_score"] == pytest.approx(0.0846, abs=1e-5)
    assert data["holdout_metrics"]["ece"] == pytest.approx(0.01234, abs=1e-5)
    assert not contains_forbidden_dash(data)


def test_overview_unfiltered_and_filtered(client: TestClient) -> None:
    resp = client.get("/api/overview")
    assert resp.status_code == 200
    data = resp.json()
    kpis = data["kpis"]

    assert kpis["open_deal_count"] == 200
    assert kpis["total_open_pipeline_usd"] > 0
    assert kpis["crm_weighted_forecast_usd"] > 0
    assert kpis["ml_calibrated_forecast_usd"] > 0
    assert kpis["forecast_gap_usd"] == pytest.approx(
        kpis["ml_calibrated_forecast_usd"] - kpis["crm_weighted_forecast_usd"],
        abs=0.05,
    )
    assert kpis["revenue_at_risk_usd"] > 0
    assert kpis["high_risk_deal_count"] > 0
    assert kpis["sales_velocity_usd_per_day"] > 0

    assert len(data["stage_breakdown"]) == 3
    assert sum(item["deal_count"] for item in data["stage_breakdown"]) == 200
    assert len(data["risk_distribution"]) == 3
    assert sum(item["deal_count"] for item in data["risk_distribution"]) == 200
    assert len(data["priority_deals"]) == 10
    assert data["priority_deals"][0]["risk_tier"] == "High Risk"
    assert not contains_forbidden_dash(data)

    # Filtered overview
    resp_filtered = client.get(
        "/api/overview",
        params={"region": "Midwest", "risk_tier": "High Risk"},
    )
    assert resp_filtered.status_code == 200
    filtered = resp_filtered.json()
    assert 0 < filtered["kpis"]["open_deal_count"] < 200
    assert filtered["kpis"]["high_risk_deal_count"] == filtered["kpis"]["open_deal_count"]
    assert filtered["filters_applied"]["region"] == "Midwest"
    assert filtered["filters_applied"]["risk_tier"] == "High Risk"

    # Empty filter result handles zero deals gracefully
    resp_empty = client.get("/api/overview", params={"region": "NonExistentRegion"})
    assert resp_empty.status_code == 200
    empty = resp_empty.json()
    assert empty["kpis"]["open_deal_count"] == 0
    assert empty["kpis"]["sales_velocity_usd_per_day"] == 0.0


def test_list_deals_pagination_search_filter_sort(client: TestClient) -> None:
    resp_p1 = client.get("/api/deals", params={"page": 1, "limit": 10, "sort_by": "risk_desc"})
    assert resp_p1.status_code == 200
    p1 = resp_p1.json()
    assert p1["total"] == 200
    assert p1["total_pages"] == 20
    assert len(p1["items"]) == 10

    probs = [item["ml_win_probability"] for item in p1["items"]]
    assert probs == sorted(probs)

    resp_p2 = client.get("/api/deals", params={"page": 2, "limit": 10, "sort_by": "risk_desc"})
    assert resp_p2.status_code == 200
    p2 = resp_p2.json()
    ids_p1 = {item["deal_id"] for item in p1["items"]}
    ids_p2 = {item["deal_id"] for item in p2["items"]}
    assert ids_p1.isdisjoint(ids_p2)

    # Search by exact deal_id
    resp_search = client.get("/api/deals", params={"search": "RP-1001"})
    assert resp_search.status_code == 200
    searched = resp_search.json()
    assert searched["total"] == 1
    assert searched["items"][0]["deal_id"] == "RP-1001"

    # Sort by amount descending
    resp_amt = client.get("/api/deals", params={"sort_by": "amount_desc", "limit": 5})
    assert resp_amt.status_code == 200
    amounts = [item["amount_usd"] for item in resp_amt.json()["items"]]
    assert amounts == sorted(amounts, reverse=True)

    # Invalid sort_by returns 400
    resp_bad = client.get("/api/deals", params={"sort_by": "invalid_sort"})
    assert resp_bad.status_code == 400


def test_deal_detail_endpoint(client: TestClient) -> None:
    resp = client.get("/api/deals/RP-1001")
    assert resp.status_code == 200
    detail = resp.json()

    assert detail["deal_id"] == "RP-1001"
    assert 0.0 <= detail["base_probability"] <= 1.0
    assert 0.0 <= detail["calibrated_probability"] <= 1.0
    assert len(detail["top_shap_drivers"]) == 5
    assert len(detail["all_shap_drivers"]) == 21
    assert set(detail["slider_bounds"].keys()) == {
        "elapsed_days_in_sales_stage",
        "sales_stage_change_count",
        "amount_usd",
    }
    assert "route_to_market" in detail["categorical_options"]
    assert "competitor_type" in detail["categorical_options"]
    assert not contains_forbidden_dash(detail)

    resp_404 = client.get("/api/deals/RP-9999")
    assert resp_404.status_code == 404


def test_simulate_endpoint_does_not_mutate_database(
    client: TestClient,
    test_db: TursoClient,
) -> None:
    before = asyncio.run(test_db.fetch_one("SELECT * FROM deals WHERE deal_id = ?", ["RP-1001"]))
    assert before is not None

    sim_payload = {
        "elapsed_days_in_sales_stage": 10,
        "sales_stage_change_count": 1,
        "amount_usd": 120000.0,
        "route_to_market": "Fields Sales",
        "competitor_type": "None",
    }
    resp = client.post("/api/deals/RP-1001/simulate", json=sim_payload)
    assert resp.status_code == 200
    sim = resp.json()

    assert sim["deal_id"] == "RP-1001"
    assert sim["delta_prob"] == pytest.approx(sim["simulated_prob"] - sim["baseline_prob"], abs=1e-5)
    assert sim["delta_expected_revenue"] == pytest.approx(
        sim["simulated_expected_revenue"] - sim["baseline_expected_revenue"],
        abs=0.05,
    )
    assert len(sim["simulated_shap_drivers"]) == 5
    assert sim["overrides_applied"]["competitor_type"] == "None"
    assert not contains_forbidden_dash(sim)

    # Confirm database row is completely untouched
    after = asyncio.run(test_db.fetch_one("SELECT * FROM deals WHERE deal_id = ?", ["RP-1001"]))
    assert after == before

    # Invalid category returns 422
    resp_invalid_cat = client.post(
        "/api/deals/RP-1001/simulate",
        json={"competitor_type": "MartianCompetitor"},
    )
    assert resp_invalid_cat.status_code == 422

    # Missing deal returns 404
    resp_missing = client.post("/api/deals/RP-9999/simulate", json={"amount_usd": 25000})
    assert resp_missing.status_code == 404


def test_batch_score_sample_and_csv_upload(client: TestClient, test_db: TursoClient) -> None:
    # 1. Sample 50-deal holdout batch
    resp_sample = client.post("/api/batch/score", params={"use_sample": "true"})
    assert resp_sample.status_code == 200
    body = resp_sample.json()

    assert body["source"] == "sample_holdout"
    assert body["filename"] == "sample_batch_upload.csv"
    assert body["summary"]["row_count"] == 50
    assert len(body["rows"]) == 50
    assert (
        body["summary"]["high_risk_count"]
        + body["summary"]["watchlist_count"]
        + body["summary"]["healthy_count"]
        == 50
    )
    assert not contains_forbidden_dash(body)

    # Verify exportable CSV parses cleanly back into 50 rows
    exported_rows = list(csv.DictReader(io.StringIO(body["csv_export"])))
    assert len(exported_rows) == 50
    assert "ml_win_probability" in exported_rows[0]
    assert "top_risk_driver" in exported_rows[0]

    # Verify batch job persisted in batch_jobs table
    job = asyncio.run(
        test_db.fetch_one("SELECT * FROM batch_jobs WHERE batch_id = ?", [body["batch_id"]])
    )
    assert job is not None
    assert job["row_count"] == 50

    # 2. Custom multipart CSV upload preserving Competitor Type = "None"
    custom_csv = "\n".join(
        [
            "Opportunity Number,Region,Route To Market,Competitor Type,Supplies Group,Supplies Subgroup,Opportunity Amount USD,Elapsed Days In Sales Stage,Sales Stage Change Count,Total Days Identified Through Closing,Ratio Days Identified To Total Days,Ratio Days Validated To Total Days,Ratio Days Qualified To Total Days,Client Size By Revenue,Client Size By Employee Count,Revenue From Client Past Two Years",
            "900001,Midwest,Reseller,None,Car Accessories,Exterior Accessories,45000,14,2,10,0.0,0.2,0.8,3,3,2",
            "900002,Pacific,Fields Sales,Known,Performance & Non-auto,Shelters & RV,150000,72,5,45,0.6,0.4,0.0,1,1,0",
        ]
    )
    resp_upload = client.post(
        "/api/batch/score",
        files={"file": ("custom_deals.csv", custom_csv.encode("utf-8"), "text/csv")},
    )
    assert resp_upload.status_code == 200
    uploaded = resp_upload.json()
    assert uploaded["source"] == "uploaded_csv"
    assert uploaded["summary"]["row_count"] == 2
    assert uploaded["rows"][0]["competitor_type"] == "None"
    assert uploaded["rows"][1]["competitor_type"] == "Known"

    # 3. Missing required columns returns 400
    bad_csv = "Opportunity Number,Region\n1,Midwest\n"
    resp_bad_cols = client.post(
        "/api/batch/score",
        files={"file": ("bad.csv", bad_csv.encode("utf-8"), "text/csv")},
    )
    assert resp_bad_cols.status_code == 400

    # 4. More than 500 rows returns 400
    header = custom_csv.splitlines()[0]
    sample_row = custom_csv.splitlines()[1]
    too_large_csv = "\n".join([header] + [sample_row] * 501)
    resp_too_large = client.post(
        "/api/batch/score",
        files={"file": ("huge.csv", too_large_csv.encode("utf-8"), "text/csv")},
    )
    assert resp_too_large.status_code == 400

    # 5. Neither file nor use_sample returns 400
    resp_missing = client.post("/api/batch/score")
    assert resp_missing.status_code == 400


def test_sliding_window_rate_limiter() -> None:
    now = [100.0]
    limiter = SlidingWindowRateLimiter(max_requests=2, window_seconds=10, time_fn=lambda: now[0])

    r1 = limiter.check("test:127.0.0.1")
    r2 = limiter.check("test:127.0.0.1")
    r3 = limiter.check("test:127.0.0.1")

    assert r1.allowed and r1.remaining == 1
    assert r2.allowed and r2.remaining == 0
    assert not r3.allowed and r3.retry_after_seconds >= 1

    # Advance clock past the 10-second sliding window
    now[0] += 10.5
    r4 = limiter.check("test:127.0.0.1")
    assert r4.allowed and r4.remaining == 1


def test_turso_http_pipeline_serialization() -> None:
    """Verify TursoClient sends valid Hrana v2 /v2/pipeline requests and decodes rows."""
    captured: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["url"] = str(request.url)
        captured["auth"] = request.headers.get("authorization")
        captured["json"] = request.read().decode("utf-8")
        return httpx.Response(
            200,
            json={
                "results": [
                    {
                        "type": "ok",
                        "response": {
                            "type": "execute",
                            "result": {
                                "cols": [
                                    {"name": "deal_id"},
                                    {"name": "amount_usd"},
                                    {"name": "sales_stage_change_count"},
                                ],
                                "rows": [
                                    [
                                        {"type": "text", "value": "RP-1001"},
                                        {"type": "float", "value": 55214.0},
                                        {"type": "integer", "value": "4"},
                                    ]
                                ],
                                "affected_row_count": 0,
                                "last_insert_rowid": None,
                            },
                        },
                    },
                    {"type": "ok", "response": {"type": "close"}},
                ]
            },
        )

    async def _run() -> list[dict]:
        transport = httpx.MockTransport(handler)
        async with httpx.AsyncClient(transport=transport) as mock_http:
            remote_db = TursoClient(
                database_url="libsql://quotalens-demo.turso.io",
                auth_token="secret-token",
                http_client=mock_http,
            )
            assert not remote_db.is_local
            return await remote_db.fetch_all(
                "SELECT deal_id, amount_usd, sales_stage_change_count FROM deals WHERE deal_id = ?",
                ["RP-1001"],
            )

    rows = asyncio.run(_run())
    assert captured["url"] == "https://quotalens-demo.turso.io/v2/pipeline"
    assert captured["auth"] == "Bearer secret-token"
    assert rows == [
        {"deal_id": "RP-1001", "amount_usd": 55214.0, "sales_stage_change_count": 4}
    ]
