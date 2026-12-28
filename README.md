# QuotaLens: B2B Pipeline Intelligence & Deal-Risk Command Center

[![QuotaLens CI](https://github.com/DavinGhani/quotalens/actions/workflows/ci.yml/badge.svg)](https://github.com/DavinGhani/quotalens/actions/workflows/ci.yml)
[![Live Demo](https://img.shields.io/badge/Live%20Demo-quotalens--six.vercel.app-2563EB?style=flat)](https://quotalens-six.vercel.app)
[![Holdout ROC-AUC](https://img.shields.io/badge/Holdout%20ROC--AUC-0.930-059669?style=flat)](#holdout-model-benchmarks)
[![Runtime Bundle](https://img.shields.io/badge/Python%20Runtime-%3C%2035%20MB%20Pure%20Python-4F46E5?style=flat)](#key-engineering-trade-offs)

**Live Demo:** https://quotalens-six.vercel.app *(Public `DRY_RUN` mode backed by Turso Cloud SQLite + Live Google Gemini Playbooks)*

QuotaLens is a serverless Go-To-Market (GTM) & Revenue Operations intelligence platform that sits on top of a B2B CRM. It replaces static, optimistic CRM stage weights with **calibrated win-probability predictions** (LightGBM + Platt Scaling), explains every deal's risk profile via **exact TreeSHAP**, generates **AI-assisted Rescue Playbooks**, and closes the loop with **idempotent HubSpot CRM v3 write-back** and **Discord Deal Desk escalations**.

> **Design Principle (GTM Systems Architecture):** The CRM remains the **System of Record** (where Account Executives manage stages and activities). QuotaLens operates as the **System of Intelligence & Action**, scoring pipeline risk, quantifying forecast bias, and syncing structured custom properties, follow-up tasks, and Slack/Discord alerts back into operational tools with full auditability.

---

## Business Problem & GTM Impact

B2B sales teams commonly forecast revenue using fixed CRM stage probabilities (for example: Discovery 25%, Validation 50%, Proposal 75%). In practice, two deals in the same stage carry vastly different risk based on elapsed days, stage churn, historical client relationship, deal size, and competitive pressure.

QuotaLens addresses four operational RevOps workflows:

1. **Executive Forecast Calibration (`/`):** Compares **CRM Weighted Forecast** against **ML Calibrated Forecast**, quantifies the **Forecast Gap**, surfaces **Revenue at Risk** and **Sales Velocity**, and supports interactive **Stage Cross-Filtering** to triage priority deals immediately.
2. **Deal Inspection, Explainability & What-If Simulation (`/deals`):** Breaks down any opportunity's win probability into plain-English **SHAP probability drivers**, provides a **Paginated 200-Deal Pipeline Explorer**, and includes a real-time **What-If Simulator** (with one-click rescue presets) that recalculates win probability, expected revenue delta, and SHAP bars without mutating the database.
3. **AI Rescue Playbook & Closed-Loop CRM Actions (`/deals/:dealId`):** Generates a structured diagnosis, 3 tactical AE action steps, and a copy-ready re-engagement email via **Google Gemini REST API** (`gemini-3.5-flash-lite`, with deterministic `rule_based_fallback` when offline or quota-limited), then pushes scores + associated follow-up Tasks to **HubSpot CRM v3** and escalates High Risk deals to **Discord**.
4. **Batch CSV Scoring (`/batch`) & Sync Audit Logs (`/logs`):** Scores uploaded CRM CSV exports (up to 500 rows) or a built-in 50-deal holdout sample in one request with downloadable forecast CSV output, and records every CRM/webhook dispatch with SHA-256 idempotency keys and a JSON payload inspector drawer.

---

## Live Closed-Loop Integration Proof

Verified end-to-end in `LIVE` mode on deal `RP-1094` (**Newton and Sons**, `$613,496`, `0.4%` calibrated win probability, `High Risk`), with full audit trails persisted in Turso Cloud SQLite (`/logs`):

### 1. HubSpot CRM v3 Write-Back (Custom Properties + Associated Rescue Task)

Synced directly to HubSpot Deal ID `384759980771` (`HTTP 201`), updating custom deal properties (`ml_win_probability`, `risk_tier`, `top_risk_driver`) and attaching a High-priority Rescue Playbook Task via HubSpot CRM v3 Task-to-Deal association (`associationTypeId: 216`). Subsequent duplicate clicks return `DUPLICATE_SKIPPED` via deterministic SHA-256 idempotency key.

![HubSpot Live Sync: Deal and Associated Rescue Task](assets/screenshots/hubspot-live-sync.jpg)

### 2. Discord Deal Desk Rich Embed Escalation

Dispatched to `#revops-deal-desk` (`HTTP 204`) with color-coded risk severity, deal metadata, Top 2 SHAP risk drivers in probability percentage impact, and AE escalation context.

![Discord Live Escalation: Rich Embed Alert](assets/screenshots/discord-live-alert.png)

---

## System Architecture

QuotaLens uses **Decoupled Offline Training & Lightweight Serverless Serving** so the entire stack runs on **Vercel Hobby + Turso Cloud** at zero cost:

```mermaid
flowchart LR
    subgraph Offline["Offline ML Pipeline (Google Colab)"]
        Data["IBM Watson Sales-Win-Loss (75,978 rows)"] --> Train["LightGBM (150 trees) + Platt Calibration"]
        Train --> Export["7 JSON/CSV Artifacts (~720 KB)"]
    end

    subgraph Vercel["Vercel Hobby Monorepo"]
        UI["React + Vite + TypeScript + Recharts SPA"] --> API["Single Python Function: api/index.py (FastAPI)"]
        API --> Engine["Pure-Python Float64 Tree + Exact TreeSHAP"]
        Export -. bundled .-> Engine
    end

    subgraph Cloud["Cloud Storage & Closed-Loop Integrations"]
        API --> DB["Turso Cloud SQLite (Hrana v2 HTTP API) / Local SQLite Fallback"]
        API --> Gemini["Google Gemini REST API (or Deterministic Fallback)"]
        API --> HubSpot["HubSpot CRM v3 (Properties + Task Assoc 216)"]
        API --> Discord["Discord Webhook (Rich Embed Alerts)"]
    end
```

### Key Engineering Trade-offs

- **Zero Heavy ML Libraries in Production (`< 35 MB` bundle):** Instead of shipping `lightgbm`, `shap`, `pandas`, `scipy`, or `numpy` into serverless functions (which bloat cold starts and exceed lightweight bundle targets), `backend/ml_runtime/` executes full IEEE-754 float64 LightGBM tree traversal, O(1) set-based categorical splits, Lundberg path-dependent flat-list TreeSHAP, and Platt/Isotonic calibration in pure Python. Automated CI tests verify parity against native LightGBM + SHAP across 20 holdout fixtures within `< 1e-5`.
- **Single-Function Vercel Hobby Layout:** All FastAPI modules live in `backend/` and tests in `tests/`, leaving only `api/index.py` under `api/`. This keeps the deployment to **1 serverless function** (well under Vercel Hobby's 12-function limit).
- **Idempotent Dual-Mode Integrations (`DRY_RUN` default / `LIVE`):** Every HubSpot sync and Discord escalation computes a deterministic 24-character SHA-256 `idempotency_key` before dispatching. Double-clicking returns `DUPLICATE_SKIPPED` with the original audit payload instead of creating duplicate CRM tasks or spamming channels. Public demos default safely to `DRY_RUN`.
- **Resilient Database & LLM Degradation:** `backend/db/turso_client.py` talks to Turso Cloud via pure-HTTP Hrana v2 (`/v2/pipeline`) with zero native C extensions, and automatically falls back to local `sqlite3` (`local_dev.db`) when `TURSO_DATABASE_URL` is unset. `backend/services/gemini_service.py` calls Gemini directly via `httpx` and falls back deterministically to SHAP-grounded playbooks if no API key is configured or HTTP 429 occurs.

---

## Holdout Model Benchmarks

Evaluated on the stratified 15% holdout test split (`11,397` opportunities) from the cleaned IBM Watson Sales-Win-Loss dataset (`75,978` total rows, 21 features: 15 core CRM fields + 6 RevOps derived velocity/churn features):

| Model | ROC-AUC | PR-AUC | Log Loss | Brier Score | ECE |
|---|---:|---:|---:|---:|---:|
| Baseline Logistic Regression | 0.86905 | 0.68349 | 0.36139 | 0.11456 | 0.01275 |
| LightGBM Raw (150 trees) | 0.93027 | 0.82029 | 0.27367 | 0.08458 | 0.01553 |
| **LightGBM + Platt Scaling (Production)** | **0.93027** | **0.82029** | **0.27232** | **0.08460** | **0.01234** |
| LightGBM + Isotonic Calibration | 0.93003 | 0.80996 | 0.27285 | 0.08476 | 0.01119 |

---

## Repository Structure

```text
.
├── api/
│   ├── index.py                    # Single Vercel Python Serverless Function entrypoint
│   ├── requirements.txt            # Lightweight runtime dependencies
│   └── requirements-dev.txt        # Pytest dev dependencies
├── backend/
│   ├── core/                       # Settings, sliding-window rate limiter, text sanitizer
│   ├── db/                         # Turso HTTP Pipeline + local SQLite client, migrations, seed CLI
│   ├── ml_runtime/                 # Pure-Python feature builder, TreeSHAP engine, business mapper
│   ├── routers/                    # FastAPI routes (/health, /overview, /deals, /batch, /integrations, /audit-logs)
│   ├── schemas/                    # Pydantic v2 request/response contracts
│   └── services/                   # Overview aggregation, Gemini, HubSpot CRM v3, Discord webhook
├── artifacts/                      # 7 versioned ML & seed artifacts (~720 KB total)
├── colab/                          # End-to-end training, calibration, and parity notebook
├── frontend/                       # React 18 + Vite + TypeScript + Tailwind CSS v4 + Recharts
├── scripts/
│   └── setup_live_integrations.py  # CLI to seed Turso, bootstrap HubSpot properties, and verify LIVE mode
├── tests/                          # 46 automated pytest tests (parity, contracts, idempotency, sanitizer)
├── .github/workflows/ci.yml        # GitHub Actions CI (backend tests, bundle guard, frontend build)
├── requirements.txt                # Root Python manifest for Vercel runtime
├── vercel.json                     # Vercel monorepo routing & serverless bundle config
└── .env.example                    # Environment variable template
```

---

## API Reference

| Endpoint | Method | Purpose |
|---|---|---|
| `/api/health` | `GET` | Health status, active `integration_mode`, model version, and holdout benchmarks |
| `/api/overview` | `GET` | Filtered executive KPIs, forecast gap, stage breakdown, risk distribution, priority deals |
| `/api/deals` | `GET` | Paginated, searchable, filterable, sortable active pipeline table |
| `/api/deals/{deal_id}` | `GET` | Deal profile, calibrated win probability, Top 5 & all 21 SHAP drivers, slider bounds |
| `/api/deals/{deal_id}/simulate` | `POST` | Stateless real-time What-If re-scoring + updated SHAP drivers |
| `/api/deals/{deal_id}/rescue-plan` | `POST` | Cached or freshly generated AI Rescue Playbook (Gemini REST or fallback) |
| `/api/batch/score` | `POST` | Multipart CSV scoring (up to 500 deals) or `?use_sample=true` (50 holdout deals) |
| `/api/integrations/hubspot/sync` | `POST` | Idempotent HubSpot CRM v3 deal property write-back + associated follow-up Task |
| `/api/integrations/discord/escalate` | `POST` | Idempotent Discord Rich Embed Deal Desk escalation |
| `/api/audit-logs` | `GET` | Chronological integration audit trail filterable by system, mode, and deal ID |

---

## Local Development (Zero External Keys Required)

By default, QuotaLens runs in `INTEGRATION_MODE=DRY_RUN` with an automatic local SQLite database (`local_dev.db`).

### 1. Backend Setup & Seed

```bash
pip install -r requirements.txt -r api/requirements-dev.txt
python backend/db/seed.py
python -m uvicorn api.index:app --host 127.0.0.1 --port 8000 --reload
```

### 2. Frontend Setup

```bash
cd frontend
npm install
npm run dev
```

Open `http://localhost:5173`. Vite proxies all `/api/*` requests directly to `http://127.0.0.1:8000`.

### 3. Run Automated Tests

```bash
pytest -v tests
cd frontend && npm run typecheck && npm run build
```

---

## Enabling LIVE Integrations (Turso, Gemini, HubSpot, Discord)

Copy `.env.example` to `.env` and fill in the services you want to activate:

```bash
cp .env.example .env
```

### 1. Turso Cloud SQLite (Persistent Serverless Database)

1. Create a free database at [turso.tech](https://turso.tech) (for example `quotalens-prod`).
2. Copy the database URL (`libsql://...turso.io`) and generate a read/write auth token.
3. Set `TURSO_DATABASE_URL` and `TURSO_AUTH_TOKEN` in `.env`.
4. Run migrations and seed all 200 active holdout deals idempotently:
   ```bash
   python scripts/setup_live_integrations.py --seed-turso
   ```

### 2. Google Gemini API (Live AI Rescue Playbooks)

1. Generate a free API key in [Google AI Studio](https://aistudio.google.com/apikey).
2. Set `GEMINI_API_KEY` (and optionally `GEMINI_MODEL=gemini-3.5-flash-lite`) in `.env`.

### 3. HubSpot CRM v3 (Free Developer Sandbox / Portal)

1. Create a free HubSpot account or Developer Test Account, then open **Settings > Integrations > Private Apps > Create a private app**.
2. Grant these CRM scopes:
   - `crm.objects.deals.read` and `crm.objects.deals.write`
   - `crm.schemas.deals.read` and `crm.schemas.deals.write`
   - `crm.objects.tasks.read` and `crm.objects.tasks.write` (if `tasks` is not listed in your portal UI, enable `crm.objects.contacts.write` as HubSpot's fallback engagement scope)
3. Copy the Private App Access Token into `HUBSPOT_ACCESS_TOKEN` in `.env`.
4. Bootstrap the 3 custom deal properties (`ml_win_probability`, `risk_tier`, `top_risk_driver`) and link the top 5 High Risk deals automatically:
   ```bash
   python scripts/setup_live_integrations.py --setup-hubspot --link-deals 5
   ```
   *(Any unlinked deal synced later in `LIVE` mode is also auto-created in HubSpot on HTTP 404, saved back to `deals.hubspot_deal_id`, and linked to its follow-up Task via HubSpot association type `216`.)*

### 4. Discord Incoming Webhook (`#revops-deal-desk`)

1. Open your Discord server channel settings -> **Integrations > Webhooks > New Webhook**.
2. Copy the Webhook URL into `DISCORD_WEBHOOK_URL` in `.env`.

### 5. Verify & Run Live End-to-End Smoke Test

```bash
# Check connectivity for all configured services (never prints secrets)
python scripts/setup_live_integrations.py --check

# Set INTEGRATION_MODE=LIVE in .env, then run a real end-to-end test on RP-1001
python scripts/setup_live_integrations.py --test-live-sync RP-1001
```

> **Portfolio Safety Tip:** After recording your live HubSpot + Discord demo, switch `INTEGRATION_MODE=DRY_RUN` in Vercel Production Environment Variables so public visitors can safely test every button, inspect generated payloads, and verify idempotency without exhausting API quotas or creating spam records.

---

## Deploying to Vercel Hobby

1. Push this repository to GitHub (`docs/` and `data/` are excluded automatically via `.gitignore`).
2. Import the repository in [Vercel](https://vercel.com/new) (leave **Root Directory** at `.`, as `vercel.json` handles both the `frontend/` Vite build and `api/index.py`).
3. Configure Environment Variables in **Vercel Project Settings > Environment Variables**:
   - `INTEGRATION_MODE`: `DRY_RUN` (for public portfolio demo) or `LIVE` (for sandbox testing)
   - `TURSO_DATABASE_URL`: `libsql://your-db.turso.io`
   - `TURSO_AUTH_TOKEN`: your Turso auth token
   - `GEMINI_API_KEY`: optional (recommended for live AI Rescue Playbooks)
   - `GEMINI_MODEL`: `gemini-3.5-flash-lite`
   - `HUBSPOT_ACCESS_TOKEN`: required only when `INTEGRATION_MODE=LIVE`
   - `DISCORD_WEBHOOK_URL`: required only when `INTEGRATION_MODE=LIVE`
4. Deploy. Verify `/api/health`, `/`, `/deals`, `/batch`, and `/logs` on your live `.vercel.app` URL.
