# Project Architecture

Industry-standard layered architecture for **Stock-Market-Prediction / NIFTY Intelligence**, organized cleanly into **`frontend/`** and **`backend/`** while keeping existing root Flask entrypoints, Docker, and CI workflows green.

## High-Level Diagram

```mermaid
flowchart LR
  User["Browser (User)"] --> React["frontend/ (React + TS + Vite :5173)"]
  User --> Legacy["Legacy Flask UI (templates/ + static/ :5000)"]
  React -->|"/api/* proxy"| API["Flask API (app.py / app_runtime.py :5000)"]
  Legacy --> API
  API --> Nifty["backend/nifty/ (NIFTY Intelligence Domain)"]
  API --> Core["Core Services (market, brokerdata, prediction, backtest, tracking)"]
  Nifty --> DB["db.py (SQLite / Postgres)"]
  Core --> DB
  Core --> Upstox["Upstox / Yahoo / NSE EOD"]
```

## Directory Layout

| Directory | Purpose | Status |
|---|---|---|
| `frontend/` | Modern **React + TypeScript + Vite** TradingView-style UI | Active (`npm run dev` → `:5173`) |
| `backend/` | Clean backend namespace (`backend/nifty/` re-exports NIFTY modules) | Active (non-breaking facade) |
| `templates/`, `static/` | Legacy server-rendered Flask UI (zero build step) | Active (`:5000`, required by CI/smoke) |
| `scripts/` | `smoke.py`, `ab_*.py` model experiments | Active |
| `tests/` | Unit, API, security, and isolation tests | Active |
| `docs/` | Architecture, roadmaps, and contributor guides | Active |

## Backend Layer Mapping

- **Presentation / API:** `app.py`, `app_runtime.py`, `observability.py`
- **NIFTY Intelligence Domain (`backend/nifty/`):** `nifty_feed.py`, `nifty_logic.py`, `nifty_workflow.py`, `nifty_evaluation.py`, `nifty_jobs.py`, `nifty_stream_guard.py`, `nifty_context.py`, `nifty_indicators.py`, `nifty_alerts.py`, `nifty_sharing.py`
- **Market Data & Brokers:** `market.py`, `realdata.py`, `brokerdata.py`, `data_provenance.py`, `feed.py`, `fundamentals.py`, `providers.py`
- **Forecasting & Backtesting:** `prediction.py`, `backtest.py`, `ml.py`, `tracking.py`, `seasonality.py`, `planner.py`
- **Persistence & Jobs:** `db.py`, `jobs.py`, `warehouse.py`, `webhooks_outbox.py`
- **Auth & Security:** `auth.py`, `mfa.py`, `oidc.py`, `security.py`, `audit_chain.py`, `workspaces.py`, `api_quotas.py`, `billing.py`
