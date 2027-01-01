# Lightweight Charts integration (#327)

Related to #327. This is a research-only rendering preview.

- The Apache-2.0 dependency and attribution are retained.
- Classic remains the default; opt into "Pro Chart (preview)" on /nifty.
- The adapter accepts strictly valid dated bars, rejects missing/inconsistent OHLC and duplicate timestamps, does not synthesize volume, and refreshes overlays on full data replacement (including corrections, truncation and empty data).
- Candle, line, area and bar rendering, crosshair, responsive sizing and cleanup are available; baseline is implemented in the adapter. Chart history retains its existing source labeling.
- No live candle, drawing, layout, replay or timeframe parity claim. Review the offline browser regression and main CI before changing the default.
