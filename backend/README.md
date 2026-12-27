# Backend Architecture (`backend/`)

This package provides the clean industry-standard backend namespace while keeping existing root-level imports (`app:app`, `tests/*`, `Dockerfile`, CI workflows) **100% backwards-compatible**.

## Subpackages & Layers

- **`backend/nifty/`** — NIFTY 50 Intelligence domain modules (`feed`, `logic`, `workflow`, `evaluation`, `jobs`, `stream_guard`, `context`, `indicators`, `alerts`, `sharing`).
- **Core Flask runtime** (at repo root for WSGI/Docker compatibility):
  - `app.py`, `app_runtime.py` — Flask app factory & HTTP routes
  - `db.py` — SQLite / PostgreSQL persistence & additive migrations
  - `auth.py`, `mfa.py`, `oidc.py`, `security.py` — Auth, sessions, API keys
  - `brokerdata.py`, `market.py`, `realdata.py`, `data_provenance.py` — Market data & Upstox integration
  - `prediction.py`, `backtest.py`, `tracking.py`, `fundamentals.py` — Forecasting, backtesting & analytics
  - `jobs.py`, `alerts.py`, `webhooks_outbox.py` — Background jobs & notifications

## Migration Policy

To avoid breaking `Dockerfile`, `docker-compose*.yml`, `.github/workflows/tests.yml`, and existing imports, move root modules into `backend/` subpackages **only** in dedicated, reviewed PRs that update CI/Docker/imports atomically.
