# Lightweight Charts Integration (`#327`)

Related to #327.

## Summary
- Installed `lightweight-charts` (Apache-2.0) in `frontend/package.json` with attribution in `frontend/NOTICE`.
- Added typed React adapter `frontend/src/components/charts/LightweightPriceChart.tsx` supporting `candles`, `line`, `area`, `bar`, `baseline`, volume histogram, incremental `.update()`, overlay lines, crosshair hover, and `ResizeObserver` + `chart.remove()` cleanup.
- Wired a `"Pro Chart" / "Classic"` renderer switch in `frontend/src/pages/Nifty.tsx`, keeping `PriceChart.tsx` intact for instant rollback.
