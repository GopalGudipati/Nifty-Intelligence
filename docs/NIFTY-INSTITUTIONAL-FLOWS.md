# NIFTY Point-in-Time Official FII/DII Flows (#265)

## Summary
- `normalize_fii_dii_flow(...)`: Normalizes official NSE cash-market FII/DII EOD records (`INR_CRORE`, `NSE_CASH`, `provisional`/`revised`, explicit `published_ts` & `ingested_at`, immutable `revision_id`, `freshness_state="eod"`).
- `query_flows_as_of(...)`: Excludes any publication/revision with `published_ts > origin_ts` so backtests and live checks never peek at late revisions.
