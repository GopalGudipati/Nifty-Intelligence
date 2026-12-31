# NIFTY Official Economic Calendar & Announcement Context (#266)

## Summary
- `normalize_official_event(...)`: Validates timezone-aware `scheduled_ts`, `category` (`RBI_MPC`, `FOMC`, `CPI_GDP`, `NSE_ANNOUNCEMENT`), `entity`, `source`, and optional `actual_published_ts`.
- `query_events_as_of(..., origin_ts=...)`: Deduplicates revisions by `event_id`, tags `UPCOMING` / `WINDOW_ACTIVE` / `RELEASED`, and strips `actual_value` if `actual_published_ts > origin_ts`.
