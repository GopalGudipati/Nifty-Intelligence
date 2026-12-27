# Stock Tracker

A self-hosted dashboard for researching stocks, tracking a portfolio, exploring options, and testing trading strategies. The service uses Python 3.12, Flask, and SQLite. The repository also includes a React, TypeScript, and Vite frontend alongside the existing Flask-served pages during migration.

The app supports US and Indian equities, ETFs, indices, crypto, forex, and selected futures. Market data can come from Yahoo Finance, official NSE/BSE end-of-day bhavcopy files, or a broker account you connect with your own credentials. Simulated mode works offline; `auto` mode uses delayed Yahoo Finance data with a simulated fallback per symbol. The interface reports data status so generated prices can be distinguished from market observations.

> **Use for research and learning.** Forecasts, options analytics, and backtests are estimates based on available data. They are not investment advice, guaranteed results, or instructions to trade. Yahoo Finance data may be delayed; simulated data is not real market data.

## What you can do

- **Explore markets:** search and filter a broad symbol universe, view quotes and histories, compare symbols, and follow market breadth and momentum.
- **Review forecasts:** see 1, 7, 30, and 90-day forecast ranges, indicators, model accuracy, and interval calibration. Forecasts use a calibrated ensemble and are evaluated against historical outcomes.
- **Research a symbol:** inspect interactive charts, fundamentals, financial statements, earnings, dividends, corporate actions, news, analyst data, options, and multi-timeframe trend signals.
- **Track a portfolio:** record holdings, review P&L, allocation, risk, dividends, tax-lot buckets, diversification, and portfolio forecasts. Import broker holdings from CSV or XLSX.
- **Screen and alert:** filter the universe using technical, forecast, fundamentals, earnings, and options fields. Save screener presets and configure price, indicator, forecast, options, and strategy alerts.
- **Test strategies:** run built-in or custom strategies, compare with buy-and-hold, and use split-half or walk-forward optimization. OHLC execution supports limit entries, stops, targets, trailing stops, commissions, and slippage.
- **Use options tools:** inspect equity and index chains, implied volatility, Greeks, open-interest changes, skew, term structure, and payoff scenarios.
- **Keep your data:** user records and price caches are stored in SQLite. Scheduled backups, restore tools, CSV reports, and JSON import/export are available.
- **Install or deploy:** the frontend includes PWA/offline support. Run the app directly or deploy with Docker Compose.

## Quick start

Requires Python 3.12. From the repository directory:

### Windows PowerShell

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python app.py
```

### macOS or Linux

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python app.py
```

Open <http://127.0.0.1:5000> for the API. Run the frontend in a second terminal (Node.js 22 or later):

```bash
cd frontend
npm install
npm run dev
```

Open <http://localhost:5173> for the React interface. The command-line app uses `auto` market mode by default. For a fully offline run, set simulated mode:

```bash
# macOS/Linux
STOCK_MARKET_MODE=simulated python app.py
```

```powershell
# Windows PowerShell
$env:STOCK_MARKET_MODE = "simulated"
python app.py
```

The database file is created as `stock.db` on first run. Accounts are enabled by default; register at `/register` and then sign in. The first account claims existing pre-auth user data in that database. Price history and forecast backfill are shared, while watchlists, portfolios, alerts, and prediction logs are scoped to accounts.

## Data sources and freshness

| Source | What it provides | Notes |
|---|---|---|
| Yahoo Finance | Quotes/history and many fundamentals, earnings, dividend, and options datasets | No API key is required; data can be delayed or unavailable. Responses are cached locally. |
| NSE/BSE bhavcopy | Official exchange end-of-day prices | Imported independently from Yahoo; can be run manually or by the scheduler. |
| Simulated engine | Local prices for offline use and fallback | Treat these as generated values, not market prices. |
| Connected broker | Read-only quotes, account data, candles, and supported option data | Requires your own broker entitlement and credentials; availability depends on broker and endpoint limits. |

Use `GET /api/health` to check application health and the current real/simulated data coverage. The app can serve cached history while it refreshes data in the background.

## Upstox connection

Upstox is an optional, read-only bring-your-own-token connection. This integration does not place orders.

1. Create an app in [Upstox Developer Apps](https://upstox.com/developer/apps).
2. Configure the app's redirect URI, for example `http://127.0.0.1:5000/api/brokers/upstox/callback` for local development.
3. Set `STOCK_SECRET_KEY`, `UPSTOX_CLIENT_ID`, `UPSTOX_CLIENT_SECRET`, and `UPSTOX_REDIRECT_URI` in the server environment. Keep credentials out of source control.
4. Open **Settings → Upstox**, connect, and complete Upstox's login. You can also save a manually generated access token there.
5. Use **Test connection** to check the saved credentials. Reconnect when the access token expires.

The app encrypts saved broker credentials using a key derived from `STOCK_SECRET_KEY`; use a stable, strong secret and protect it. Disconnecting removes the locally stored encrypted token and stops the local stream, but does not revoke the token at Upstox. WebSocket streaming is process-local, so use one application worker when streaming.

The UI and API include supported broker quotes, candles, index option chains, profile/holdings/positions/orders, and market streaming. See the built-in API reference at `/api-docs` and the official [Upstox API documentation](https://upstox.com/developer/api-documentation/) for provider constraints. Yahoo and bhavcopy remain forecast inputs by default; adding broker observations to the model requires the project's documented accuracy experiment.

## Configuration

| Variable | Default | Purpose |
|---|---|---|
| `STOCK_MARKET_MODE` | `auto` in `python app.py`; `simulated` when imported as WSGI without an override | `simulated`, `auto`, or `real` data behavior |
| `STOCK_DB_PATH` | `stock.db` | SQLite database location |
| `STOCK_SECRET_KEY` | Development-only value | Flask session signing and broker credential encryption. Set a strong secret for deployment. |
| `STOCK_WORKER_THREADS` | `2` when live workers are enabled | Background job worker count |
| `STOCK_BACKUP_DIR` | `backups` | Backup destination |
| `UPSTOX_CLIENT_ID` | unset | Optional Upstox app client ID |
| `UPSTOX_CLIENT_SECRET` | unset | Optional Upstox app client secret |
| `UPSTOX_REDIRECT_URI` | inferred from request | Optional exact OAuth callback URL |

Additional settings are listed in [`.env.example`](.env.example) and [AGENTS.md](AGENTS.md). The current API surface is documented at `/api-docs`.

## Docker Compose

Docker Compose runs the production image with Gunicorn, a persistent named volume, and a health check. Set the required secret before starting:

```bash
export STOCK_SECRET_KEY="replace-with-a-long-random-secret"
docker compose up --build -d
```

On Windows PowerShell:

```powershell
$env:STOCK_SECRET_KEY = "replace-with-a-long-random-secret"
docker compose up --build -d
```

The service is available at <http://127.0.0.1:5000>. Compose stores the database and backups under `/data` in the `stock-data` volume. To stop the service while keeping its data, run `docker compose down`. Avoid deleting the volume unless you intend to remove the stored database and backups.

Back up the database before upgrades or restores:

```bash
docker compose exec stock-tracker python scripts/backup.py --db /data/stock.db --outdir /data/backups
```

## API and pages

The browser app is backed by a JSON API. The rendered reference is available at `/api-docs`, with the route inventory at `/api/docs.json`. Useful endpoints include:

| Endpoint | Purpose |
|---|---|
| `GET /api/health` | Health and market-data coverage |
| `GET /api/stocks` | Search and list symbols |
| `GET /api/stocks/<symbol>/history?range=1Y` | Historical prices |
| `GET /api/stocks/<symbol>/prediction?horizon=30` | Forecast details and indicators |
| `GET /api/predictions?market=&horizon=` | Forecast table data |
| `GET /api/screener?... ` | Screen symbols; supports CSV export |
| `GET /api/portfolio` | Current account holdings and P&L |
| `GET /api/portfolio/risk` | Portfolio risk analytics |
| `GET /api/prediction-accuracy?market=&horizon=` | Forecast scoring |
| `GET /api/stream` | Server-sent events for live updates |
| `GET /api/docs.json` | API route inventory |
| `GET /api-docs` | Rendered API documentation |

The web interface includes market, symbol, portfolio, predictions, screener, alerts, notifications, accuracy, digest, options, layouts, learning, and data-quality pages. The React frontend runs separately in development and forwards `/api/*` requests to Flask. See [frontend/README.md](frontend/README.md) and [docs/FRONTEND-ARCHITECTURE.md](docs/FRONTEND-ARCHITECTURE.md) for frontend details.

## Development and verification

Install the project dependencies with `python -m pip install -r requirements.txt`. For production serving, install `requirements-prod.txt` as well. Run the app with `python app.py`.

Run a focused test module and the offline smoke check:

```bash
python -m unittest tests.test_prediction
python scripts/smoke.py
```

The full test suite is available with `python -m unittest discover -s tests`. Some universe-wide suites take several minutes. See [AGENTS.md](AGENTS.md) for the fast CI gate, testing guidance, repository map, data and migration rules, and the required A/B process for model changes. See [CONTRIBUTING.md](CONTRIBUTING.md) for issue and pull request workflow, and [docs/ROADMAP-IMPROVEMENTS.md](docs/ROADMAP-IMPROVEMENTS.md) for planned work.

## Project structure

| Path | Responsibility |
|---|---|
| `backend/` | Canonical Flask app, domain services, persistence, providers, and API route blueprints |
| `app.py` | Stable WSGI and development entry point (`app:app`, `python app.py`) |
| Root `*.py` and `web/` | Compatibility shims for older imports during migration |
| `frontend/` | React, TypeScript, Vite, Tailwind, and shadcn/ui client |
| `templates/`, `static/` | Existing Flask pages, styles, JavaScript, and PWA files |
| `scripts/` | Smoke checks, backups, model experiments, and benchmarks |
| `tests/` | Python contract, API, and offline behavior test suites |

## Project rules

- Keep database migrations additive and idempotent.
- Never commit `stock.db`, `.env` files, backups, broker keys, or tokens.
- Model and calibration changes require an origins-matched A/B experiment and a recorded verdict before production behavior changes.
- Keep issue work scoped; follow the one issue, one pull request workflow.

Start with [AGENTS.md](AGENTS.md) before making code changes.
