"""Unified versioned point-in-time NIFTY feature store and coverage report."""

from __future__ import annotations

import hashlib
import json
import math
from dataclasses import asdict, dataclass
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

from backend.brokerdata import BrokerInputError
from backend.db import Store
from backend.nifty_derivatives import read_derivatives
from backend.nifty_features import technical_snapshot_from_cache

FEATURE_STORE_VERSION = "nifty-feature-store-v1"
DATA_RIGHTS_LIMITATIONS = (
    "Private Upstox session-bound market data and research-only Phase 2 modules; "
    "no redistribution, no simulated/stale data in production eligibility, no order execution."
)
ALLOWED_HORIZONS = ("1d", "5d", "20d", "intraday")
_SECRET_KEYS = frozenset({"user_id", "token", "access_token", "api_key", "api_secret", "client_secret", "account_id"})


class FeatureStoreError(BrokerInputError):
    """Raised when feature store inputs violate point-in-time or contract rules."""


@dataclass(frozen=True)
class FeatureRecord:
    """Immutable typed point-in-time feature record."""

    origin: str
    horizon: str
    instrument: str
    expiry: str
    version: str
    feature: str
    value: float | None
    unit: str
    source_ts: str | None
    available_at: str | None
    received_at: str | None
    missing_reason: str | None
    eligibility: str
    input_digest: str


def _ts(value: object, *, label: str) -> datetime:
    if not isinstance(value, str):
        raise FeatureStoreError(f"feature_store: {label} must be ISO-8601 string with timezone")
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError as exc:
        raise FeatureStoreError(f"feature_store: invalid {label}") from exc
    if parsed.utcoffset() is None:
        raise FeatureStoreError(f"feature_store: {label} must include timezone")
    return parsed.astimezone(UTC)


def _digest(payload: object) -> str:
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
    return hashlib.sha256(encoded).hexdigest()


def _finite_or_none(value: object) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)) and math.isfinite(float(value)):
        return float(value)
    return None


def _check_observation(obs: dict, origin_dt: datetime, max_age_seconds: int | None) -> tuple[bool, str | None]:
    if obs.get("is_simulated") or str(obs.get("source", "")).lower() == "simulated":
        return False, "simulated_data_rejected"
    avail_raw = obs.get("available_at")
    recv_raw = obs.get("received_at") or avail_raw
    if not avail_raw:
        return False, "missing_availability_timestamp"
    avail_dt = _ts(avail_raw, label="available_at")
    recv_dt = _ts(recv_raw, label="received_at")
    if avail_dt > origin_dt or recv_dt > origin_dt:
        return False, "not_available_at_origin"
    if obs.get("source_ts"):
        src_dt = _ts(obs["source_ts"], label="source_ts")
        if src_dt > avail_dt or src_dt > origin_dt:
            return False, "source_ts_after_availability"
    if max_age_seconds is not None and (origin_dt - avail_dt).total_seconds() > max_age_seconds:
        return False, "stale_outside_validity_window"
    return True, None


def _record(
    *,
    origin: str,
    horizon: str,
    instrument: str,
    expiry: str,
    feature: str,
    value: float | None,
    unit: str,
    source_ts: str | None,
    available_at: str | None,
    received_at: str | None,
    missing_reason: str | None,
    eligibility: str,
    source_payload: object,
) -> FeatureRecord:
    return FeatureRecord(
        origin=origin,
        horizon=horizon,
        instrument=instrument,
        expiry=expiry,
        version=FEATURE_STORE_VERSION,
        feature=feature,
        value=value,
        unit=unit,
        source_ts=source_ts,
        available_at=available_at,
        received_at=received_at,
        missing_reason=missing_reason,
        eligibility=eligibility,
        input_digest=_digest(source_payload),
    )


def build_point_in_time_features(
    *,
    origin: str,
    horizon: str,
    instrument: str,
    expiry: str = "NONE",
    technical_snapshot: dict | None = None,
    derivatives_snapshot: dict | None = None,
    module_observations: dict[str, list[dict]] | None = None,
    max_age_seconds: int | None = 86400,
) -> list[FeatureRecord]:
    """Join Phase 2 technical, derivatives, and module observations strictly as-of origin."""
    if horizon not in ALLOWED_HORIZONS:
        raise FeatureStoreError("feature_store: unsupported horizon")
    origin_dt = _ts(origin, label="origin")
    origin_iso = origin_dt.isoformat()
    records: list[FeatureRecord] = []

    if technical_snapshot is not None:
        tech_avail = technical_snapshot.get("available_at")
        tech_source = technical_snapshot.get("latest_candle_close")
        tech_ok = technical_snapshot.get("status") != "blocked" and tech_avail is not None
        if tech_avail is not None and _ts(tech_avail, label="technical.available_at") > origin_dt:
            tech_ok = False
        for fname, fmeta in sorted((technical_snapshot.get("features") or {}).items()):
            val = _finite_or_none(fmeta.get("value")) if tech_ok else None
            reason = None if val is not None else (fmeta.get("reason") or "technical_unavailable")
            elig = "research_only" if val is not None else "blocked"
            records.append(_record(
                origin=origin_iso, horizon=horizon, instrument=instrument, expiry=expiry,
                feature=f"tech.{fname}", value=val, unit=str(fmeta.get("unit") or "unknown"),
                source_ts=tech_source, available_at=tech_avail, received_at=tech_avail,
                missing_reason=reason, eligibility=elig,
                source_payload={"input_sha256": technical_snapshot.get("input_sha256"), "feature": fname},
            ))

    if derivatives_snapshot is not None:
        snap = derivatives_snapshot.get("snapshot") if "snapshot" in derivatives_snapshot else derivatives_snapshot
        if isinstance(snap, dict):
            avail = snap.get("available_at")
            recv = snap.get("receive_ts") or avail
            snap_expiry = str(snap.get("expiry") or expiry)
            valid, reason = _check_observation(
                {"available_at": avail, "received_at": recv, "source_ts": snap.get("source_ts"),
                 "source": "upstox_derivatives"},
                origin_dt, max_age_seconds,
            )
            chain = snap.get("chain") or {}
            basis = snap.get("futures_basis") or {}
            metrics = {
                "deriv.pcr_oi": (_finite_or_none(chain.get("pcr")), "ratio"),
                "deriv.atm_iv": (_finite_or_none(chain.get("atm_iv")), "percent"),
                "deriv.futures_basis_pts": (_finite_or_none(basis.get("basis_points")), "points"),
            }
            for fname, (val, unit) in sorted(metrics.items()):
                use_val = val if valid and snap_expiry == expiry else None
                use_reason = None if use_val is not None else (
                    "expiry_mismatch" if snap_expiry != expiry else (reason or "metric_unavailable")
                )
                records.append(_record(
                    origin=origin_iso, horizon=horizon, instrument=instrument, expiry=expiry,
                    feature=fname, value=use_val, unit=unit, source_ts=snap.get("source_ts"),
                    available_at=avail, received_at=recv, missing_reason=use_reason,
                    eligibility="research_only" if use_val is not None else "blocked",
                    source_payload={"snapshot_id": snap.get("snapshot_id"), "feature": fname},
                ))

    for mod_name, rows in sorted((module_observations or {}).items()):
        by_feature: dict[str, list[dict]] = {}
        for row in rows:
            fname = str(row.get("feature") or "")
            if not fname:
                raise FeatureStoreError(f"feature_store: missing feature name in {mod_name}")
            by_feature.setdefault(fname, []).append(row)
        for fname, candidates in sorted(by_feature.items()):
            eligible_rows: list[tuple[datetime, dict]] = []
            last_reason = "not_available_at_origin"
            for row in candidates:
                ok, reason = _check_observation(row, origin_dt, max_age_seconds)
                if ok:
                    eligible_rows.append((_ts(row["available_at"], label="available_at"), row))
                elif reason:
                    last_reason = reason
            if eligible_rows:
                eligible_rows.sort(key=lambda item: (item[0], str(item[1].get("received_at") or "")))
                if len(eligible_rows) > 1 and eligible_rows[-1][0] == eligible_rows[-2][0]:
                    last_val = _finite_or_none(eligible_rows[-1][1].get("value"))
                    prev_val = _finite_or_none(eligible_rows[-2][1].get("value"))
                    if last_val != prev_val:
                        raise FeatureStoreError(f"feature_store: duplicate conflicting observation for {mod_name}.{fname}")
                chosen = eligible_rows[-1][1]
                val = _finite_or_none(chosen.get("value"))
                records.append(_record(
                    origin=origin_iso, horizon=horizon, instrument=instrument, expiry=expiry,
                    feature=f"{mod_name}.{fname}", value=val, unit=str(chosen.get("unit") or "unknown"),
                    source_ts=chosen.get("source_ts"), available_at=chosen.get("available_at"),
                    received_at=chosen.get("received_at") or chosen.get("available_at"),
                    missing_reason=None if val is not None else "nonfinite_or_null_value",
                    eligibility="research_only" if val is not None else "blocked",
                    source_payload={**chosen, "value": val} if val is None else chosen,
                ))
            else:
                sample = candidates[0]
                records.append(_record(
                    origin=origin_iso, horizon=horizon, instrument=instrument, expiry=expiry,
                    feature=f"{mod_name}.{fname}", value=None, unit=str(sample.get("unit") or "unknown"),
                    source_ts=None, available_at=None, received_at=None,
                    missing_reason=last_reason, eligibility="blocked",
                    source_payload={"module": mod_name, "feature": fname, "reason": last_reason},
                ))

    return sorted(records, key=lambda rec: rec.feature)


def join_store_features_for_origin(
    store: Store,
    user_id: int,
    *,
    origin: str,
    horizon: str,
    instrument: str,
    interval: str,
    from_date: str,
    to_date: str,
    expiry: str = "NONE",
    module_observations: dict[str, list[dict]] | None = None,
    now: datetime | None = None,
) -> list[FeatureRecord]:
    """Read technical + derivatives caches for user_id, join modules as-of origin, and persist."""
    tech = technical_snapshot_from_cache(store, user_id, instrument, interval, from_date, to_date, origin, now=now)
    deriv = read_derivatives(store, user_id, expiry, origin, now=now) if expiry != "NONE" else None
    records = build_point_in_time_features(
        origin=origin,
        horizon=horizon,
        instrument=instrument,
        expiry=expiry,
        technical_snapshot=tech,
        derivatives_snapshot=deriv,
        module_observations=module_observations,
    )
    store.save_nifty_feature_records(user_id, [asdict(rec) for rec in records])
    return records


def capture_current_research_features(
    store: Store, user_id: int, *, horizon: str, interval: str, expiry: str = "NONE",
    now: datetime | None = None,
) -> dict:
    """Persist a prospective private cache snapshot with the server's actual origin.

    Not a live observation, a verified evaluation row, or a forecast. Operators
    must populate the authorized cache separately; missing inputs are retained.
    """
    if horizon not in ALLOWED_HORIZONS:
        raise FeatureStoreError("feature_store: unsupported horizon")
    allowed = ("5minute", "15minute") if horizon == "intraday" else ("day",)
    if interval not in allowed:
        raise FeatureStoreError("feature_store: unsupported interval for horizon")
    reference = now or datetime.now(UTC)
    if reference.utcoffset() is None:
        raise FeatureStoreError("feature_store: capture clock must include timezone")
    today = reference.astimezone(ZoneInfo("Asia/Kolkata")).date()
    if expiry != "NONE":
        try:
            expiry_date = date.fromisoformat(expiry)
        except (TypeError, ValueError) as exc:
            raise FeatureStoreError("feature_store: expiry must be YYYY-MM-DD") from exc
        if expiry_date.isoformat() != expiry or expiry_date < today:
            raise FeatureStoreError("feature_store: expiry must be a current or future canonical date")
    # Inclusive windows remain within the existing bounded cache adapter.
    days = 28 if horizon == "intraday" else 364
    origin = reference.astimezone(UTC).isoformat()
    records = join_store_features_for_origin(
        store, user_id, origin=origin, horizon=horizon,
        instrument="NSE_INDEX|Nifty 50", interval=interval,
        from_date=(today - timedelta(days=days - 1)).isoformat(),
        to_date=today.isoformat(), expiry=expiry, now=reference,
    )
    available = sum(rec.value is not None for rec in records)
    return {
        "origin": origin, "horizon": horizon, "interval": interval,
        "status": "research_only" if available else "unavailable",
        "records": len(records), "available": available, "missing": len(records) - available,
        "is_evaluation_evidence": False, "is_live_evidence": False,
        "orders_allowed": False, "classification": "NO_SIGNAL",
        "complete_feature_bundle_verified": False,
        "limitations": ["research_cache_only", "official_context_and_verified_derivative_bundle_not_proven"],
    }


def build_coverage_report(records: list[FeatureRecord]) -> dict:
    """Summarize deterministic coverage per date, horizon, and feature."""
    total = len(records)
    available = sum(1 for rec in records if rec.value is not None)
    by_horizon: dict[str, dict[str, int]] = {}
    by_date: dict[str, dict[str, int]] = {}
    by_feature: dict[str, dict[str, int]] = {}
    for rec in records:
        day = rec.origin[:10]
        for bucket, key in ((by_horizon, rec.horizon), (by_date, day), (by_feature, rec.feature)):
            entry = bucket.setdefault(key, {"total": 0, "available": 0, "missing": 0})
            entry["total"] += 1
            if rec.value is not None:
                entry["available"] += 1
            else:
                entry["missing"] += 1
    return {
        "feature_store_version": FEATURE_STORE_VERSION,
        "total_records": total,
        "available_records": available,
        "coverage_ratio": round(available / total, 6) if total else 0.0,
        "by_date": dict(sorted(by_date.items())),
        "by_horizon": dict(sorted(by_horizon.items())),
        "by_feature": dict(sorted(by_feature.items())),
    }


def export_research_dataset(records: list[FeatureRecord]) -> dict:
    """Produce deterministic research export with lineage, coverage, and no private IDs."""
    rows = []
    source_hashes = sorted({rec.input_digest for rec in records})
    for rec in sorted(records, key=lambda r: (r.origin, r.horizon, r.instrument, r.expiry, r.feature)):
        row = {k: v for k, v in asdict(rec).items() if k not in _SECRET_KEYS}
        rows.append(row)
    payload = {
        "feature_store_version": FEATURE_STORE_VERSION,
        "data_rights_limitations": DATA_RIGHTS_LIMITATIONS,
        "source_hashes": source_hashes,
        "coverage_report": build_coverage_report(records),
        "records": rows,
    }
    payload["dataset_sha256"] = _digest(payload)
    return payload
