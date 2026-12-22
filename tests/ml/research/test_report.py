"""End-to-end reporting smoke test with no network or pretrained weights."""

import json
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from contextlib import closing
from pathlib import Path


class ReportTest(unittest.TestCase):
    def test_validation_only_report_and_mlflow(self):
        # Separate process releases Windows SQLite handles before directory cleanup.
        program = """
import sys
from unittest.mock import patch
from pathlib import Path
from ml.research.__main__ import run
from ml.research.fixture import FixtureEncoder
with patch('torch.cuda.is_available', return_value=False), patch(
        'ml.research.comparison.BGE', return_value=FixtureEncoder()):
    run("synthetic", None, Path(sys.argv[1]))
"""
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            subprocess.run([sys.executable, "-c", program, temp], check=True,
                           cwd=Path(__file__).resolve().parents[3], stdout=subprocess.PIPE)
            path, = (root / "synthetic").glob("*/benchmark_report.json")
            report = json.loads(path.read_text(encoding="utf-8"))
            rid = report["run_id"]
            self.assertEqual(path.read_bytes(), (
                root / "artifacts" / rid / "artifacts" / path.name).read_bytes())
            self.assertEqual(report["data_mode"], "synthetic")
            self.assertEqual(report["schema_version"], "1.0")
            self.assertEqual(report["evaluation_mode"], "full_catalog")
            self.assertEqual(report["protocol_id"], "phase_2_3a_v1")
            self.assertEqual(report["evaluation_split"], "validation")
            self.assertEqual(report["reference_model"], "als_tuned")
            self.assertNotIn("test", report["split"])
            self.assertEqual(len(report["results"]), 30)
            for key in ("userId", "user", "support", "targets", "blocked", "item_key"):
                self.assertNotIn(f'"{key}"', json.dumps(report))
            with closing(sqlite3.connect(root / "tracking.db")) as db:
                self.assertEqual(db.execute("SELECT status FROM runs WHERE run_uuid=?",
                                            (rid,)).fetchone(), ("FINISHED",))
                values = {(key, step): value for key, step, value in db.execute(
                    "SELECT key,step,value FROM metrics WHERE run_uuid=?", (rid,))}
            for row in report["results"]:
                key = (row["model"] + ".ndcg_at_10", row["feedback_budget"])
                self.assertEqual(values[key], row["ndcg_at_10"])
                self.assertIn(row["model_family"], ("content", "popularity", "collaborative"))
                self.assertIsNone(row["peak_vram_mb"])
                for field in ("training_seconds", "model_size_mb", "peak_memory_mb"):
                    self.assertGreaterEqual(row[field], 0)
