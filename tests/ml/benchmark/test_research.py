"""Run in the isolated research environment, never download data in tests."""

import json
import math
import os
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from contextlib import closing
from dataclasses import replace
from pathlib import Path

for variable in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS"):
    os.environ[variable] = "1"

try:
    import implicit
    import mlflow
except ImportError as exc:
    raise unittest.SkipTest("requires ml/requirements-benchmark.txt") from exc

import numpy as np
from scipy.sparse import csr_matrix

from ml.benchmark.data import Dataset, EVENT, load, synthetic
from ml.benchmark.download import private_path, verify
from ml.benchmark.evaluation import Evaluator, diversity, interval, predict, relevance, top_ten
from ml.benchmark.models import ALS, CONFIDENCE, MODELS, REGULARIZATION, fit
from ml.benchmark.split import BUDGETS, CUTOFF, WINDOW, partition, split_hash


class InputTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.movies = self.folder / "movies.csv"
        self.ratings = self.folder / "ratings.csv"
        self.movies.write_text("movieId,title,genres\n1,Paper,Action\n2,Sun,Drama\n")

    def test_bad_inputs_and_chunk_boundary_duplicate(self):
        row = "1,1,4,1550000000\n"
        for suffix in (row, "1,3,4,1550000000\n", "1,2,4.25,1550000000\n",
                       "2,1,0,1550000000\n", "1,2,4,0\n", "2,1,,1550000000\n",
                       "0,2,4,1550000000\n", "1,2,4,1800000000\n"):
            with self.subTest(suffix=suffix), self.assertRaises(ValueError):
                self.ratings.write_text("userId,movieId,rating,timestamp\n" + row + suffix)
                load(self.folder, official=False, chunk_size=1)
        self.ratings.write_text("item,rating\n1,3\n")
        with self.assertRaises(ValueError):
            load(self.folder, official=False)
        with self.assertRaises(ValueError):
            verify(self.folder, official=True)
        self.movies.write_text("movieId,title,genres\n1,A,X\n1,B,Y\n")
        with self.assertRaisesRegex(ValueError, "duplicate movie"):
            load(self.folder, official=False)

    def test_research_paths(self):
        with self.assertRaises(ValueError):
            private_path(Path(__file__).resolve().parents[3] / "backend" / "data")
        self.ratings.write_text("userId,movieId,rating,timestamp\n1,1,2.5,1550000000\n")
        data = load(self.folder, official=False)
        self.assertEqual(data.events[0]["rating"], 2.5)
        self.assertEqual(data.stats["positives"], 0)
        self.assertTrue(data.movies[0].record()["research_only"])


class BenchmarkTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            synthetic(folder)
            cls.data = load(folder, official=False, chunk_size=503)
        cls.split = partition(cls.data, development=False)

    def test_disjoint_users_temporal_boundary_and_ties(self):
        train, val, test = [next(u for u in range(1, 500) if lo <= split_hash(u) % 100 < hi)
                            for lo, hi in [(0, 80), (80, 90), (90, 100)]]
        rows = [(train, i, 4 if i < 12 else 2, CUTOFF - 1) for i in range(14)]
        rows.append((train, 14, 5, CUTOFF))
        for user in (val, test):
            rows.extend((user, i, 4, CUTOFF + 1) for i in range(11))
            rows.extend([(user, 11, 5, CUTOFF + WINDOW + 1),
                         (user, 12, 5, CUTOFF + WINDOW + 2),
                         (user, 13, 1, CUTOFF)])
        split = partition(Dataset(self.data.movies, np.array(sorted(rows), dtype=EVENT), {}),
                          development=False)
        self.assertEqual(len(split.movies), 14)
        self.assertEqual(split.train.shape, (1, 14))
        self.assertEqual(split.train.nnz, 12)
        self.assertEqual(split.validation[0].user, val)
        case = split.test[0]
        self.assertEqual(case.user, test)
        self.assertEqual(case.support, tuple(range(10)))
        self.assertEqual(case.targets, {11})
        self.assertEqual(set(case.blocked), set(range(11)) | {13})
        self.assertFalse(case.targets.intersection(case.blocked))
        for budget in BUDGETS:
            for name in ("random", "popularity"):
                ranked, _ = predict(fit(name, split), case, budget)
                self.assertEqual(set(ranked), {11, 12})

    def test_no_hidden_feedback_and_stable_ranking(self):
        case = self.split.test[0]
        other = replace(case, support=case.support[:1] + case.support[1:][::-1],
                        targets=frozenset())
        for name in MODELS:
            model = fit(name, self.split, 16)
            first = predict(model, case, 1)[0]
            self.assertEqual(first, predict(model, other, 1)[0])
            self.assertFalse(set(first) & set(case.blocked))
            if name in ("random", "als"):
                self.assertEqual(first, predict(fit(name, self.split, 16), case, 1)[0])
        with self.assertRaises(ValueError):
            Evaluator(replace(self.split, test=[replace(case, targets={case.support[0]})]))

    def test_cold_fallback_and_no_content_popularity(self):
        case = self.split.test[0]
        altered = replace(self.split, train=self.split.train[:, ::-1])
        for name in MODELS:
            model = fit(name, self.split, 16)
            cold, prediction = predict(model, case, 0)
            fallback = "popularity" if name == "als" else "random"
            if name not in ("random", "popularity"):
                self.assertTrue(prediction.fallback)
                self.assertEqual(cold, predict(fit(fallback, self.split), case, 0)[0])
            if name in ("jaccard", "tfidf_genres", "tfidf_title_genres"):
                self.assertEqual(predict(model, case, 5)[0], predict(fit(name, altered), case, 5)[0])

    def test_als_fold_in_matches_normal_equations_and_freezes_items(self):
        train = csr_matrix([[1, 1, 0, 0], [0, 1, 1, 0], [1, 0, 0, 0]], dtype=np.float32)
        als = ALS(train, 2)
        y = als.model.item_factors.copy()
        weights = np.diag([CONFIDENCE, 1, CONFIDENCE])
        expected = np.linalg.solve(y.T @ weights @ y + REGULARIZATION * np.eye(2),
                                   y.T @ weights @ [1, 0, 1])
        np.testing.assert_allclose(als.fold_in([0, 2]), expected, rtol=1e-6)
        np.testing.assert_array_equal(als.model.item_factors, y)
        self.assertEqual(als(17, (0, 3)).unknown, 1)
        self.assertEqual(als(17, (0, 3)).values[3], 0)
        self.assertTrue(als(17, (3,)).fallback)

    def test_metrics_and_missing_labels(self):
        ndcg, recall, hit = relevance([2, 3, 4], {3, 7})
        self.assertAlmostEqual(ndcg, 1 / (1 + math.log2(3)))
        self.assertEqual((recall, hit), (0.5, 1))
        self.assertIsNone(relevance([], set()))
        self.assertEqual(diversity([0, 1], [{"a", "b"}, {"b"}]), 0.5)
        self.assertEqual(top_ten(np.ones(14), (0, 1)), list(range(2, 12)))
        self.assertEqual(interval(np.zeros(3)), (0.0, 0.0))
        case = replace(self.split.test[0], targets=frozenset())
        evaluator = Evaluator(replace(self.split, test=[case]))
        row, _ = evaluator.measure(fit("random", self.split), 0)
        self.assertIsNone(row["ndcg_at_10"])
        self.assertEqual(row["without_labels"], 1)
        self.assertAlmostEqual(row["coverage_at_10"], 10 / (64 - len(case.blocked)))

    def test_report_and_local_tracking(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            # The child process releases MLflow's pooled SQLite handles on Windows.
            subprocess.run([sys.executable, "-m", "ml.benchmark", "run", "--mode",
                            "synthetic", "--output", str(root)], check=True,
                           cwd=Path(__file__).resolve().parents[3], stdout=subprocess.PIPE)
            path, = (root / "synthetic").glob("*/benchmark_report.json")
            report = json.loads(path.read_text(encoding="utf-8"))
            with closing(sqlite3.connect(root / "tracking.db")) as tracking:
                status, = tracking.execute("SELECT status FROM runs WHERE run_uuid=?",
                                           (report["run_id"],)).fetchone()
                self.assertEqual(status, "FINISHED")
                self.assertEqual(tracking.execute(
                    "SELECT COUNT(*) FROM metrics WHERE key='als.ndcg_at_10'"
                ).fetchone()[0], len(BUDGETS))
            self.assertEqual(report["schema_version"], "1.0")
            self.assertEqual(report["dataset"], "MovieLens 32M")
            self.assertEqual(report["data_mode"], "synthetic")
            self.assertEqual(report["evaluation_mode"], "full_catalog")
            self.assertEqual(len(report["results"]), 30)
            self.assertEqual({(r["model"], r["feedback_budget"]) for r in report["results"]},
                             {(name, b) for name in MODELS for b in BUDGETS})
            for row in report["results"]:
                self.assertTrue(set("n_users ndcg_at_10 recall_at_10 hit_rate_at_10 "
                                    "coverage_at_10 diversity_at_10 latency_p50_ms latency_p95_ms "
                                    "ndcg_ci_low ndcg_ci_high".split()) <= row.keys())
            for key in ('"userId"', '"user"', '"support"', '"targets"', '"blocked"'):
                self.assertNotIn(key, json.dumps(report))
