"""End-to-end offline check including the CPU fallback and local MLflow copy."""

import json
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from contextlib import closing
from pathlib import Path


class MultistageReportTest(unittest.TestCase):
    def test_offline_without_recvae(self):
        # Isolate MLflow's connection pool so Windows can remove the temporary DB.
        program = """
from pathlib import Path
import sys
from unittest.mock import patch
from ml.multistage.__main__ import run
from ml.research.fixture import FixtureEncoder
with (patch('torch.cuda.is_available', return_value=False),
      patch('ml.multistage.__main__.seed_cache')):
    run('synthetic', Path(sys.argv[1]), True, lambda _: FixtureEncoder())
"""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            subprocess.run([sys.executable, "-c", program, tmp], check=True,
                           cwd=Path(__file__).resolve().parents[3], stdout=subprocess.PIPE)
            path, = (root / "synthetic").glob("*/benchmark_report.json")
            rid = path.parent.name
            self.assertEqual(path.read_bytes(), (
                root / "artifacts" / rid / "artifacts" / path.name).read_bytes())

            def check_keys(obj):
                self.assertTrue(set(obj).isdisjoint({
                    "user", "userId", "targets", "blocked", "support", "movieId", "ids", "labels"
                }))
                return obj

            report = json.loads(path.read_text(encoding="utf8"), object_hook=check_keys)
            self.assertEqual(report["schema_version"], "1.0")
            self.assertEqual(report["protocol_id"], "phase_2_3c_v1")
            self.assertEqual(report["evaluation_split"], "validation")
            self.assertNotIn("test", report["split"])
            self.assertEqual(report["params"]["recvae_cycles"], 0)
            self.assertNotIn("recvae", report["ranker_training"]["features"])
            with closing(sqlite3.connect(root / "tracking.db")) as db:
                self.assertEqual(db.execute("SELECT status FROM runs WHERE run_uuid=?",
                                            (rid,)).fetchone(), ("FINISHED",))
                logged = {(k, b): v for k, b, v in db.execute(
                    "SELECT key,step,value FROM metrics WHERE run_uuid=?", (rid,))}
            rows = {(r["model"], r["feedback_budget"]): r for r in report["results"]}
            self.assertEqual(len(rows), 25 * 5)
            for (name, budget), row in rows.items():
                self.assertNotIn("recvae", name)
                self.assertEqual(row["uses_population_interactions"], row["model_family"] != "content")
                for key, value in row.items():
                    if key != "feedback_budget" and type(value) in (int, float):
                        self.assertEqual(logged[name + "." + key, budget], value)
                for k in (10, 50, 100, 200):
                    self.assertAlmostEqual(row[f"top_10pct_exposure_at_{k}"] +
                                           row[f"long_tail_exposure_at_{k}"], 1)
                    self.assertLessEqual(row[f"top_1pct_exposure_at_{k}"],
                                         row[f"top_10pct_exposure_at_{k}"])
                if name.startswith("ltr"):
                    source = "als_tuned" if name == "ltr_als_pool" else "weighted"
                    for metric in ("recall_at_200", "hit_rate_at_200", "oracle_ndcg_at_10_from_200"):
                        self.assertEqual(row[metric], rows[source, budget][metric])
            for pair in report["primary_comparisons"]:
                key = pair["metric"]
                self.assertAlmostEqual(pair["delta"], rows[pair["model"], 5][key] -
                                       rows[pair["baseline"], 5][key])
