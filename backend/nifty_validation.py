"""Walk-forward validation, Brier calibration, and paper risk controls (#236)."""


def compute_walkforward_metrics(records: list[dict]) -> dict:
    """Compute directional accuracy, interval coverage, and Brier score."""
    total = len(records)
    if total == 0:
        return {
            "total": 0,
            "directional_accuracy": 0.0,
            "range_coverage": 0.0,
            "brier_score": 0.0,
        }

    dir_hits = 0
    range_hits = 0
    brier_sum = 0.0
    for r in records:
        pred_up = bool(r["pred_up"])
        actual_up = bool(r["actual_up"])
        if pred_up == actual_up:
            dir_hits += 1
        if r.get("in_range"):
            range_hits += 1
        p = float(r["prob_up"])
        y = 1.0 if actual_up else 0.0
        brier_sum += (p - y) ** 2

    return {
        "total": total,
        "directional_accuracy": round(dir_hits / total, 4),
        "range_coverage": round(range_hits / total, 4),
        "brier_score": round(brier_sum / total, 4),
    }


def check_paper_risk_limits(
    *,
    daily_drawdown_pct: float,
    consecutive_losses: int,
    max_daily_drawdown_pct: float = 2.0,
    max_consecutive_losses: int = 3,
) -> dict:
    """Enforce read-only / paper-trading circuit-breaker risk controls."""
    halted = (
        daily_drawdown_pct >= max_daily_drawdown_pct
        or consecutive_losses >= max_consecutive_losses
    )
    reason = "OK"
    if daily_drawdown_pct >= max_daily_drawdown_pct:
        reason = f"daily drawdown {daily_drawdown_pct:.2f}% >= {max_daily_drawdown_pct:.2f}%"
    elif consecutive_losses >= max_consecutive_losses:
        reason = f"consecutive losses {consecutive_losses} >= {max_consecutive_losses}"
    return {"allow_paper_signal": not halted, "reason": reason}
