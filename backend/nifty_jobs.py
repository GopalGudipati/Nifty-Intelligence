"""Background job helpers for automated NIFTY expiry evaluation (#205)."""

import sqlite3
from collections.abc import Callable
from datetime import datetime, timedelta

from backend.nifty_evaluation import evaluate_prediction_outcome
from backend.nifty_workflow import IST, MODEL_VERSION


def evaluate_due_predictions(
    db_path: str,
    price_fetcher: Callable[[str, str], float | None],
    *,
    now_ist: datetime | None = None,
) -> dict:
    """Evaluate all pending NIFTY snapshots whose eval_ts <= now_ist."""
    ref_now = (now_ist or datetime.now(IST)).astimezone(IST)
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    try:
        due = conn.execute(
            """
            SELECT s.id, s.instrument, s.eval_ts
            FROM nifty_prediction_snapshots s
            LEFT JOIN nifty_prediction_outcomes o ON o.snapshot_id = s.id
            WHERE o.snapshot_id IS NULL
              AND s.classification != 'NO_SIGNAL'
            """
        ).fetchall()
    finally:
        conn.close()

    evaluated = 0
    unevaluable = 0
    for row in due:
        eval_dt = datetime.fromisoformat(row["eval_ts"])
        if eval_dt > ref_now:
            continue
        actual_price = price_fetcher(row["instrument"], row["eval_ts"])
        out = evaluate_prediction_outcome(
            db_path,
            snapshot_id=row["id"],
            eval_ts=row["eval_ts"],
            actual_price=actual_price,
        )
        if out["outcome_status"] == "UNEVALUABLE":
            unevaluable += 1
        else:
            evaluated += 1

    return {"evaluated": evaluated, "unevaluable": unevaluable}


def generate_post_market_health_report(
    db_path: str,
    *,
    ist_date: str,
    user_id: int | None = None,
    now_ist: datetime | None = None,
    is_holiday: bool = False,
    schedule_after_hm: tuple[int, int] = (15, 35),
    reconnect_incidents: int = 0,
    latency_p95_ms: float | None = None,
) -> dict:
    """Consolidate post-market digest, outcomes, eligibility, and health metrics."""
    ref_now = (now_ist or datetime.now(IST)).astimezone(IST)
    target_day = datetime.fromisoformat(f"{ist_date}T00:00:00+05:30").date()
    if is_holiday or target_day.weekday() >= 5:
        return {
            "report_version": "nifty-daily-health-v1",
            "ist_date": ist_date,
            "status": "NO_REPORT_NON_TRADING_DAY",
            "research_only": True,
            "sample_limitations": "Weekend or official NSE holiday; no fake report generated.",
        }

    cutoff = ref_now.replace(
        year=target_day.year, month=target_day.month, day=target_day.day,
        hour=schedule_after_hm[0], minute=schedule_after_hm[1], second=0, microsecond=0,
    )
    if ref_now < cutoff:
        return {
            "report_version": "nifty-daily-health-v1",
            "ist_date": ist_date,
            "status": "PENDING_POST_CLOSE",
            "research_only": True,
            "scheduled_after": cutoff.isoformat(),
        }

    # Legacy snapshots have no owner and cannot appear in any tenant report.
    # SQLite timestamps may have different UTC offsets, so select a bounded date
    # window, then compare the timezone-normalized IST date.
    rows = []
    if isinstance(user_id, int) and not isinstance(user_id, bool) and user_id >= 0:
        conn = sqlite3.connect(db_path)
        conn.row_factory = sqlite3.Row
        try:
            candidates = conn.execute(
                "SELECT classification, source, origin_ts FROM nifty_engine_forecasts "
                "WHERE user_id = ? AND origin_ts >= ? AND origin_ts < ?",
                (user_id, (target_day - timedelta(days=1)).isoformat(),
                 (target_day + timedelta(days=2)).isoformat()),
            ).fetchall()
        finally:
            conn.close()
        for row in candidates:
            try:
                origin = datetime.fromisoformat(row["origin_ts"])
                if origin.utcoffset() is not None and origin.astimezone(IST).date() == target_day and origin <= ref_now:
                    rows.append(row)
            except (TypeError, ValueError, OverflowError):
                continue

    no_signal = sum(1 for r in rows if r["classification"] == "NO_SIGNAL")
    # A source label is not a verified origin/outcome pair. Until the live
    # provenance and evaluation contract is connected, no record counts as real.
    real_count = 0
    sim_count = sum(1 for r in rows if str(r["source"] or "").lower() == "simulated")
    replay_count = sum(1 for r in rows if str(r["source"] or "").lower() == "replay")
    unverified_count = len(rows) - sim_count - replay_count
    digest = {
        "ist_date": ist_date,
        "total_requests": len(rows),
        "correct_directional": None,
        "incorrect_directional": None,
        "avg_mfe_pts": None,
        "avg_mae_pts": None,
        "accuracy_status": "BLOCKED_UNVERIFIED_PROVENANCE",
    }

    return {
        "report_version": "nifty-daily-health-v2",
        "ist_date": ist_date,
        "status": "READY" if rows else "UNAVAILABLE",
        "research_only": True,
        "model_version": MODEL_VERSION,
        "digest": digest,
        "counts": {
            "total_snapshots": len(rows),
            "no_signal": no_signal,
            "real": real_count,
            "simulated": sim_count,
            "replay": replay_count,
            "unverified": unverified_count,
        },
        "health": {
            "live_data_eligible": False,
            "reconnect_incidents": int(reconnect_incidents),
            "latency_p95_ms": latency_p95_ms,
        },
        "sample_limitations": "Live provenance and matched outcomes are unverified; no accuracy or promotion claim.",
    }


def register_nifty_daily_report_job(job_queue, db_path: str) -> None:
    """Register idempotent post-market daily health report handler on JobQueue."""
    def _handler(payload: dict, progress, owner_id: int) -> dict:
        progress(1, 2)
        res = generate_post_market_health_report(
            db_path,
            ist_date=str(payload["ist_date"]),
            user_id=owner_id,
            is_holiday=bool(payload.get("is_holiday", False)),
            reconnect_incidents=int(payload.get("reconnect_incidents", 0)),
            latency_p95_ms=payload.get("latency_p95_ms"),
        )
        progress(2, 2)
        return res

    job_queue.register("nifty_daily_health_report", _handler, pass_owner=True)

