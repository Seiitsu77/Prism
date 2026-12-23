"""Offline schema, expense accounting and personal-data boundaries."""

import json
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock
from contextlib import closing
from pathlib import Path


class SelectionReportTest(unittest.TestCase):
    def test_synthetic_report_never_opens_confirmation(self):
        script = """
import sys
from pathlib import Path
from unittest.mock import patch
from ml.selection.__main__ import run
from ml.research.fixture import FixtureEncoder
with (patch('torch.cuda.is_available', return_value=False),
      patch('ml.selection.__main__.seed_cache'),
      patch('ml.selection.__main__.confirm', side_effect=AssertionError),
      patch('ml.selection.__main__.decide', side_effect=AssertionError)):
    run('synthetic', Path(sys.argv[1]), lambda _: FixtureEncoder())
"""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            subprocess.run([sys.executable, "-c", script, tmp], check=True,
                           cwd=Path(__file__).resolve().parents[3], stdout=subprocess.PIPE)
            path, = (root / "synthetic").glob("*/benchmark_report.json")
            rid = path.parent.name
            self.assertEqual(path.read_bytes(), (
                root / "artifacts" / rid / "artifacts" / path.name).read_bytes())

            def check(obj):
                self.assertTrue(set(obj).isdisjoint(
                    {"user", "userId", "targets", "support", "blocked", "ids", "labels",
                     "movieId", "confirmation", "selection", "test", "donor"}))
                return obj

            report = json.loads(path.read_text(encoding="utf8"), object_hook=check)
            self.assertEqual(report["protocol_id"], "phase_2_3d_v1")
            self.assertEqual(report["schema_version"], "1.0")
            self.assertEqual(report["reference_model"], "als_tuned")
            self.assertEqual(report["evaluation_split"], "validation")
            rows = {(r["model"], r["feedback_budget"]): r for r in report["results"]}
            self.assertEqual(len(rows), 30)
            self.assertEqual({m for m, _ in rows}, {
                "als_tuned", "itemknn", "recvae", "ltr", "bge_max", "popularity"})
            self.assertGreater(rows["ltr", 5]["training_seconds"],
                               report["training"]["training_seconds"] +
                               rows["recvae", 5]["training_seconds"])
            self.assertGreater(rows["ltr", 5]["model_size_mb"], sum(
                rows[k, 5]["model_size_mb"] for k in ("als_tuned", "recvae", "bge_max")))
            with closing(sqlite3.connect(root / "tracking.db")) as db:
                logged = {(k, b): v for k, b, v in db.execute(
                    "SELECT key,step,value FROM metrics WHERE run_uuid=?", (rid,))}
            for (model, b), r in rows.items():
                self.assertIsNone(r["ndcg_delta_vs_als"])
                self.assertEqual(r["uses_population_interactions"], model != "bge_max")
                self.assertEqual(r["personalized"], model != "popularity")
                if b:
                    self.assertEqual(r["shuffle_pairs"] + r["vetoed_pairs"], 5*r["n_labeled"])
                    if model == "popularity":
                        self.assertEqual(r["personalization_gain"], 0)
                else:
                    self.assertIsNone(r["personalization_gain"])
                for k, v in r.items():
                    if type(v) in (int, float) and k != "feedback_budget":
                        self.assertEqual(logged[model + "." + k, b], v)

    def test_existing_seal_and_report_are_never_overwritten(self):
        from ml.selection.report import publish

        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            seal = folder / "selection.json"
            seal.write_bytes(b"sealed")
            report = {"run_id": "run", "results": [{"model": "als_tuned",
                                                     "feedback_budget": 5, "ndcg_at_10": .2}]}
            client = Mock()
            publish(client, report, folder)
            self.assertEqual(seal.read_bytes(), b"sealed")
            client.log_batch.assert_called_once()
            with self.assertRaises(FileExistsError):
                publish(client, report, folder)
            self.assertEqual(json.loads((folder / "benchmark_report.json").read_bytes()), report)

    def test_recovery_never_substitutes_missing_confirmation_numbers(self):
        from ml.selection.recover import restore_rows

        sealed = dict(selection={"selected": "als_tuned"}, results=[
            dict(model=n, feedback_budget=5, n_users=500, n_labeled=490,
                 ndcg_at_10=.5, ndcg_delta_vs_als=None)
            for n in ("als_tuned", "popularity")])
        recorded = {f"confirmation.{m}.{k}": v for m in ("als_tuned", "popularity")
                    for k, v in dict(n_users=100., n_labeled=99., ndcg_at_10=.25).items()}
        rows = restore_rows(sealed, recorded)
        self.assertEqual([x["ndcg_at_10"] for x in rows], [.25, .25])
        self.assertEqual([x["n_users"] for x in rows], [100, 100])
        del recorded["confirmation.als_tuned.ndcg_at_10"]
        with self.assertRaises(KeyError):
            restore_rows(sealed, recorded)
