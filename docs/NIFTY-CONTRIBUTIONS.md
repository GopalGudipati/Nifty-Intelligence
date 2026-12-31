# Phase 2C1 — NIFTY weighted daily attribution

NIFTY 50 uses free-float market-capitalization weighting. The official
[NIFTY index page](https://www.niftyindices.com/indices/equity/broad-based-indices/nifty--50)
and [factsheet](https://www.niftyindices.com/Factsheet/ind_nifty50.pdf)
describe the methodology; the factsheet only lists top constituent weights.
Do not fill missing weights with equal weights, guess them from a factsheet,
or assume today's basket applied to another date.

This first slice is a local read-only EOD research calculator, **not** an
official replication, production model, live feed, or trading signal.
It accepts an authorized, operator-normalized all-50 NSE Indices weight
artifact with exact columns:

    ISIN Code,Weight (%),Sector

Use prior session closing weights in percent (not fraction or lot counts) and
the official sector classification. Provide the actual date, availability
timestamp and official source URL; the URL is validated but not downloaded or
authenticated. The normalized artifact SHA-256 and universe SHA-256 identify
the inputs, not the original official file. Preserve the original licensed
artifact separately. A complete dated source is not bundled. Weight totals
must fall within 0.25 percentage points of 100 (50 weights rounded to two
decimal places); no renormalization. Take weight availability before the
target session opens, and use the same-day universe known by the origin.

Run from the repository root with an existing private SQLite cache and a
same-day report produced by `python -m scripts.nifty_universe`:

```text
python -m scripts.nifty_contributions --db stock.db --user-id 7 --universe universe.json --weights weights.csv --previous-session YYYY-MM-DD --session YYYY-MM-DD --weights-as-of YYYY-MM-DD --weights-available-at ISO_TIME_WITH_ZONE --source-url HTTPS_OFFICIAL_SOURCE --origin ISO_TIME_WITH_ZONE --output contributions.json
```

The previous session must be supplied explicitly (at most 14 days earlier).
It is not inferred from weekdays or missing cache rows. The report only accepts
two observed completed daily bars for NIFTY (exact prior/target session), with
first receipt no later than the target-session EOD as-of origin; each equity
has the same requirement. A missing entire session, special session, holiday
or corporate action cannot be proven from cache alone. No calendar or
corporate-action verification claim is made.

For constituent i, approximate points = prior NIFTY close × weight percentage
/ 100 × (current stock close / prior stock close − 1). Sector points sum the
observed member contributions. No missing stock is zero-filled. Partial
contribution and observed weight/count are reported separately; full total and
index residual (actual index points minus estimated points) are null unless
all 50 pairs are usable. Advancing, declining, unchanged and missing counts sum
to 50; per-equity current-session volume preserves provider units. Receipt and
close timestamps for every accepted input are included. No index volume is
used. Return code 0 means full research coverage, 1 means blocked or partial,
2 means invalid input or storage failure. Output is exclusive-create.

No predictions are promoted. Actual weight-source access, calendar and
corporate-action validation, intraday aligned contribution, India VIX and
realized volatility, institutional flows/events and feature-store joins remain
separate work. Phase 1 live acceptance and Phase 5 real-data validation still
gate production use.
