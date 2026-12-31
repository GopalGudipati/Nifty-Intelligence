# NIFTY Intelligence | Stock Tracker

[![CI](https://github.com/GopalGudipati/Stock-Market-Prediction/actions/workflows/tests.yml/badge.svg?branch=main)](https://github.com/GopalGudipati/Stock-Market-Prediction/actions/workflows/tests.yml)

A local-first market research and paper-trading application built for our own financial research. The immediate objective is a dependable NIFTY 50 decision-support workflow, with BANKNIFTY and Indian options context. The broader stock tracker includes other instrument definitions, charts, screening, portfolios and strategy research.

**Priority: data reliability, explainable forecasts, out-of-sample validation and usability—not guaranteed returns or automated live trading.**

## Contents

- [Current capabilities](#current-capabilities)
- [Data integrity and limitations](#data-integrity-and-limitations)
- [Architecture](#architecture)
- [Run locally](#run-locally)
- [Connect Upstox](#connect-upstox)
- [Configuration](#configuration)
- [Docker deployment](#docker-deployment)
- [API overview](#api-overview)
- [Testing and quality gates](#testing-and-quality-gates)
- [Roadmap and responsibilities](#roadmap-and-responsibilities)
- [Contributing](#contributing)

## Current capabilities

| Area | What the repository provides |
|---|---|
| Forecasting | On-demand stock/index forecast UI and statistical 1/7/30/90-day forecasts with estimated ranges; a separate NIFTY intraday scoring, snapshot and outcome-evaluation foundation |
| Indian market research | NIFTY dashboard, index options chain via authenticated Upstox, indicators, trend/range analysis and watchlists |
| Charts | Candlestick and line views, indicators, drawing tools, layouts and replay |
| Paper research | Strategy/backtest tools, paper trades, portfolio risk, alerts and accuracy-ledger infrastructure |
| Platform | Separate React frontend and Flask JSON API, SQLite, optional Postgres/Redis, account/authentication and operational tooling |

Implementation is not the same as validation. Some features depend on provider data that is not yet wired to a replacement after removal of Yahoo Finance. A chart, a successful build or a simulated forecast is not proof of an effective live-market prediction.

## Data integrity and limitations

PR [#227](https://github.com/GopalGudipati/Stock-Market-Prediction/pull/227) removed Yahoo Finance and made Upstox the supported broker/provider. PR [#228](https://github.com/GopalGudipati/Stock-Market-Prediction/pull/228) moved the Predictions and NIFTY pages to explicit on-demand generation.

- The authenticated Upstox integration exposes OAuth, quotes, candles, option chains and an optional WebSocket stream.
- **Important gap:** `backend/realdata.py` still has empty-return bulk daily/intraday fetch functions, and several `backend/fundamentals.py` fetchers are stubs. The live Upstox endpoints do not automatically prove end-to-end forecast data ingestion. Fundamentals, news and broad global asset coverage may be unavailable.
- The simulated mode is for development and paper research; simulated or unavailable data must never be represented as real or used as evidence of live accuracy.
- Surface provider, source timestamp, receipt timestamp and freshness (live, delayed, EOD, stale, simulated, unavailable). Reject stale or malformed observations and log no-signal decisions on invalid live inputs.
- Live NIFTY intraday workflow must guard synchronization and stale data before producing an actionable research signal. Preserve original prediction snapshots; store monitoring and evaluation separately.
- No real broker orders are placed. No accuracy or profit guarantee is made.

See [data provenance](docs/DATA-PROVENANCE.md), [NIFTY execution roadmap](docs/NIFTY-INTELLIGENCE-ROADMAP.md) and the actual provider code. The historical experiments (`scripts/ab_nifty_intraday.py` and `scripts/ab_nifty_calibration.py`) currently record REJECT on synthetic harnesses; real historical validation and probability calibration are pending.

## Architecture

| Boundary | Technology |
|---|---|
| Frontend | React 19, TypeScript, Vite, Tailwind CSS 4, shadcn/ui |
| Backend | Python 3.12, Flask JSON APIs, Gunicorn in containers |
| Persistence | SQLite by default; optional PostgreSQL 16 |
| Jobs and rate limiting | In-process by default; optional Redis 7 |
| Market interface | Upstox SDK/REST/WebSocket, injected offline fixtures, local history cache |

~~~text
Browser -> React frontend (5173 dev / 8080 Docker)
           -> /api proxy -> Flask backend (5000)
                           -> domain services / prediction / evaluation
                           -> Upstox integration / cache
                           -> SQLite or PostgreSQL / optional Redis
~~~

~~~text
backend/                 Canonical Python services, persistence and providers
  web/                   Flask route blueprints
frontend/
  src/pages/             React routes
  src/components/ui/     shadcn/ui primitives
  src/components/charts/ Chart components
  src/styles/            Design tokens and global styles
  src/lib/api.ts         Frontend API boundary
app.py                   Stable Flask/WSGI entry point
*.py, web/               Legacy import compatibility shims only
tests/                   Offline unit, API and browser tests
scripts/                 Smoke, backup and A/B experiments
docs/                    Architecture, roadmap and contracts
.github/                 CI and contribution workflows
~~~

The legacy Flask-rendered UI was removed. Flask serves JSON; React owns the pages. New backend code belongs under `backend/`, and UI changes belong under `frontend/`. See [frontend architecture](docs/FRONTEND-ARCHITECTURE.md) and [frontend setup](frontend/README.md).

## Run locally

Prerequisites: Git, Python 3.12, Node.js 22 and npm. Docker Desktop is optional. Use separate terminals for the API and UI.

~~~powershell
git clone https://github.com/GopalGudipati/Stock-Market-Prediction.git
cd Stock-Market-Prediction
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
$env:STOCK_MARKET_MODE = "simulated"
python app.py
~~~

On macOS/Linux, use `source .venv/bin/activate` and `export STOCK_MARKET_MODE=simulated` instead of the PowerShell activation and environment commands.

In a second terminal, from the repository root:

~~~bash
cd frontend
npm ci
npm run dev
~~~

- UI: http://localhost:5173
- API health: http://127.0.0.1:5000/api/health
- Stop each terminal with Ctrl+C.

For frontend production builds, run `npm run build` inside `frontend/`. Vite proxies API calls to the backend; set `VITE_BACKEND_URL` only if the backend address differs.

## Connect Upstox

1. Create or select your own developer app in [Upstox Developer Apps](https://upstox.com/developer/apps).
2. Register the exact callback URL for the UI you open (local example: `http://localhost:5173/api/brokers/upstox/callback`).
3. Set `UPSTOX_CLIENT_ID`, `UPSTOX_CLIENT_SECRET` and `UPSTOX_REDIRECT_URI` in the **backend terminal** before starting Flask. Never expose secrets in Vite variables or commit them.
4. Open Settings → Upstox → Connect and finish OAuth. Confirm the connection status, then verify data source and timestamps on the option chain/quote.
5. Reconnect when the token expires (the app models expiry at 03:30 IST). Disconnect removes the local credentials; do not assume it revokes the upstream token.
6. Before treating a forecast as live, verify its end-to-end inputs against the broker. An authenticated connection alone is insufficient.

Use your own credentials, keep tokens private, and remain read-only. The bulk ingestion gap above must be addressed before relying on live forecasts.

## Configuration

| Environment variable | Purpose |
|---|---|
| `STOCK_MARKET_MODE` | `simulated` for deterministic offline tests; `auto` allows fallback; `real` requests real data (verify actual source and availability) |
| `STOCK_SECRET_KEY` | Long random signing/encryption key; required by Compose and production HTTPS |
| `STOCK_DB_PATH` | SQLite path, default `stock.db` for local use |
| `STOCK_HTTPS` | Set `1` only behind working HTTPS; enables secure cookies/HSTS |
| `UPSTOX_CLIENT_ID` / `UPSTOX_CLIENT_SECRET` / `UPSTOX_REDIRECT_URI` | Server-side OAuth setup |
| `STOCK_WORKER_THREADS` | Background worker count (zero for selected deterministic tests) |
| `STOCK_DATABASE_URL` | Optional Postgres connection URL |
| `STOCK_QUEUE_URL` | Optional Redis connection URL |
| `STOCK_BACKUP_DIR` | Backup directory |
| `STOCK_BASE_URL` | Public-facing UI address used for OAuth defaults |
| `STOCK_FEED_WS_URL` / `STOCK_FEED_SYMBOLS` / `STOCK_FEED_STALE_S` | Optional generic WebSocket feed settings |

There is no committed `.env.example` in the current checkout. Set variables in the shell for `python app.py`; Compose can load a private local `.env` file. Never commit `.env`, credentials, database files, tokens, private exports or backups. Preserve the same strong secret across restarts to retain access to encrypted stored credentials.

## Docker deployment

From the repository root, in PowerShell:

~~~powershell
$env:STOCK_SECRET_KEY = [string](python -c "import secrets; print(secrets.token_hex(32))")
$env:STOCK_MARKET_MODE = "simulated"
docker compose up --build -d
docker compose ps
~~~

Keep the generated key securely for subsequent restarts; do not regenerate it for an existing database. In Bash, set these as exported environment variables instead.

Open http://localhost:8080; API remains on port 5000. `docker compose down` stops the stack without removing the data volume. Never use `down -v` on a real database unless deliberately deleting disposable test data.

For shared deployments, `docker-compose.prod.yml` adds PostgreSQL and Redis. Set a strong `STOCK_DB_PASSWORD` and persistent `STOCK_SECRET_KEY`, configure HTTPS reverse proxy and restrict access to backend/database ports before deployment.

~~~powershell
docker compose -f docker-compose.prod.yml up --build -d
~~~

The production profile defaults to HTTPS secure-cookie settings. For isolated local HTTP testing only, explicitly set `STOCK_HTTPS=0`. Back up before upgrades; migrations must be additive and idempotent.

~~~bash
docker compose exec stock-tracker python scripts/backup.py --db /data/stock.db --outdir /data/backups --encrypt
~~~

Run a restore drill to a separate database rather than replacing live user data. Check `/api/health` for readiness and `/metrics` or `/metrics/prometheus` for operational telemetry subject to authentication.

## API overview

Use the JSON route inventory at `GET /api/docs.json` for current contracts. JSON routes support the versioned `/api/v1/` alias. Protected routes use session authentication or supported API keys.

| Endpoint | Purpose |
|---|---|
| `GET /api/health` | Health/readiness and source counts |
| `GET /api/stocks` | Quotes and filters |
| `GET /api/stocks/NIFTY/prediction` | Statistical forecast consumed by the on-demand UI |
| `GET /api/stocks/NIFTY/history?range=1M` | Price history |
| `GET /api/indices/NIFTY/options/chain?provider=upstox` | Index option chain |
| `GET /api/brokers/upstox/status` | Broker connection status |
| `GET /api/brokers/upstox/candles` | Authenticated historical/intraday candle endpoint |
| `POST /api/brokers/upstox/stream` | Start supported quote stream; DELETE to stop |
| `GET /api/stream` | SSE live updates |

Broker profile, holdings, positions and orders endpoints are read-only. See the route inventory for exact arguments and auth requirements.

## Testing and quality gates

~~~bash
python -m pip install -r requirements.txt ruff==0.17.8 coverage==7.18.0 mypy==1.20.2
ruff check .
mypy
python -m unittest tests.test_brokerdata tests.test_realdata tests.test_prediction
python scripts/smoke.py
~~~

Use the **exact fast test suites in [.github/workflows/tests.yml](.github/workflows/tests.yml)** for the regular gate. Dedicated NIFTY module tests can also run explicitly:

~~~bash
python -m unittest tests.test_nifty_feed tests.test_nifty_logic tests.test_nifty_workflow tests.test_nifty_evaluation
~~~

Frontend:

~~~bash
cd frontend
npm ci
npm run build
~~~

Browser smoke (from repository root, after frontend build):

~~~bash
python -m pip install -r requirements-test.txt
python -m playwright install chromium
python -m unittest tests.test_playwright_smoke
~~~

The regular workflow executes six jobs: backend lint/types/tests/smoke/coverage (30% minimum), React build, Playwright, simulated Docker cold boot, Postgres parity and Redis adapter. The separate [full-tests workflow](.github/workflows/full-tests.yml) runs the complete unittest suite nightly/on demand. Tests use injected transports and must not touch live market APIs or place orders.

CI success validates software behavior, not live trading results. Keep model experiments origins-matched, use honest out-of-sample evaluation, record SHIP/REJECT, and change model constants only after a qualifying SHIP under [AGENTS.md](AGENTS.md).

## Roadmap and responsibilities

The project is co-developed for personal research:

- **Finance/product (Sarath):** market logic, assumptions, reference cases, data checks, historical and live paper validation.
- **Engineering (Gopal):** backend/frontend implementation, integrations, testing, security and deployment.
- **Joint:** approve scope and acceptance evidence, review results and maintain the release gate.

### Next work, in order

The active execution plan is the [dependency-ordered seven-phase Upstox-only upgrade roadmap](docs/NIFTY-UPGRADE-ROADMAP.md#remaining-execution-sequence), tracked in [#231](https://github.com/GopalGudipati/Stock-Market-Prediction/issues/231). Finish [#259](https://github.com/GopalGudipati/Stock-Market-Prediction/issues/259) (existing PR #260, research-only), then Phase 1 implementation [#274](https://github.com/GopalGudipati/Stock-Market-Prediction/issues/274), [#275](https://github.com/GopalGudipati/Stock-Market-Prediction/issues/275), [#276](https://github.com/GopalGudipati/Stock-Market-Prediction/issues/276) and final live verification [#262](https://github.com/GopalGudipati/Stock-Market-Prediction/issues/262); follow each linked predecessor and reviewed exit gate before starting the next issue. The original #232–#237 tickets are closed implementation milestones, not proof of live validation. [#179](https://github.com/GopalGudipati/Stock-Market-Prediction/issues/179) is the final shadow audit. The priority summary below describes the same remaining gaps.

| Priority | Deliverable | Evidence required |
|---|---|---|
| P0 | Wire and validate Upstox data ingestion | Real candles, timestamps, staleness/synchronization, no-signal behavior |
| P0 | Core NIFTY regression coverage | Existing NIFTY suites run in CI; no weakening of current tests |
| P0 | Historical validation | Real chronological out-of-sample A/B results vs baseline |
| P0 | [#179: 20-day real market paper audit](https://github.com/GopalGudipati/Stock-Market-Prediction/issues/179) | Immutable forecasts, actual outcomes and failure review over at least 20 sessions |
| P1 | Empirical calibration | Real held-out results; record SHIP or REJECT before changing constants |
| P1 | Readiness and scope review | Startup/caching, BANKNIFTY dedicated pipeline and unsupported data fields verified before expanding scope |

Roadmap tickets [#173–#178](docs/NIFTY-INTELLIGENCE-ROADMAP.md) and [#188–#195](docs/PRODUCT-SCOPE-AND-AUDIT.md) document earlier implementation milestones; closed tickets do not establish live-data accuracy. Track currently open work in [GitHub Issues](https://github.com/GopalGudipati/Stock-Market-Prediction/issues). Do not duplicate existing tickets or treat the README as proof of completed validation.

## Contributing

Read [AGENTS.md](AGENTS.md) and [CONTRIBUTING.md](CONTRIBUTING.md) before editing. Create a focused issue/branch from current main. Use the [PR template](.github/pull_request_template.md) with a meaningful title, concrete summary, exact verification results, risks and remaining limitations. Remove example comments/placeholders, leave unverified checks clearly pending, and request maintainer review. Do not push directly to main, bypass tests or merge your own PR via an agent.

> Research and educational use only. Forecasts are uncertain, market data can be delayed/unavailable, and simulated prices are not real prices. No automated live orders or guaranteed returns.
