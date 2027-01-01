"""Model experiment registry and champion-challenger promotion gate (#298)."""

from __future__ import annotations

import hashlib
import json

from backend.brokerdata import BrokerInputError
from backend.db import Store
from backend.nifty_validation import compute_walkforward_metrics

REGISTRY_VERSION = "nifty-registry-v1"


class RegistryError(BrokerInputError):
    """Raised when experiment registration violates origin matching or split rules."""


def register_champion_challenger_experiment(
    *,
    experiment_id: str,
    champion_version: str,
    challenger_version: str,
    feature_version: str,
    dataset_version: str,
    cutoff_ts: str,
    embargo_steps: int,
    champion_records: list[dict],
    challenger_records: list[dict],
    min_samples: int = 40,
    tuned_on_final_test: bool = False,
    store: Store | None = None,
) -> dict:
    """Compare champion vs challenger at identical origins; never auto-promotes."""
    if tuned_on_final_test:
        raise RegistryError("registry: challenger tuned on final test is disqualified")
    champ_origins = [r.get("origin") for r in champion_records]
    chall_origins = [r.get("origin") for r in challenger_records]
    if champ_origins != chall_origins:
        raise RegistryError("registry: champion and challenger must share identical origins")

    champ_m = compute_walkforward_metrics(champion_records)
    chall_m = compute_walkforward_metrics(challenger_records)
    n = len(challenger_records)
    if n < min_samples or not champion_records:
        decision = "BLOCKED"
        reason = f"insufficient matched origins ({n} < {min_samples})"
    else:
        delta_dir = (chall_m["directional_accuracy"] - champ_m["directional_accuracy"]) * 100.0
        brier_ok = chall_m["brier_score"] <= champ_m["brier_score"]
        cov_ok = chall_m["range_coverage"] >= 0.75
        if delta_dir >= 2.0 and brier_ok and cov_ok:
            decision = "SHIP"
            reason = f"challenger wins (+{delta_dir:.2f} pts, non-worse Brier); shadow-only pending PR"
        else:
            decision = "REJECT"
            reason = f"challenger below gate (delta={delta_dir:.2f} pts)"

    manifest = {
        "registry_version": REGISTRY_VERSION,
        "experiment_id": experiment_id,
        "champion_version": champion_version,
        "challenger_version": challenger_version,
        "feature_version": feature_version,
        "dataset_version": dataset_version,
        "cutoff_ts": cutoff_ts,
        "embargo_steps": embargo_steps,
        "matched_origins": n,
        "decision": decision,
        "reason": reason,
        "production_promoted": False,
        "requires_separate_pr_and_joint_signoff": True,
        "champion_metrics": champ_m,
        "challenger_metrics": chall_m,
    }
    manifest["evidence_sha256"] = hashlib.sha256(
        json.dumps(manifest, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()
    if store is not None:
        store.save_nifty_experiment(manifest)
    return manifest
