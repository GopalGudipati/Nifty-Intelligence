"""Model experiment registry and champion-challenger promotion gate (#298)."""

from __future__ import annotations

import hashlib
import json

from backend.brokerdata import BrokerInputError
from backend.db import Store
from backend.nifty_validation import ValidationInputError, evaluate_walkforward_ab

REGISTRY_VERSION = "nifty-registry-v2"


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
    """Persist an unverified numerical comparison, never a real SHIP verdict."""
    if tuned_on_final_test:
        raise RegistryError("registry: challenger tuned on final test is disqualified")
    champ_origins = [r.get("origin") for r in champion_records]
    chall_origins = [r.get("origin") for r in challenger_records]
    if champ_origins != chall_origins:
        raise RegistryError("registry: champion and challenger must share identical origins")

    try:
        comparison = evaluate_walkforward_ab(
            engine="champion_challenger", version=challenger_version, horizon="unspecified",
            baseline_records=champion_records, candidate_records=challenger_records,
            min_samples=min_samples,
        )
    except ValidationInputError as exc:
        raise RegistryError(str(exc)) from exc

    manifest = {
        "registry_version": REGISTRY_VERSION,
        "experiment_id": experiment_id,
        "champion_version": champion_version,
        "challenger_version": challenger_version,
        "feature_version": feature_version,
        "dataset_version": dataset_version,
        "cutoff_ts": cutoff_ts,
        "embargo_steps": embargo_steps,
        "matched_origins": comparison["matched_origins"],
        "matched_evaluated_origins": comparison["matched_evaluated_origins"],
        "decision": comparison["decision"],
        "reason": comparison["reason"],
        "metric_gate": comparison["metric_gate"],
        "metric_gate_reason": comparison["metric_gate_reason"],
        "comparison_sha256": comparison["evidence_sha256"],
        "is_evaluation_evidence": False,
        "shadow_authorized": False,
        "production_promoted": False,
        "requires_separate_pr_and_joint_signoff": True,
        "champion_metrics": comparison["baseline"],
        "challenger_metrics": comparison["candidate"],
    }
    manifest["evidence_sha256"] = hashlib.sha256(
        json.dumps(manifest, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()
    if store is not None:
        store.save_nifty_experiment(manifest)
    return manifest
