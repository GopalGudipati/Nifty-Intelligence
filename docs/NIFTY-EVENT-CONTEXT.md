# NIFTY Official Economic Calendar & Announcement Context (#266)

## Candidate public authority sources
- [RBI MPC overview and schedule](https://www.rbi.org.in/Scripts/FS_Overview.aspx?fn=2752): Indian monetary policy.
- [Federal Reserve meeting calendars and statements](https://www.federalreserve.gov/monetarypolicy/fomccalendars.htm): US policy; retain offset-aware timestamps, including timezone/DST changes.
- [MoSPI advance release calendar](https://www.mospi.gov.in/uploads/documents/releaseCalender/1774849665042-ADVANCE_RELEASE_CALENDAR_2026_27_FINAL.pdf), [BLS CPI schedule](https://www.bls.gov/schedule/news_release/cpi.htm) and [BEA release schedule](https://www.bea.gov/news/schedule): domestic and US CPI/GDP context.
- [NSE corporate announcements](https://www.nseindia.com/companies-listing/corporate-filings-announcements): company and sector context, not a price feed.

These are source locations, not reviewed authorization or evidence of historic release availability. Confirm permitted collection/use with the authority. Capture original permitted document/hash and actual availability timestamp separately; do not backfill a calendar date as a publication/ingestion time. Date-only schedules without verified time, unrecognized sources and outages stay unavailable. Do not infer sentiment or fabricate event times.

## Point-in-time contract
- `normalize_official_event(...)` accepts a source-namespaced event ID, category, entity, sector, positive integer revision and explicit timezone-aware `available_at` for every immutable version. Normalize time to UTC, require recognized authority metadata, reject invalid actual values and publication after availability. Scheduled timestamps are mandatory for scheduled economic releases; an already published unscheduled exchange disclosure need not invent a scheduled time.
- A schedule-only version is separate from a subsequently published or rescheduled version. Never fill actual data into an older revision. `query_events_as_of(...)` discards unavailable versions, deduplicates exact versions, rejects conflicting immutable revisions and selects latest known revision by source/event at origin. `UPCOMING`, `WINDOW_ACTIVE`, and `RELEASED` are descriptive timing states, not buy/sell signals or certainty about the outcome. Actual publication/value is absent until known.
- Source authenticity is explicitly unverified and production ineligible. No DB migration: store future permitted records append-only keyed by source/event/revision alongside original hash, actual receipt/availability, entity/sector and publication/effective timestamps; retention must follow source permissions and cover the evaluated research window. On outage, retain previous known schedule versions and flag missing current releases, never invent a revision.

## Verification / remaining acceptance
Offline fixtures cover rescheduling, versions received after origin, late actual results, duplicate/conflicting revisions, UTC offset handling, source ID collision, unscheduled disclosures and malformed records. Actual authorized artifacts, immutable storage/integration, source-outage handling and reviewed samples remain outstanding. Revert the scoped commit to roll back; no model change.
