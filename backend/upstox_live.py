"""User-local V3 quote projection and sampled, non-authoritative candle windows."""

import math
import threading
from collections.abc import Callable
from datetime import UTC, datetime, time, timedelta
from typing import Any

from backend.brokerdata import BrokerAuthError, BrokerError, BrokerInputError, fetch_upstox_candles
from backend.db import Store
from backend.nifty_candles import IST, normalize_upstox_candles
from backend.nifty_feed import DEFAULT_MAX_STALE_SECONDS, NIFTY_SPOT_INSTRUMENT, validate_nifty_live_inputs
from backend.upstox_history import MAX_REQUESTS_PER_PAGE, history_key

SAMPLE_MINUTES = (5, 15)
MAX_WINDOWS_PER_INTERVAL = 6


def _ltpc(feed: object) -> dict:
    if not isinstance(feed, dict):
        return {}
    candidates = [feed]
    for name in ("firstLevelWithGreeks", "fullFeed"):
        value = feed.get(name)
        if isinstance(value, dict):
            candidates.append(value)
            for nested in ("marketFF", "indexFF"):
                if isinstance(value.get(nested), dict):
                    candidates.append(value[nested])
    for candidate in candidates:
        value = candidate.get("ltpc")
        if isinstance(value, dict):
            return value
    return {}


def _observation(key: str, feed: object, received: datetime) -> dict | None:
    tick = _ltpc(feed)
    price, stamp = tick.get("ltp"), tick.get("ltt")
    if isinstance(price, bool) or not isinstance(price, (int, float)):
        return None
    if isinstance(stamp, bool) or not isinstance(stamp, (str, int)):
        return None
    try:
        if not math.isfinite(price) or price <= 0:
            return None
        millis = int(stamp)
        if millis <= 0:
            return None
        source = datetime.fromtimestamp(millis / 1000, UTC)
    except (OverflowError, OSError, ValueError):
        return None
    if not 0 <= (received - source).total_seconds() <= DEFAULT_MAX_STALE_SECONDS:
        return None
    local = source.astimezone(IST)
    if local.weekday() >= 5 or not time(9, 15) <= local.time() < time(15, 30):
        return None
    return {
        "instrument": key, "price": float(price), "source": "upstox",
        "source_ts": source.isoformat(), "receive_ts": received.astimezone(UTC).isoformat(),
        "freshness_state": "live", "is_simulated": False,
    }


class LiveObservations:
    """Thread-safe, per-generation observations. No simulated or inferred volume."""

    def __init__(self, keys: list[str]) -> None:
        self.keys = tuple(keys)
        self._quotes: dict[str, dict] = {}
        self._windows: dict[tuple[str, int], dict[str, dict]] = {}
        self._lock = threading.Lock()
        self._generation = 0

    def reset(self) -> int:
        """Forget interrupted windows and quotes; require fresh data after reconnect."""
        with self._lock:
            self._generation += 1
            self._quotes.clear()
            self._windows.clear()
            return self._generation

    def ingest(self, payload: object, *, received: datetime, generation: int) -> int:
        if received.utcoffset() is None or not isinstance(payload, dict):
            return 0
        feeds = payload.get("feeds")
        if not isinstance(feeds, dict):
            return 0
        accepted = 0
        with self._lock:
            if generation != self._generation:
                return 0
            for key in self.keys:
                obs = _observation(key, feeds.get(key), received)
                if obs is None:
                    continue
                previous = self._quotes.get(key)
                if previous and obs["source_ts"] <= previous["source_ts"]:
                    # Repeated snapshots are not new trades, and delayed packets
                    # cannot rewrite the open/close of already observed windows.
                    continue
                self._quotes[key] = obs
                accepted += 1
                if key.startswith(("NSE_INDEX|", "NSE_EQ|")):
                    self._aggregate(key, obs)
        return accepted

    def _aggregate(self, key: str, obs: dict) -> None:
        local = datetime.fromisoformat(obs["source_ts"]).astimezone(IST)
        opened = datetime.combine(local.date(), time(9, 15), IST)
        for minutes in SAMPLE_MINUTES:
            duration = timedelta(minutes=minutes)
            start = opened + ((local - opened) // duration) * duration
            stamp = start.astimezone(UTC).isoformat()
            windows = self._windows.setdefault((key, minutes), {})
            price = obs["price"]
            row = windows.get(stamp)
            if row is None:
                windows[stamp] = {
                    "instrument_key": key, "interval": f"{minutes}minute", "date": stamp,
                    "candle_start": stamp, "candle_end": (start + duration).astimezone(UTC).isoformat(),
                    "open": price, "high": price, "low": price, "close": price,
                    "volume": None, "observations": 1,
                    "source": "upstox_ws_sample", "coverage_verified": False,
                    "needs_reconciliation": True,
                }
            else:
                row["high"] = max(row["high"], price)
                row["low"] = min(row["low"], price)
                row["close"] = price
                row["observations"] += 1
            while len(windows) > MAX_WINDOWS_PER_INTERVAL:
                del windows[min(windows)]

    def snapshot(self, *, now: datetime, connected: bool) -> dict:
        if now.utcoffset() is None:
            raise ValueError("now must include a timezone")
        local = now.astimezone(IST)
        in_session = local.weekday() < 5 and time(9, 15) <= local.time() < time(15, 30)
        with self._lock:
            quotes: dict[str, dict] = {}
            for key in self.keys:
                row = self._quotes.get(key)
                if row is None:
                    quotes[key] = {"instrument": key, "freshness_state": "unavailable"}
                    continue
                quote = dict(row)
                age = (now - datetime.fromisoformat(row["source_ts"])).total_seconds()
                quote["age_seconds"] = round(age, 3)
                if not connected or not in_session or not 0 <= age <= DEFAULT_MAX_STALE_SECONDS:
                    quote["freshness_state"] = "stale"
                quotes[key] = quote
            samples = [dict(row) for windows in self._windows.values() for row in windows.values()
                       if datetime.fromisoformat(row["candle_end"]) <= now]
        spot = quotes.get(NIFTY_SPOT_INSTRUMENT, {})
        # Individual option trades are not a verified synchronized options
        # chain. Fail closed until the underlying/chain timestamp contract exists.
        readiness = validate_nifty_live_inputs(spot, {}, now=now)
        readiness["reason"] = (
            "verified live NIFTY option-chain observation unavailable"
            if spot.get("freshness_state") == "live" else "fresh NIFTY spot observation unavailable"
        )
        return {
            "observations": quotes, "sampled_candles": samples,
            "market_data_stale": not quotes or any(q["freshness_state"] != "live" for q in quotes.values()),
            "nifty_readiness": readiness,
        }


def _expected_completed_windows(session: dict | None, interval: str, now: datetime) -> set[datetime]:
    """Only a current, server-verified normal session can define expected windows."""
    if not session or session.get("eligible") is not True or session.get("source") != "upstox":
        return set()
    try:
        start, end, checked = (datetime.fromisoformat(session[name]) for name in
                               ("start_ts", "end_ts", "checked_at"))
        local = now.astimezone(IST)
        if (any(ts.utcoffset() is None for ts in (start, end, checked))
                or not start <= checked <= now < end
                or now - checked > timedelta(seconds=DEFAULT_MAX_STALE_SECONDS)
                or session.get("session_date") != local.date().isoformat()
                or start.astimezone(IST) != datetime.combine(local.date(), time(9, 15), IST)
                or end.astimezone(IST) != datetime.combine(local.date(), time(15, 30), IST)
                or local.weekday() >= 5):
            return set()
    except (KeyError, TypeError, ValueError, OverflowError):
        return set()
    duration = timedelta(minutes=5 if interval == "5minute" else 15)
    expected = set()
    cursor = start
    while cursor + duration <= now and cursor + duration <= end:
        expected.add(cursor)
        cursor += duration
    return expected


def reconcile_session(
    store: Store, user_id: int, creds: dict, *, keys: object, subscribed: list[str],
    interval: str, samples: list[dict], now: datetime | None = None,
    verified_session: dict | None = None,
    transport: Callable[..., Any] | None = None,
) -> dict:
    """Explicit, bounded current-day REST reconciliation; sampled bars never stored."""
    if interval not in {"5minute", "15minute"}:
        raise BrokerInputError("upstox: reconciliation requires 5minute or 15minute")
    if not isinstance(keys, list) or not 1 <= len(keys) <= MAX_REQUESTS_PER_PAGE:
        raise BrokerInputError("upstox: reconcile 1 to 3 subscribed NSE instruments per call")
    instruments = [history_key(key) for key in keys]
    if len(set(instruments)) != len(instruments) or any(key not in subscribed for key in instruments):
        raise BrokerInputError("upstox: keys must be distinct subscribed instruments")
    token = creds.get("access_token")
    if not isinstance(token, str) or not token:
        raise BrokerAuthError("upstox: reconnect before reconciliation")
    reference = now or datetime.now(UTC)
    if reference.utcoffset() is None:
        raise ValueError("now must include a timezone")
    session = reference.astimezone(IST).date().isoformat()
    expected = _expected_completed_windows(verified_session, interval, reference)
    results: list[dict] = []
    error: str | None = None
    http_status = 200
    for key in instruments:
        try:
            raw = fetch_upstox_candles(
                key, interval=interval, access_token=token, intraday=True, transport=transport)
            data = normalize_upstox_candles(raw, key, interval, intraday=True, now=now)["data"]
            rows = data["candles"]
            for row in rows:
                if datetime.fromisoformat(row["candle_start"]).astimezone(IST).date().isoformat() != session:
                    raise BrokerError("upstox: session changed during reconciliation")
                if row["volume"] > 2**63 - 1:
                    raise BrokerError("upstox: candle volume exceeds storage range")
                row["session_date"] = session
            counts = store.save_upstox_history(user_id, key, interval, rows, data["received_at"])
        except BrokerAuthError:
            error, http_status = "upstox: reconnect before reconciliation", 401
            break
        except BrokerError as exc:
            error = str(exc)
            http_status = 429 if "rate limit" in error.lower() else 502
            break
        except ValueError:
            error, http_status = "conflicting historical candle; original cache retained", 409
            break
        index = {row["date"]: row for row in rows}
        checks = []
        for sample in samples:
            if sample["instrument_key"] != key or sample["interval"] != interval:
                continue
            official = index.get(sample["date"])
            if official is None:
                match = "unavailable"
            elif official["low"] <= sample["low"] <= sample["high"] <= official["high"]:
                match = "sample_within_provider_range"
            else:
                match = "sample_range_mismatch"
            checks.append({"date": sample["date"], "status": match})
        observed = {datetime.fromisoformat(row["candle_start"]) for row in rows}
        covered = bool(expected) and expected.issubset(observed) and all(
            check["status"] == "sample_within_provider_range" for check in checks
        )
        results.append({
            "instrument_key": key, "freshness_state": data["freshness_state"],
            "observed_candles": len(rows), "sample_checks": checks,
            "expected_completed_windows": len(expected), "coverage_verified": covered, **counts,
        })
    coverage = (not error and set(instruments) == set(subscribed)
                and len(results) == len(instruments) and all(row["coverage_verified"] for row in results))
    return {"status": "blocked" if error else "complete", "error": error,
            "http_status": http_status, "coverage_verified": coverage, "results": results,
            "session_date": session}


class BoundedReconnectController:
    """Application-controlled bounded WebSocket reconnect with generation guards."""

    def __init__(
        self,
        *,
        max_attempts: int = 5,
        base_delay_seconds: float = 2.0,
        max_delay_seconds: float = 60.0,
    ) -> None:
        self.max_attempts = max_attempts
        self.base_delay_seconds = base_delay_seconds
        self.max_delay_seconds = max_delay_seconds
        self._lock = threading.Lock()
        self._generation = 0
        self._attempts = 0
        self._cancelled = False

    def start_generation(self) -> int:
        """Start a fresh active generation (resets attempt counter)."""
        with self._lock:
            self._generation += 1
            self._attempts = 0
            self._cancelled = False
            return self._generation

    def cancel(self, reason: str = "cancelled") -> int:
        """Cancel pending reconnects on logout, expiry, credential deletion, or shutdown."""
        with self._lock:
            self._generation += 1
            self._cancelled = True
            return self._generation

    def next_delay(
        self,
        generation: int,
        *,
        http_status: int | None = None,
        jitter_seconds: float = 0.0,
    ) -> float | None:
        """Return bounded backoff delay in seconds, or None if reconnect must stop."""
        with self._lock:
            if self._cancelled or generation != self._generation:
                return None
            if http_status in (401, 403):
                self._cancelled = True
                return None
            if self._attempts >= self.max_attempts:
                return None
            delay = min(
                self.max_delay_seconds,
                self.base_delay_seconds * (2 ** self._attempts),
            )
            if http_status == 429:
                delay = min(self.max_delay_seconds, max(delay, 15.0))
            self._attempts += 1
            return round(min(self.max_delay_seconds, delay + max(0.0, min(jitter_seconds, 2.0))), 3)


def reconnect_http_status(error: object) -> int | None:
    """Use explicit HTTP status metadata, never infer auth from error text."""
    for name in ("status", "status_code"):
        value = getattr(error, name, None)
        if type(value) is int and value in (401, 403, 429):
            return value
    return None


def reconciliation_update(
    result: dict, *, interval: str, now: datetime, previous: dict | None = None,
    previous_session: str | None = None,
) -> dict:
    """Both intervals must prove coverage in the same exchange session and generation."""
    session = now.astimezone(IST).date().isoformat()
    verified = (result.get("http_status") == 200 and result.get("coverage_verified") is True
                and result.get("session_date") == session)
    coverage = {**(previous or {})} if previous_session == session else {}
    coverage[interval] = verified
    return {
        "coverage_by_interval": coverage,
        "coverage_session": session,
        "reconcile_pending": not all(coverage.get(item) is True for item in ("5minute", "15minute")),
        "last_reconcile": {
            "at": now.isoformat(), "interval": interval, "status": result.get("status"),
            "coverage_verified": verified, "session_date": session,
        },
    }
