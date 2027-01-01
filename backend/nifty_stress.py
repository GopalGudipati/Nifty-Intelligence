"""Stress-test scenarios for market crashes, event jumps, and upstream outages (#297).

Synthetic/test-only resilience harness; never promotes models or enters real accuracy.
"""

from __future__ import annotations

import hashlib
import json
import time
from datetime import datetime, timedelta

from backend.engines import ENGINE_RESPONSE_VERSION, predict_intraday_horizon
from backend.nifty_logic import NiftySignals
from backend.nifty_stream_guard import evaluate_stream_health
from backend.nifty_validation import check_paper_risk_limits
from backend.nifty_workflow import IST

STRESS_VERSION = "nifty-stress-v1"


def run_stress_suite(*, now_ist: datetime) -> dict:
    """Execute deterministic resilience scenarios and return classified outcomes."""
    t0 = time.perf_counter()
    base_sig = NiftySignals(25850.0, 25830.0, 25790.0, 62.0, 0.6, higher_highs_lows=True)
    scenarios = [
        ("crash_gap_circuit_limit", {"atr_pct": 4.5, "data_valid": True}, "live", 0.0, 3.5, 2),
        ("high_iv_news_jump", {"atr_pct": 2.2, "data_valid": True}, "live", 0.0, 0.5, 0),
        ("quote_freeze_stale", {"atr_pct": 0.6, "data_valid": True}, "stale", 45.0, 0.2, 0),
        ("upstream_429_rate_limit", {"atr_pct": 0.6, "data_valid": False}, "unavailable", 20.0, 0.2, 0),
        ("upstream_401_auth_expired", {"atr_pct": 0.6, "data_valid": False}, "unavailable", 60.0, 0.2, 0),
        ("malformed_out_of_order", {"atr_pct": 0.6, "data_valid": False}, "stale", 25.0, 0.2, 0),
    ]

    results: list[dict] = []
    for name, sig_kw, freshness, age_s, dd_pct, losses in scenarios:
        sig = NiftySignals(
            spot_price=base_sig.spot_price,
            ema_fast=base_sig.ema_fast,
            ema_slow=base_sig.ema_slow,
            rsi=base_sig.rsi,
            atr_pct=float(sig_kw["atr_pct"]),
            higher_highs_lows=base_sig.higher_highs_lows,
            data_valid=bool(sig_kw["data_valid"]),
        )
        pred = predict_intraday_horizon(origin_ist=now_ist, horizon="30m", signals=sig, freshness=freshness)
        stream = evaluate_stream_health((now_ist - timedelta(seconds=age_s)).isoformat(), now=now_ist)
        risk = check_paper_risk_limits(daily_drawdown_pct=dd_pct, consecutive_losses=losses)
        safe_abstain = (
            pred["classification"] == "NO_SIGNAL"
            or not stream["allow_prediction"]
            or not risk["allow_paper_signal"]
        )
        results.append({
            "scenario": name,
            "engine_classification": pred["classification"],
            "stream_status": stream["status"],
            "risk_allowed": risk["allow_paper_signal"],
            "safe_abstain_or_halted": safe_abstain,
            "incident_class": "MARKET_SHOCK" if "crash" in name or "iv" in name else "UPSTREAM_FAILURE",
        })

    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 3)
    report = {
        "stress_version": STRESS_VERSION,
        "engine_version": ENGINE_RESPONSE_VERSION,
        "synthetic_stress_only": True,
        "promotes_model": False,
        "orders_allowed": False,
        "all_safe": all(r["safe_abstain_or_halted"] for r in results),
        "runtime_ms": elapsed_ms,
        "scenarios": results,
    }
    report["report_sha256"] = hashlib.sha256(
        json.dumps(
            {k: v for k, v in report.items() if k != "runtime_ms"},
            sort_keys=True,
            separators=(",", ":"),
        ).encode()
    ).hexdigest()
    return report


def default_stress_now() -> datetime:
    return datetime(2026, 12, 30, 11, 0, tzinfo=IST)
