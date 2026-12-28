"""Phase 3 tests: idempotency, Gemini Rescue Playbook, HubSpot, Discord, audit logs, and rate limit."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

from fastapi.testclient import TestClient
import httpx
import pytest

from backend.core.config import Settings
from backend.core.rate_limit import default_rate_limiter
from backend.core.sanitizer import EM_DASH, EN_DASH, contains_forbidden_dash
from backend.db.seed import seed_database
from backend.db.turso_client import TursoClient, get_db
from api.index import create_app
from backend.services.discord_service import (
    compute_discord_idempotency_key,
    escalate_deal_to_discord,
)
from backend.services.gemini_service import generate_rescue_plan
from backend.services.hubspot_service import (
    compute_hubspot_idempotency_key,
    sync_deal_to_hubspot,
)


@pytest.fixture()
def phase3_db(tmp_path: Path) -> TursoClient:
    """Create isolated temporary SQLite database seeded with 200 active holdout deals."""
    default_rate_limiter.reset()
    db_file = tmp_path / "quotalens_phase3_test.db"
    client = TursoClient(database_url=f"sqlite:///{db_file.as_posix()}")
    seeded = asyncio.run(seed_database(db=client))
    assert seeded == 200
    yield client
    asyncio.run(client.close())
    default_rate_limiter.reset()


@pytest.fixture()
def client(phase3_db: TursoClient) -> TestClient:
    """FastAPI TestClient wired to the isolated temporary SQLite database."""
    app = create_app()
    app.dependency_overrides[get_db] = lambda: phase3_db
    with TestClient(app) as tc:
        yield tc
    app.dependency_overrides.clear()


def _fetch_deal(db: TursoClient, deal_id: str = "RP-1001") -> dict:
    row = asyncio.run(db.fetch_one("SELECT * FROM deals WHERE deal_id = ?", [deal_id]))
    assert row is not None
    return row


def test_hubspot_double_click_idempotency_dry_run(
    client: TestClient,
    phase3_db: TursoClient,
) -> None:
    """Double-clicking HubSpot sync returns DRY_RUN_LOGGED then DUPLICATE_SKIPPED with 1 DB row."""
    deal = _fetch_deal(phase3_db, "RP-1001")
    expected_key = compute_hubspot_idempotency_key(
        deal_id="RP-1001",
        ml_win_probability=deal["ml_win_probability"],
        risk_tier=deal["risk_tier"],
        include_rescue_task=True,
    )

    resp1 = client.post(
        "/api/integrations/hubspot/sync",
        json={"deal_id": "RP-1001", "include_rescue_task": True},
    )
    assert resp1.status_code == 200
    body1 = resp1.json()
    assert body1["status"] == "DRY_RUN_LOGGED"
    assert body1["execution_mode"] == "DRY_RUN"
    assert body1["http_status"] == 200
    assert body1["idempotency_key"] == expected_key
    assert body1["payload"]["deal_update"]["properties"]["risk_tier"] == deal["risk_tier"]
    assert "task_object" in body1["payload"]
    assert not contains_forbidden_dash(body1)

    # Second identical click must skip without inserting duplicate audit row
    resp2 = client.post(
        "/api/integrations/hubspot/sync",
        json={"deal_id": "RP-1001", "include_rescue_task": True},
    )
    assert resp2.status_code == 200
    body2 = resp2.json()
    assert body2["status"] == "DUPLICATE_SKIPPED"
    assert body2["idempotency_key"] == expected_key
    assert body2["payload"] == body1["payload"]

    count_row = asyncio.run(
        phase3_db.fetch_one(
            "SELECT COUNT(*) AS cnt FROM sync_audit_logs WHERE idempotency_key = ?",
            [expected_key],
        )
    )
    assert count_row is not None
    assert count_row["cnt"] == 1

    # Different include_rescue_task produces a different key and distinct audit entry
    resp3 = client.post(
        "/api/integrations/hubspot/sync",
        json={"deal_id": "RP-1001", "include_rescue_task": False},
    )
    assert resp3.status_code == 200
    body3 = resp3.json()
    assert body3["status"] == "DRY_RUN_LOGGED"
    assert body3["idempotency_key"] != expected_key
    assert "task_object" not in body3["payload"]


def test_hubspot_live_mode_success_idempotency_and_retry_after_failure(
    phase3_db: TursoClient,
) -> None:
    """Verify HubSpot LIVE PATCH+POST calls, duplicate prevention, and failure recovery."""
    deal = _fetch_deal(phase3_db, "RP-1002")
    calls: list[tuple[str, str]] = []
    should_fail = [False]

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append((request.method, str(request.url)))
        assert request.headers.get("authorization") == "Bearer test-hs-token"
        if should_fail[0]:
            return httpx.Response(503, text="Service temporarily unavailable")
        if request.method == "PATCH":
            return httpx.Response(200, json={"id": "RP-1002"})
        return httpx.Response(201, json={"id": "task-9001"})

    live_settings = Settings(
        integration_mode="LIVE",
        hubspot_access_token="test-hs-token",
    )

    async def _run_success_and_duplicate() -> tuple:
        transport = httpx.MockTransport(handler)
        async with httpx.AsyncClient(transport=transport) as mock_http:
            first = await sync_deal_to_hubspot(
                phase3_db,
                deal,
                include_rescue_task=True,
                settings=live_settings,
                http_client=mock_http,
            )
            second = await sync_deal_to_hubspot(
                phase3_db,
                deal,
                include_rescue_task=True,
                settings=live_settings,
                http_client=mock_http,
            )
            return first, second

    first, second = asyncio.run(_run_success_and_duplicate())
    assert first.status == "SYNCED"
    assert first.execution_mode == "LIVE"
    assert first.http_status == 201
    assert len(calls) == 2
    assert calls[0] == ("PATCH", "https://api.hubapi.com/crm/v3/objects/deals/RP-1002")
    assert calls[1] == ("POST", "https://api.hubapi.com/crm/v3/objects/tasks")

    # Duplicate call does not invoke HubSpot API again
    assert second.status == "DUPLICATE_SKIPPED"
    assert len(calls) == 2

    # Verify failed LIVE attempt can be cleanly retried on the same idempotency key
    deal3 = _fetch_deal(phase3_db, "RP-1003")
    should_fail[0] = True

    async def _run_fail_then_recover() -> tuple:
        transport = httpx.MockTransport(handler)
        async with httpx.AsyncClient(transport=transport) as mock_http:
            failed = await sync_deal_to_hubspot(
                phase3_db,
                deal3,
                include_rescue_task=False,
                settings=live_settings,
                http_client=mock_http,
            )
            should_fail[0] = False
            recovered = await sync_deal_to_hubspot(
                phase3_db,
                deal3,
                include_rescue_task=False,
                settings=live_settings,
                http_client=mock_http,
            )
            return failed, recovered

    failed, recovered = asyncio.run(_run_fail_then_recover())
    assert failed.status == "FAILED"
    assert failed.http_status == 503
    assert recovered.status == "SYNCED"
    assert recovered.http_status == 200
    assert recovered.idempotency_key == failed.idempotency_key


def test_hubspot_live_auto_creates_unlinked_deal_and_associates_task(
    phase3_db: TursoClient,
) -> None:
    """When PATCH returns 404 for an unlinked deal, auto-create in HubSpot and link task (type 216)."""
    deal = _fetch_deal(phase3_db, "RP-1007")
    assert deal["hubspot_deal_id"] is None
    recorded: list[tuple[str, str, dict]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.read().decode("utf-8")) if request.content else {}
        recorded.append((request.method, str(request.url), body))
        if request.method == "PATCH":
            return httpx.Response(404, json={"message": "Deal not found"})
        if request.method == "POST" and str(request.url).endswith("/crm/v3/objects/deals"):
            return httpx.Response(201, json={"id": "987654321"})
        if request.method == "POST" and str(request.url).endswith("/crm/v3/objects/tasks"):
            return httpx.Response(201, json={"id": "555001"})
        return httpx.Response(400, text="Unexpected call")

    live_settings = Settings(
        integration_mode="LIVE",
        hubspot_access_token="test-hs-token",
    )

    async def _run():
        transport = httpx.MockTransport(handler)
        async with httpx.AsyncClient(transport=transport) as mock_http:
            return await sync_deal_to_hubspot(
                phase3_db,
                deal,
                include_rescue_task=True,
                settings=live_settings,
                http_client=mock_http,
            )

    res = asyncio.run(_run())
    assert res.status == "SYNCED"
    assert res.http_status == 201
    assert res.payload["hubspot_deal_id"] == "987654321"
    assert len(recorded) == 3
    assert recorded[0][0] == "PATCH"
    assert recorded[1][0] == "POST" and recorded[1][1].endswith("/crm/v3/objects/deals")
    assert recorded[2][0] == "POST" and recorded[2][1].endswith("/crm/v3/objects/tasks")

    task_associations = recorded[2][2].get("associations", [])
    assert len(task_associations) == 1
    assert task_associations[0]["to"]["id"] == "987654321"
    assert task_associations[0]["types"][0]["associationTypeId"] == 216

    updated_row = _fetch_deal(phase3_db, "RP-1007")
    assert updated_row["hubspot_deal_id"] == "987654321"


def test_gemini_service_success_model_and_caching(phase3_db: TursoClient) -> None:
    """Verify Gemini REST call targets gemini-3.5-flash-lite, caches result, and supports regeneration."""
    deal = _fetch_deal(phase3_db, "RP-1001")
    captured_requests: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured_requests.append(
            {
                "url": str(request.url),
                "api_key": request.headers.get("x-goog-api-key"),
                "body": json.loads(request.read().decode("utf-8")),
            }
        )
        structured = {
            "diagnosis": "Deal tertahan 62 hari di tahap Validation dengan tekanan kecepatan progres.",
            "ae_action_steps": [
                "Hubungi champion klien untuk menyepakati mutual action plan 7 hari.",
                "Tinjau ulang struktur harga dan opsi pengiriman bertahap.",
                "Libatkan Sales Manager untuk executive alignment minggu ini.",
            ],
            "reengagement_subject": "Penyelarasan langkah berikutnya untuk Shelters & RV",
            "reengagement_body": (
                "Halo Tim Rodriguez, Figueroa and Sanchez, mari jadwalkan sesi 15 menit "
                "minggu ini untuk menyelaraskan kebutuhan utama dan jadwal implementasi."
            ),
        }
        return httpx.Response(
            200,
            json={
                "candidates": [
                    {"content": {"parts": [{"text": json.dumps(structured)}]}}
                ]
            },
        )

    cfg = Settings(gemini_api_key="fake-gemini-key", gemini_model="gemini-3.5-flash-lite")

    async def _run() -> tuple:
        transport = httpx.MockTransport(handler)
        async with httpx.AsyncClient(transport=transport) as mock_http:
            first = await generate_rescue_plan(
                phase3_db, deal, force_regenerate=False, settings=cfg, http_client=mock_http
            )
            cached = await generate_rescue_plan(
                phase3_db, deal, force_regenerate=False, settings=cfg, http_client=mock_http
            )
            regen = await generate_rescue_plan(
                phase3_db, deal, force_regenerate=True, settings=cfg, http_client=mock_http
            )
            return first, cached, regen

    first, cached, regen = asyncio.run(_run())

    assert len(captured_requests) == 2
    assert captured_requests[0]["url"].endswith("/models/gemini-3.5-flash-lite:generateContent")
    assert captured_requests[0]["api_key"] == "fake-gemini-key"
    sys_text = captured_requests[0]["body"]["systemInstruction"]["parts"][0]["text"]
    assert "U+2014" in sys_text and "U+2013" in sys_text

    assert first.provider == "gemini-3.5-flash-lite"
    assert first.cached is False
    assert len(first.ae_action_steps) == 3
    assert cached.cached is True
    assert cached.diagnosis == first.diagnosis
    assert regen.cached is False
    assert regen.provider == "gemini-3.5-flash-lite"


def test_gemini_service_sanitizes_em_dash_and_en_dash_output(phase3_db: TursoClient) -> None:
    """Verify em-dash and en-dash returned by Gemini are strictly sanitized before DB and response."""
    deal = _fetch_deal(phase3_db, "RP-1004")

    def handler(request: httpx.Request) -> httpx.Response:
        dirty_json = {
            "diagnosis": f"Deal berisiko tinggi {EM_DASH} tertahan 50{EN_DASH}60 hari di tahap aktif.",
            "ae_action_steps": [
                f"Langkah 1 {EM_DASH} konfirmasi sponsor anggaran klien.",
                f"Langkah 2 {EN_DASH} kirim ringkasan nilai ROI dalam 2{EN_DASH}3 hari.",
                f"Langkah 3{EM_DASH}jadwalkan sesi evaluasi teknis bersama tim klien.",
            ],
            "reengagement_subject": f"Tindak lanjut {EN_DASH} Towing & Hitches {EM_DASH} Q1",
            "reengagement_body": (
                f"Halo Tim Davis and Sons, kami menyiapkan ringkasan opsi paket 10{EN_DASH}20% "
                f"lebih efisien {EM_DASH} apakah kita bisa berdiskusi singkat minggu ini?"
            ),
        }
        return httpx.Response(
            200,
            json={"candidates": [{"content": {"parts": [{"text": json.dumps(dirty_json)}]}}]},
        )

    cfg = Settings(gemini_api_key="fake-gemini-key", gemini_model="gemini-3.5-flash-lite")

    async def _run():
        transport = httpx.MockTransport(handler)
        async with httpx.AsyncClient(transport=transport) as mock_http:
            return await generate_rescue_plan(
                phase3_db, deal, force_regenerate=True, settings=cfg, http_client=mock_http
            )

    result = asyncio.run(_run())
    assert result.provider == "gemini-3.5-flash-lite"
    assert not contains_forbidden_dash(result)
    assert EM_DASH not in result.diagnosis and EN_DASH not in result.diagnosis

    saved_row = asyncio.run(
        phase3_db.fetch_one(
            "SELECT * FROM rescue_plans WHERE deal_id = ? ORDER BY id DESC LIMIT 1",
            ["RP-1004"],
        )
    )
    assert saved_row is not None
    assert not contains_forbidden_dash(saved_row)


def test_gemini_service_429_triggers_deterministic_fallback(phase3_db: TursoClient) -> None:
    """Verify HTTP 429 quota error smoothly degrades to rule_based_fallback."""
    deal = _fetch_deal(phase3_db, "RP-1005")

    def handler_429(request: httpx.Request) -> httpx.Response:
        return httpx.Response(429, json={"error": {"message": "Quota exceeded"}})

    cfg = Settings(gemini_api_key="fake-gemini-key", gemini_model="gemini-3.5-flash-lite")

    async def _run():
        transport = httpx.MockTransport(handler_429)
        async with httpx.AsyncClient(transport=transport) as mock_http:
            return await generate_rescue_plan(
                phase3_db, deal, force_regenerate=True, settings=cfg, http_client=mock_http
            )

    fallback = asyncio.run(_run())
    assert fallback.provider == "rule_based_fallback"
    assert fallback.cached is False
    assert len(fallback.ae_action_steps) == 3
    assert deal["company_name"] in fallback.diagnosis
    assert not contains_forbidden_dash(fallback)


def test_discord_dry_run_and_live_mode_with_idempotency(
    client: TestClient,
    phase3_db: TursoClient,
) -> None:
    """Verify Discord Rich Embed formatting, sanitization, idempotency, and mocked LIVE delivery."""
    deal = _fetch_deal(phase3_db, "RP-1001")
    note_with_dash = f"Mohon review deal desk {EM_DASH} diskon 5{EN_DASH}10% disiapkan."
    expected_key = compute_discord_idempotency_key(
        deal_id="RP-1001",
        ml_win_probability=deal["ml_win_probability"],
        risk_tier=deal["risk_tier"],
        note=note_with_dash,
    )

    resp1 = client.post(
        "/api/integrations/discord/escalate",
        json={"deal_id": "RP-1001", "note": note_with_dash},
    )
    assert resp1.status_code == 200
    body1 = resp1.json()
    assert body1["status"] == "DRY_RUN_LOGGED"
    assert body1["execution_mode"] == "DRY_RUN"
    assert body1["idempotency_key"] == expected_key
    assert not contains_forbidden_dash(body1)

    embeds = body1["payload"]["embeds"]
    assert len(embeds) == 1
    field_names = {f["name"] for f in embeds[0]["fields"]}
    assert {
        "Deal ID",
        "Deal Value (USD)",
        "ML Win Probability",
        "Risk Tier",
        "Top 2 SHAP Risk Drivers",
        "AE Escalation Note",
    }.issubset(field_names)

    # Duplicate Discord escalation returns DUPLICATE_SKIPPED
    resp2 = client.post(
        "/api/integrations/discord/escalate",
        json={"deal_id": "RP-1001", "note": note_with_dash},
    )
    assert resp2.status_code == 200
    assert resp2.json()["status"] == "DUPLICATE_SKIPPED"

    # Mocked LIVE Discord delivery
    deal2 = _fetch_deal(phase3_db, "RP-1006")
    webhook_calls: list[dict] = []

    def discord_handler(request: httpx.Request) -> httpx.Response:
        webhook_calls.append(
            {"url": str(request.url), "body": json.loads(request.read().decode("utf-8"))}
        )
        return httpx.Response(204)

    live_cfg = Settings(
        integration_mode="LIVE",
        discord_webhook_url="https://discord.com/api/webhooks/12345/abcdef",
    )

    async def _run_live() -> tuple:
        transport = httpx.MockTransport(discord_handler)
        async with httpx.AsyncClient(transport=transport) as mock_http:
            sent = await escalate_deal_to_discord(
                phase3_db,
                deal2,
                note="Butuh persetujuan VP Sales",
                settings=live_cfg,
                http_client=mock_http,
            )
            dup = await escalate_deal_to_discord(
                phase3_db,
                deal2,
                note="Butuh persetujuan VP Sales",
                settings=live_cfg,
                http_client=mock_http,
            )
            return sent, dup

    sent, dup = asyncio.run(_run_live())
    assert sent.status == "SENT"
    assert sent.execution_mode == "LIVE"
    assert sent.http_status == 204
    assert len(webhook_calls) == 1
    assert webhook_calls[0]["url"] == "https://discord.com/api/webhooks/12345/abcdef"
    assert dup.status == "DUPLICATE_SKIPPED"
    assert len(webhook_calls) == 1


def test_rescue_endpoint_audit_logs_and_rate_limiting(
    client: TestClient,
    phase3_db: TursoClient,
) -> None:
    """Verify /rescue-plan endpoint, /audit-logs filtering, and 429 rate-limit enforcement."""
    # 1. Rescue plan endpoint (empty GEMINI_API_KEY defaults safely to rule_based_fallback)
    resp_rescue = client.post("/api/deals/RP-1001/rescue-plan")
    assert resp_rescue.status_code == 200
    plan = resp_rescue.json()
    assert plan["deal_id"] == "RP-1001"
    assert plan["cached"] is False
    assert len(plan["ae_action_steps"]) == 3
    assert not contains_forbidden_dash(plan)

    # Cached response on second call
    resp_cached = client.post("/api/deals/RP-1001/rescue-plan", json={"force_regenerate": False})
    assert resp_cached.status_code == 200
    assert resp_cached.json()["cached"] is True

    # Missing deal returns 404
    assert client.post("/api/deals/RP-9999/rescue-plan").status_code == 404
    assert (
        client.post("/api/integrations/hubspot/sync", json={"deal_id": "RP-9999"}).status_code
        == 404
    )
    assert (
        client.post("/api/integrations/discord/escalate", json={"deal_id": "RP-9999"}).status_code
        == 404
    )

    # 2. Populate audit logs via HubSpot (now embedding cached rescue plan!) and Discord
    hs_resp = client.post(
        "/api/integrations/hubspot/sync",
        json={"deal_id": "RP-1001", "include_rescue_task": True},
    )
    assert hs_resp.status_code == 200
    assert hs_resp.json()["payload"]["task_object"]["source_rescue_plan_id"] is not None

    dc_resp = client.post(
        "/api/integrations/discord/escalate",
        json={"deal_id": "RP-1001", "note": "Priority Q1 deal"},
    )
    assert dc_resp.status_code == 200

    # 3. Query /api/audit-logs with filters
    all_logs = client.get("/api/audit-logs")
    assert all_logs.status_code == 200
    assert all_logs.json()["total"] == 2
    assert all_logs.json()["items"][0]["target_system"] == "discord"  # newest first

    hs_only = client.get(
        "/api/audit-logs",
        params={"target_system": "hubspot", "execution_mode": "DRY_RUN", "limit": 10},
    )
    assert hs_only.status_code == 200
    assert hs_only.json()["total"] == 1
    assert hs_only.json()["items"][0]["target_system"] == "hubspot"

    live_only = client.get("/api/audit-logs", params={"execution_mode": "LIVE"})
    assert live_only.status_code == 200
    assert live_only.json()["total"] == 0

    # 4. Enforce sliding-window rate limit (429 + Retry-After)
    orig_max = default_rate_limiter.max_requests
    orig_win = int(default_rate_limiter.window_seconds)
    try:
        default_rate_limiter.configure(max_requests=2, window_seconds=60)
        assert (
            client.post(
                "/api/integrations/hubspot/sync",
                json={"deal_id": "RP-1001", "include_rescue_task": True},
            ).status_code
            == 200
        )
        assert (
            client.post(
                "/api/integrations/hubspot/sync",
                json={"deal_id": "RP-1001", "include_rescue_task": True},
            ).status_code
            == 200
        )
        limited = client.post(
            "/api/integrations/hubspot/sync",
            json={"deal_id": "RP-1001", "include_rescue_task": True},
        )
        assert limited.status_code == 429
        assert "retry-after" in {k.lower() for k in limited.headers.keys()}
    finally:
        default_rate_limiter.configure(max_requests=orig_max, window_seconds=orig_win)
