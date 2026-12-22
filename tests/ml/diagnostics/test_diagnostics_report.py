"""Exercise the reporting and local tracking boundary without installed weights."""

import json
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from contextlib import closing
from pathlib import Path


class ReportTest(unittest.TestCase):
    def test_aggregate_only_compatible_validation_run(self):
        # Keep MLflow SQLite connection pools inside a short-lived process on Windows.
        program = """
import sys
from pathlib import Path
from unittest.mock import patch
from ml.diagnostics.__main__ import run
from ml.diagnostics.experiment import evaluate
from ml.research.fixture import FixtureEncoder

def offline(split, device, cache):
    return evaluate(split, device, cache, lambda _: FixtureEncoder())

with (patch('torch.cuda.is_available', return_value=False),
      patch('ml.diagnostics.__main__.initialize', return_value=None),
      patch('ml.diagnostics.__main__.evaluate', offline)):
    run('synthetic', Path(sys.argv[1]))
"""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            subprocess.run([sys.executable, "-c", program, tmp], check=True,
                           cwd=Path(__file__).resolve().parents[3], stdout=subprocess.PIPE)
            path, = (root / "synthetic").glob("*/benchmark_report.json")
            data = json.loads(path.read_text(encoding="utf-8"))
            rid = data["run_id"]
            self.assertEqual(data["schema_version"], "1.0")
            self.assertEqual(data["protocol_id"], "phase_2_3b_v1")
            self.assertEqual(data["reference_model"], "als_tuned")
            self.assertEqual(data["evaluation_split"], "validation")
            self.assertEqual(data["evaluation_mode"], "full_catalog")
            self.assertEqual(data["data_mode"], "synthetic")
            self.assertNotIn("test", data["split"])
            self.assertEqual(len(data["results"]), 95)
            # Only a scalar denominator at popularity_groups.<model>.<stratum>.targets
            # is allowed. Every other target field, including any user-level list, fails.
            def check_keys(value, path=()):
                if isinstance(value, list):
                    for child in value:
                        check_keys(child, path + ("[]",))
                if not isinstance(value, dict):
                    return
                for key, child in value.items():
                    self.assertNotIn(key, {"user", "userId", "support", "blocked", "item_key"})
                    if key == "targets":
                        self.assertEqual(len(path), 3)
                        self.assertEqual(path[0], "popularity_groups")
                        self.assertIn(path[2], ("head", "middle", "tail"))
                        self.assertIs(type(child), int)
                        self.assertGreaterEqual(child, 0)
                    check_keys(child, path + (key,))

            check_keys(data)
            self.assertEqual(path.read_bytes(), (
                root / "artifacts" / rid / "artifacts" / path.name).read_bytes())
            with closing(sqlite3.connect(root / "tracking.db")) as db:
                self.assertEqual(db.execute("SELECT status FROM runs WHERE run_uuid=?",
                                            (rid,)).fetchone(), ("FINISHED",))
                logged = {(k, b): v for k, b, v in db.execute(
                    "SELECT key,step,value FROM metrics WHERE run_uuid=?", (rid,))}
            for row in data["results"]:
                for depth in (50, 100, 200):
                    for metric in ("recall_at_", "hit_rate_at_", "oracle_ndcg_at_10_from_"):
                        key = metric + str(depth)
                        self.assertEqual(row[key], logged[row["model"] + "." + key,
                                                          row["feedback_budget"]])
                    gap = row[f"oracle_ndcg_at_10_from_{depth}"] - row["ndcg_at_10"]
                    self.assertAlmostEqual(row[f"ranking_gap_from_{depth}"], gap)
