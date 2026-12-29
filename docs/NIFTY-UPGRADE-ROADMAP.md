# NIFTY Intelligence — Upstox-only upgrade roadmap

Status: planned, not a declaration of implemented features or prediction accuracy. Based on main `306a83f` (29 Dec 2026). Master tracker: [#231](https://github.com/GopalGudipati/Stock-Market-Prediction/issues/231). The original [v1.0 roadmap](NIFTY-INTELLIGENCE-ROADMAP.md) remains the historical implementation record.

## Objective and scope

Personal research and paper-only decision support for NIFTY 50 (with BANKNIFTY and options context). Keep the existing Flask + React/TypeScript/shadcn architecture and compatibility entry points; do not expand the market universe or automate orders. Upstox is the only market-price/broker API. Official NSE, RBI, Fed and statistics-agency publications are separate context sources, not fallback quote providers. Use only permitted data and verify actual account entitlement before collecting or storing data. If inputs are missing, show unavailable or NO_SIGNAL instead of inventing data.

## Audit of existing main

| Existing capability | Upgrade needed |
| --- | --- |
| `backend/brokerdata.py` V3 candle adapter and SDK-backed V3 stream | Wire into cache and market runtime; resilience, completed bars, quotas, token lifecycle |
| `backend/realdata.py` daily PriceCache; bulk daily/intraday fetchers return empty maps | Timeframe-aware, authenticated ingestion of real NIFTY and constituent data |
| `backend/data_provenance.py` / `backend/nifty_feed.py` | Apply source, freshness, age and alignment gates consistently to candidate inputs |
| `backend/fundamentals.py` caches and option analytics; several retired-source fetchers | Real Upstox derivative snapshots, versioned official context, explicit missingness |
| `backend/nifty_logic.py` experimental regime/scoring; `backend/nifty_workflow.py` immutable intraday snapshots | Extend/reuse; separately test pre-market and next-close candidates without replacing existing workflow |
| `backend/nifty_evaluation.py` ledger; `scripts/ab_nifty_intraday.py`, `scripts/ab_nifty_calibration.py` synthetic REJECT harnesses | Real held-out walk-forward experiments, calibration, drift, uncertainty and coverage |
| Nifty, Predictions, Accuracy React pages | Typed, source-aware, engine-specific display and honest accuracy reporting |
| Current CI | Add four dedicated NIFTY suites to required gate without weakening other tests |

## Execution order

| Phase | Issue | Prerequisite | Exit gate |
| --- | --- | --- | --- |
| 1 | [#232 — Upstox data and freshness](https://github.com/GopalGudipati/Stock-Market-Prediction/issues/232) | Main baseline | Required CI + verified live candles, timestamps, failure handling |
| 2 | [#233 — Intelligence and feature store](https://github.com/GopalGudipati/Stock-Market-Prediction/issues/233) | #232 | Versioned point-in-time feature data, coverage and finance examples |
| 3 | [#234 — Regime and feature selection](https://github.com/GopalGudipati/Stock-Market-Prediction/issues/234) | #233 | Candidate regimes and fold-safe feature ablation; no leakage |
| 4 | [#235 — Three specialized engines](https://github.com/GopalGudipati/Stock-Market-Prediction/issues/235) | #234 | Experimental engine contracts, immutable snapshots, fixture tests |
| 5 | [#236 — Walk-forward calibration and risk](https://github.com/GopalGudipati/Stock-Market-Prediction/issues/236) | #235; protocol pre-registered before experiments | Genuine out-of-sample A/B, SHIP/REJECT per engine, monitoring |
| 6 | [#237 — Dashboard and UX](https://github.com/GopalGudipati/Stock-Market-Prediction/issues/237) | #236 | Typed UI and status, baseline comparisons, build and review |
| 7 | [#179 — 20-session live paper audit](https://github.com/GopalGudipati/Stock-Market-Prediction/issues/179) | #232–#237 | 20+ eligible sessions, immutable live forecasts, final joint verdict and reviewed promotion |

## Implementation contracts

### Data and features

- Use Historical Candle V3 for daily/weekly and 5m/15m history, Intraday Candle V3 for the current day (minutes/hours/days, not weekly), Market Data Feed V3 for streaming. Chunk within documented history and plan quotas; use controlled reconnection/backfill, not high-frequency HTTP polling. Test auth expiry, disconnect, duplicate and out-of-order messages, gaps, malformed data and 429 responses with fixtures.
- Use instrument keys, point-in-time membership/free-float weights, market calendar and completed IST session bars; store UTC timestamps and timeframes. Preserve existing daily rows; additive migrations only. Distinguish observed vs available vs ingested timestamps and revisions. Live spot/option inputs must be no older than 15s and aligned within 10s; use session-aware EOD/historical semantics. Preserve existing lowercase API freshness enum; UI may render uppercase labels.
- Technical indicators: EMA 9/20/50/200, RSI, MACD, VWAP, ATR, Bollinger Bands. Do not invent NIFTY index volume: identify a supported proxy or mark volume-based metrics unavailable. Derivatives: expiry/strike-aware OI, OI changes, PCR, IV, Greeks, futures basis, all with source/units/coverage. Breadth, sector contributions (approximate, with weight/residual coverage), India VIX and realized volatility. Track membership changes and corporate actions. Official FII/DII is EOD context only, with provisional/revised values and available_at; announcements/calendar events distinguish scheduled, published and revised data.
- Regimes: trending up/down, sideways, high volatility, low liquidity, event-driven and uncertain. Define precedence/missingness; fit and select features only on training data, validate per engine and regime. Reserve final held-out test; no hindsight weights, fabricated unavailable history or filling missing indicators with misleading zeroes.

### Engine output and evaluation

| Engine | Target | Required safeguards |
| --- | --- | --- |
| A: Pre-market gap | Gap up/down/flat vs prior official close, opening range | Fixed pre-open cutoff and flat threshold; unavailable overnight signals cause abstention where required |
| B: Intraday | 15/30/60-minute same-session direction and range | Completed bars only; volatility-scaled intervals, session end constraint |
| C: Next-session close | Next trading session direction, return and candidate 80% interval | Fixed origin cutoff; holiday calendar; interval calibration required |

All outputs carry engine/model version, origin/target, probability semantics, freshness, source, supporting/contradicting evidence, invalidation or unavailable reason, and NO_SIGNAL details. Validate probability normalization and bounds. Unvalidated probabilities/intervals must be labelled experimental; no hardcoded point ranges or implied guarantee. Never overwrite snapshots; outcomes and monitoring events remain separate; simulated records cannot count as real accuracy.

Register time splits, overlapping-label embargo, minimum samples/coverage, baselines, model metrics and decision thresholds before testing. Compare models on identical chronological origins using Brier score, log loss, reliability, interval coverage **and width**, direction/return accuracy, coverage/abstentions, regime/horizon breakdown and uncertainty. Report paper strategy costs/slippage separately. A synthetic or REJECT result cannot change production parameters. Real SHIP permits shadow testing, not immediate production promotion. At least 20 consecutive eligible market sessions with every forecast/abstention/outage and actual outcome; extend when evidence is insufficient. Jointly review results and rollback path before any reviewed promotion.

### UX and gates

Use existing Nifty, Predictions and Accuracy pages. Display source, data age, regime, horizon, forecast time/target, probability status, interval, reasoning, invalidation and NO_SIGNAL. Label stale/unavailable/simulated data, missing metrics and uncalibrated engines. Display sample counts, real-vs-simulated separation, abstention rates and baseline/model metrics by engine/version, with responsive and accessible loading/error/empty states.

For each branch follow [AGENTS.md](../AGENTS.md). Check targeted offline tests, `ruff check .`, `mypy`, authoritative fast coverage command and threshold from `.github/workflows/tests.yml`, `python scripts/smoke.py`, and `npm.cmd run build` (Windows; `npm run build` elsewhere) from `frontend/` for UI changes. NIFTY-specific suites: `tests.test_nifty_feed`, `tests.test_nifty_logic`, `tests.test_nifty_workflow`, `tests.test_nifty_evaluation`. Phase 1 must add these to CI. Existing tests remain enabled. Live account checks are separate read-only verification, never in CI; no secrets in logs or commits. Use one scoped issue per branch/PR, split phases into linked smaller issues as necessary; maintainer review and green CI before merge. Report exact results, not intended passes.

## Responsibilities

- Sarath (finance/product): thresholds and target definitions, hand-worked market examples, outcome and regime review, realistic interpretation.
- Gopal (engineering): integrations, cache/schema, availability, code, tests, API contracts and dashboard.
- Joint: pre-register evaluations, review SHIP/REJECT and live evidence, approve scope or release. No new features until core gates are satisfied.

## Official API references

- [Historical Candle V3](https://upstox.com/developer/api-documentation/v3/get-historical-candle-data/)
- [Intraday Candle V3](https://upstox.com/developer/api-documentation/v3/get-intra-day-candle-data/)
- [Market Data Feed V3](https://upstox.com/developer/api-documentation/v3/get-market-data-feed/)
- [Rate limits](https://upstox.com/developer/api-documentation/rate-limiting/)
- [API usage policy](https://upstox.com/developer/api-documentation/api-usage-policy/)

Provider support and historical availability vary by entitlement, instrument and timeframe; the plan does not assert complete history or successful authenticated live ingestion.
