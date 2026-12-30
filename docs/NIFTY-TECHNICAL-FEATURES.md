# Phase 2A — Point-in-time technical research features

Issue #250, part of #233. Phase 1 acceptance (#232) remains open. This candidate is intentionally independent of the recovery PR for #245 and is not a live model or persistent production feature store.

`backend/nifty_features.py` builds one latest-known feature snapshot from the per-user Upstox completed-candle cache. It supports `day`, `week`, `5minute` and `15minute`. The version `nifty-technicals-v1` defines:

| Indicator | Convention |
| --- | --- |
| EMA 9/20/50/200 | Existing `compute_ema`, SMA seed, alpha 2/(period+1), four-decimal output |
| RSI 14 | Existing Wilder `compute_rsi`, two decimals, completely flat input explicitly neutral 50 in this candidate |
| MACD 12/26/9 | Existing EMA outputs (rounded to four decimals), fast minus slow, nine-period EMA signal and histogram |
| ATR 14 / ATR % | First true range high-low, subsequent max of high-low and gaps to previous close, arithmetic seed and Wilder smoothing, percent of latest close |
| Bollinger 20/2 | Mean and population standard deviation of 20 closes, +/- two deviations |
| Session VWAP | Intraday EQ only: sum of candle typical price (H+L+C)/3 multiplied by volume, divided by total provider-reported volume, reset by IST session. This is an OHLCV approximation, not trade-level VWAP. |

No NIFTY index VWAP is invented. For equity VWAP, missing session-open prefix, gaps or zero volume cause unavailable output. All features are null on an internal intraday gap or empty known input; insufficient warmup is explicit. There is no calendar-based inference of missing entire sessions, special sessions or corporate-action/adjustment history. General technical values are computed over observed bars only; reference calendar completeness, current market freshness and production eligibility explicitly remain unverified. Latest candle close and available_at show the actual observed cutoff rather than labeling historical values live.

A bar qualifies only when its normalized close AND first local cache receipt are no later than the timezone-aware decision origin. Daily bars close at 15:30 IST, weekly bars conservatively at next Monday 00:00 IST, and intraday bars at aligned interval end. Duplicate eligible identities, invalid OHLCV, mismatched dates and impossible receipt ordering are rejected. No later price or receipt enters the feature input. Cache receipt is NOT original historical publication time: backfilled data acquired after a historical origin will correctly be unavailable for that origin. Do not manufacture earlier receipt times. Output includes feature version, per-feature unit/nullable value/reason, instrument, interval, origin, latest close, latest first receipt, source, bar count and deterministic SHA256 digest of the eligible ordered bars. This is a research snapshot for later feature-store integration, not evidence of actual market coverage, source authority or a correct directional signal.

## Local operator CLI

Run from repository root with the existing local SQLite history cache and your own account ID. Example dates are arbitrary; choose a range and origin after your actual cache receipts:

```powershell
python -m scripts.nifty_features --db stock.db --user-id 0 --instrument-key "NSE_INDEX|Nifty 50" --interval day --from 2025-01-01 --to 2026-12-28 --origin 2026-12-29T12:00:00+05:30 --output C:\data\nifty-technical-snapshot.json
```

User 0 is the local auth-disabled legacy account only. No remote access, provider requests, migrations or writes to the cache; SQLite opens in read-only mode. Output is exclusive (will not overwrite). The backend reader protocol also accepts the existing Store for future authenticated integration. Bounded per-key reads: 28 calendar days for intraday, 730 for daily, 1820 for weekly (Monday–Sunday range); at most 10,000 rows. Current day may be queried for completed/reconciled cache bars only. Exit 0 for research snapshot, 1 on blocked feature input, 2 for validation/error. Some features may be unavailable during warmup; inspect per-feature reasons before using. Store reports locally, not in Git.

## Remaining Phase 2 work

Persistent versioned feature joins, official point-in-time membership/weights, derivative timestamps/liquidity, breadth and volatility, institutional flows/events, corporate actions, exchange-calendar coverage, live validation and production integration after Phase 1 exit gate. No model parameters changed, no A/B promotion, no trade or broker action.
