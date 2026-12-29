# Phase 1E — NIFTY 50 universe and history coverage

Issue #247 (part of #232). Builds on merged #242. No schema changes, model promotion, provider credential access, automated downloads or production cache changes.

## Obtain the two source artifacts

1. Download **Index Constituent** from [NSE Indices — NIFTY 50](https://www.niftyindices.com/indices/equity/broad-based-indices/nifty--50). Retain the original CSV, a record of the snapshot date, and the actual time when it became available to you. Do not infer effective dates from an undated current constituent list.
2. Download the matching day's NSE beginning-of-day instrument master from [Upstox Instruments documentation](https://upstox.com/developer/api-documentation/instruments/) ([NSE JSON.gz](https://assets.upstox.com/market-quote/instruments/exchange/NSE.json.gz)). Archive that original artifact and its availability record. Do not pair today's master with an older constituent file.
3. Do not commit the downloaded files or generated reports to Git. They are local research inputs; keep them outside the repository or in an ignored local directory. No user token is needed.

The source files were not accessible in the implementation environment. The fixtures are synthetic and are not an actual membership list. Dates and receipt time are operator attestations, not independently verified publication metadata. The tool records source locations and SHA-256 file digests, validates formatting, identities, uniqueness, dates and matching keys, but cannot authenticate source content. Effective-date/availability archives must be verified before model/backtest use. No free-float weights are guessed.

## Run from the repository root

Example dates below are placeholders for the actual dated files, not a claim about current composition. PowerShell example (one line):

```powershell
python -m scripts.nifty_universe --constituents C:\data\ind_nifty50list.csv --master C:\data\NSE.json.gz --snapshot-date 2026-12-29 --master-date 2026-12-29 --available-at 2026-12-29T09:00:00+05:30 --output C:\data\nifty-universe-2026-12-29.json
```

Exactly 50 distinct EQ constituent symbols/ISINs, valid ISIN checksums, a unique matching NSE EQ instrument with matching symbol and ISIN, canonical key, and unique NIFTY index row are required. Malformed, wrong series, conflicting keys, ambiguous or missing matches block the manifest. Gzip expansion and CSV/JSON bytes are bounded. Only a complete map emits 51 keys (NIFTY index then mapped constituents). `source_authenticity_verified`, `weights_verified`, `live_coverage_verified`, and `production_eligible` stay false. `--origin` optionally checks that the snapshot date equals the decision's IST date and both artifacts were available by the decision; it does not certify historical membership, and the list is not carried forward/backward. The script exits 1 on incomplete mapping, 2 on input/error; output path is exclusive and cannot overwrite the original report.

## Use the complete manifest with existing authenticated APIs

After verifying the provenance of the source files, copy `universe.instrument_keys` to the history backfill `POST /api/brokers/upstox/candles/backfill` (51 keys, one interval, inclusive completed prior-date range, offset 0). Resume with returned next_offset; existing quota-bounded pages fetch no more than 3 chunks. Use day, week, 5minute and 15minute separately. Do not feed a partial map into production. The same keys can be passed as `symbols` to the Upstox stream start route subject to account entitlement/subscription limits; no automatic subscription is made.

Optional local SQLite diagnostic (append these arguments to the mapping command with a new output path):

```powershell
--db stock.db --user-id 0 --interval 5minute --from 2026-12-01 --to 2026-12-28
```

Use the correct local cache account ID; 0 is only the auth-disabled legacy local user. This operator-only CLI is not a remote endpoint. It opens the existing SQLite file in read-only mode, within one consistent read transaction; it does not run Store migrations or connect to the broker. Backend `history_coverage` also accepts the existing Store reader for future authenticated integration. It compares exact candle identities for each instrument with observed NIFTY cached candles, reports missing/extra counts, up to 10 example keys, and absent reference. Each diagnostic is bounded to one existing history chunk (28 days for 5m/15m, 364 days for daily/weekly). Exit 1 when requested coverage is incomplete/misaligned. An empty reference cannot pass; even complete alignment is not coverage verified against official market sessions. Historical dates outside the snapshot date are an exploratory current-basket coverage check, not point-in-time membership or a backtest approval.

Remaining: actual source artifact capture and authorized data entitlement verification, point-in-time effective-date membership and free-float weights from official dated archives, exchange-calendar coverage, automated acquisition, and integration into a production feature store. This phase supplies reproducible input mapping and diagnostics, not a claim that all 51 instruments have live or historical data.
