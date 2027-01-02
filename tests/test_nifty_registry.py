"""Offline tests for model experiment registry and champion-challenger gate (#298)."""

import tempfile
import unittest
from pathlib import Path

from backend.db import Store
from backend.nifty_registry import RegistryError, register_champion_challenger_experiment


class TestNiftyRegistry(unittest.TestCase):
    def test_champion_challenger_blocked_ship_reject_and_persistence(self):
        champ = [{"origin": f"2026-01-{i:02d}", "pred_up": True, "actual_up": (i % 2 == 0), "in_range": True, "prob_up": 0.55} for i in range(1, 41)]
        chall = [{"origin": f"2026-01-{i:02d}", "pred_up": (i % 2 == 0), "actual_up": (i % 2 == 0), "in_range": True, "prob_up": 0.75 if i % 2 == 0 else 0.25} for i in range(1, 41)]

        blocked = register_champion_challenger_experiment(
            experiment_id="exp-blocked", champion_version="v1", challenger_version="v2",
            feature_version="f1", dataset_version="d1", cutoff_ts="2026-02-01T00:00:00Z",
            embargo_steps=1, champion_records=champ[:10], challenger_records=chall[:10], min_samples=40,
        )
        self.assertEqual(blocked["decision"], "BLOCKED")
        self.assertFalse(blocked["production_promoted"])

        with tempfile.TemporaryDirectory() as tmp:
            store = Store(str(Path(tmp) / "reg.db"))
            ship = register_champion_challenger_experiment(
                experiment_id="exp-ship", champion_version="v1", challenger_version="v2",
                feature_version="f1", dataset_version="d1", cutoff_ts="2026-02-01T00:00:00Z",
                embargo_steps=1, champion_records=champ, challenger_records=chall, min_samples=40, store=store,
            )
            self.assertEqual(ship["decision"], "BLOCKED")
            self.assertEqual(ship["metric_gate"], "PASS")
            self.assertFalse(ship["is_evaluation_evidence"])
            self.assertFalse(ship["shadow_authorized"])
            self.assertFalse(ship["production_promoted"])
            self.assertEqual(store.load_nifty_experiment("exp-ship"), ship)
            self.assertFalse(store.save_nifty_experiment(ship))
            with self.assertRaises(ValueError):
                store.save_nifty_experiment({**ship, "decision": "REJECT"})
            self.assertEqual(store.load_nifty_experiment("exp-ship"), ship)

        abstained = [{"origin": f"origin-{i}", "abstained": True} for i in range(40)]
        unavailable = register_champion_challenger_experiment(
            experiment_id="exp-unavailable", champion_version="v1", challenger_version="v2",
            feature_version="f1", dataset_version="d1", cutoff_ts="2026-02-01T00:00:00Z",
            embargo_steps=1, champion_records=abstained, challenger_records=abstained,
        )
        self.assertEqual(unavailable["decision"], "BLOCKED")
        self.assertEqual(unavailable["metric_gate"], "BLOCKED")
        self.assertEqual(unavailable["matched_evaluated_origins"], 0)

        with self.assertRaises(RegistryError):
            register_champion_challenger_experiment(
                experiment_id="exp-leak", champion_version="v1", challenger_version="v2",
                feature_version="f1", dataset_version="d1", cutoff_ts="2026-02-01T00:00:00Z",
                embargo_steps=1, champion_records=champ, challenger_records=chall, tuned_on_final_test=True,
            )
