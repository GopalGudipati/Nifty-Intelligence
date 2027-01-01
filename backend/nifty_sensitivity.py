"""Model confidence sensitivity and forecast stability diagnostics (#294)."""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime

from backend.engines import ENGINE_RESPONSE_VERSION, predict_intraday_horizon
from backend.nifty_logic import NiftySignals

STABILITY_VERSION = "nifty-stability-v1"


def evaluate_forecast_stability(
    *,
    origin_ist: datetime,
    horizon: str,
    base_signals: NiftySignals,
    perturbations: list[dict],
    max_flip_rate: float = 0.25,
    max_prob_drift: float = 0.20,
) -> dict:
    """Measure direction flip rate, probability/interval drift, and NO_SIGNAL transitions."""
    base = predict_intraday_horizon(origin_ist=origin_ist, horizon=horizon, signals=base_signals)
    base_cls = base["classification"]
    base_probs = base["probabilities"] or {}
    base_width = (
        (base["range"]["high"] - base["range"]["low"])
        if base["range"]["low"] is not None and base["range"]["high"] is not None
        else 0.0
    )

    flips = 0
    no_signal_transitions = 0
    max_p_drift = 0.0
    max_i_drift = 0.0
    scenario_results: list[dict] = []

    for sc in perturbations:
        sig = replace(base_signals, **sc.get("signal_overrides", {}))
        sc_origin = sc.get("origin_ist", origin_ist)
        sc_freshness = sc.get("freshness", "live")
        res = predict_intraday_horizon(
            origin_ist=sc_origin, horizon=horizon, signals=sig, freshness=sc_freshness
        )
        cls = res["classification"]
        if cls != base_cls:
            if cls == "NO_SIGNAL" or base_cls == "NO_SIGNAL":
                no_signal_transitions += 1
            elif not sc.get("expected_reversal", False):
                flips += 1

        probs = res["probabilities"] or {}
        if cls != "NO_SIGNAL" and base_cls != "NO_SIGNAL" and base_probs and probs and not sc.get("expected_reversal", False):
            drift = max(abs(probs.get(k, 0.0) - base_probs.get(k, 0.0)) for k in ("BULLISH", "BEARISH", "SIDEWAYS"))
            max_p_drift = max(max_p_drift, drift)

        if res["range"]["low"] is not None and res["range"]["high"] is not None and base_width > 0:
            width = res["range"]["high"] - res["range"]["low"]
            max_i_drift = max(max_i_drift, abs(width - base_width))

        scenario_results.append({
            "name": sc.get("name", "scenario"),
            "classification": cls,
            "expected_reversal": bool(sc.get("expected_reversal", False)),
        })

    n = max(1, len(perturbations))
    flip_rate = round(flips / n, 4)
    unstable = flip_rate > max_flip_rate or max_p_drift > max_prob_drift
    return {
        "stability_version": STABILITY_VERSION,
        "engine_version": ENGINE_RESPONSE_VERSION,
        "horizon": horizon,
        "base_classification": base_cls,
        "scenario_count": len(perturbations),
        "flip_rate": flip_rate,
        "max_prob_drift": round(max_p_drift, 4),
        "max_interval_drift_pts": round(max_i_drift, 2),
        "no_signal_transitions": no_signal_transitions,
        "instability_flag": unstable,
        "scenarios": scenario_results,
    }
