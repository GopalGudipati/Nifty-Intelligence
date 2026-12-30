"""Leakage-safe feature selection and training-window-only normalization (#234)."""

from dataclasses import dataclass


class LeakageError(ValueError):
    """Raised when a feature row violates origin timestamp cutoff."""


@dataclass(frozen=True)
class FittedFeatureSelector:
    feature_names: tuple[str, ...]
    means: dict[str, float]
    stds: dict[str, float]
    train_cutoff_ts: str
    seed: int = 42


def fit_feature_selector(
    train_rows: list[dict],
    feature_names: list[str],
    *,
    train_cutoff_ts: str,
    min_coverage: float = 0.8,
    seed: int = 42,
) -> FittedFeatureSelector:
    """Fit mean/std and coverage filter strictly on train rows <= train_cutoff_ts."""
    if not train_rows:
        raise ValueError("train_rows must not be empty")

    for row in train_rows:
        ts = row.get("ts", "")
        if ts > train_cutoff_ts:
            raise LeakageError(f"future row ts={ts!r} exceeds train_cutoff_ts={train_cutoff_ts!r}")

    kept: list[str] = []
    means: dict[str, float] = {}
    stds: dict[str, float] = {}
    n = len(train_rows)

    for name in feature_names:
        vals = [float(r[name]) for r in train_rows if r.get(name) is not None]
        coverage = len(vals) / n
        if coverage < min_coverage or not vals:
            continue
        mu = sum(vals) / len(vals)
        var = sum((v - mu) ** 2 for v in vals) / len(vals)
        sd = var ** 0.5
        if sd == 0.0:
            continue
        kept.append(name)
        means[name] = round(mu, 6)
        stds[name] = round(sd, 6)

    return FittedFeatureSelector(
        feature_names=tuple(kept),
        means=means,
        stds=stds,
        train_cutoff_ts=train_cutoff_ts,
        seed=seed,
    )


def transform_features(
    row: dict,
    selector: FittedFeatureSelector,
    *,
    eval_cutoff_ts: str,
) -> dict[str, float | None]:
    """Transform a single point-in-time row using training-fitted parameters only."""
    ts = row.get("ts", "")
    if ts > eval_cutoff_ts:
        raise LeakageError(f"row ts={ts!r} exceeds eval_cutoff_ts={eval_cutoff_ts!r}")

    out: dict[str, float | None] = {}
    for name in selector.feature_names:
        raw = row.get(name)
        if raw is None:
            out[name] = None
        else:
            out[name] = round((float(raw) - selector.means[name]) / selector.stds[name], 6)
    return out
