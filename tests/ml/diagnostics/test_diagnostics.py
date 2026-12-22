"""Offline synthetic checks for exact retrieval, sparse profiles and report compatibility."""

import hashlib
import json
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

import numpy as np
import torch

from ml.benchmark.data import load, synthetic
from ml.benchmark.evaluation import interval, relevance
from ml.benchmark.models import Prediction, random_scores
from ml.benchmark.split import BUDGETS
from ml.diagnostics.experiment import evaluate, seed_cache
from ml.diagnostics.metrics import DEPTHS, PopularityGroups, diagnostics, measure, pool
from ml.diagnostics.models import (ContentRRF, Hybrid, Interests, LexicalMax, centers,
                                   lexical, reciprocal, scale, texts)
from ml.research.comparison import Semantic
from ml.research.embedding import vectors
from ml.research.fixture import FixtureEncoder
from ml.research.selection import evaluator, validation_only


class RetrievalTest(unittest.TestCase):
    def test_full_denominator(self):
        ranked = list(range(200))
        targets = {9, 25, 70, 199, 210}
        d = diagnostics(ranked, targets)
        ideal = sum(1 / np.log2(i + 2) for i in range(5))
        self.assertAlmostEqual(d["ndcg_at_10"], (1 / np.log2(11)) / ideal)
        for k, hits in zip(DEPTHS, (2, 3, 4)):
            oracle = sum(1 / np.log2(i + 2) for i in range(hits)) / ideal
            self.assertEqual(d[f"recall_at_{k}"], hits / 5)
            self.assertEqual(d[f"hit_rate_at_{k}"], 1)
            self.assertAlmostEqual(d[f"oracle_ndcg_at_10_from_{k}"], oracle)
            self.assertAlmostEqual(d[f"ranking_gap_from_{k}"], oracle - d["ndcg_at_10"])
        self.assertIsNone(diagnostics(ranked, set()))
        self.assertEqual(diagnostics([], {1})["hit_rate_at_200"], 0)
        self.assertEqual(diagnostics(ranked, set(range(100)))["oracle_ndcg_at_10_from_50"], 1)

    def test_pool_differential(self):
        rng = np.random.default_rng(2201)
        for n in (1, 9, 10, 49, 50, 51, 99, 100, 200, 201, 405, 700):
            for _ in range(50):
                values = rng.integers(-3, 4, n).astype("f4")
                blocked = set(rng.choice(n, rng.integers(n + 1), replace=False))
                expected = sorted(set(range(n)) - blocked, key=lambda i: (-values[i], i))
                targets = set(expected[::17])
                actual = pool(values, blocked)
                self.assertEqual(actual, expected[:200])
                if targets:
                    row = diagnostics(actual, targets)
                    self.assertEqual(row["ndcg_at_10"], relevance(expected, targets)[0])
                    for k in DEPTHS:
                        perfect = sorted(expected[:k], key=lambda i: i not in targets)
                        self.assertAlmostEqual(row[f"oracle_ndcg_at_10_from_{k}"],
                                               relevance(perfect, targets)[0])
                        self.assertGreaterEqual(row[f"ranking_gap_from_{k}"], -1e-14)
        with self.assertRaises(ValueError):
            pool(np.array([np.nan]), ())

    def test_group_denominators(self):
        g = PopularityGroups(np.zeros(100))
        g.add([0, 2, 15], {0, 1, 2, 20})
        g.add([0], set())
        out = g.report()
        self.assertEqual(out["head"]["targets"], 1)
        self.assertEqual(out["middle"]["recall_at_10"], .5)
        self.assertEqual(out["tail"]["recall_at_200"], 0)
        self.assertEqual(out["head"]["exposure_at_10"], .5)
        self.assertIsNone(PopularityGroups(np.ones(2)).report()["tail"]["recall_at_10"])


class ProfileTest(unittest.TestCase):
    def setUp(self):
        self.x = np.array([[1., 0], [0, 1], [1, 0], [-1, 0], [0, 0]], dtype="f4")
        self.base = Semantic(self.x, "cpu")

    def test_sparse_and_empty(self):
        for method in ("max", "top2", "centroids"):
            score = Interests(self.base, method)
            for prefix in ((), (4,), (1,), (1, 4)):
                np.testing.assert_array_equal(score(3, prefix).values, self.base(3, prefix).values)
            np.testing.assert_array_equal(score(3, (4,)).values, random_scores(3, 5))
            self.assertEqual(score(3, (4, 1, 0)).unknown, 1)
        self.assertIsNone(centers(torch.ones(4, 2)))
        expected = self.base(7, (0, 1)).values
        np.testing.assert_array_equal(Interests(self.base, "centroids")(7, (0, 1)).values, expected)

    def test_interest_scores(self):
        dots = self.x @ self.x[:3].T
        for method, expected in (("max", dots.max(1)), ("top2", np.sort(dots)[:, -2:].mean(1)),
                                 ("centroids", dots.max(1))):
            pred = Interests(self.base, method)(0, (0, 1, 2))
            np.testing.assert_allclose(pred.values, expected)
        tied = torch.eye(3)
        torch.testing.assert_close(centers(tied), torch.tensor([[2**-.5, 0., 2**-.5], [0., 1., 0.]]))

    def test_fusion_controls(self):
        counts = np.array([4, 1, 1, 2, 0], dtype="f4")
        np.testing.assert_allclose(reciprocal(counts), 1 / np.array([61, 63, 64, 62, 65]))
        np.testing.assert_array_equal(scale(np.ones(3)), 0)
        for w in (.25, None):
            model = Hybrid(self.base, counts, w)
            for prefix in ((), (4,)):
                self.assertTrue(model(1, prefix).fallback)
                self.assertEqual(pool(model(1, prefix).values, ()), pool(counts, ()))
            dense = self.base(1, (1,)).values
            expected = (reciprocal(counts) + reciprocal(dense) if w is None else
                        .75 * scale(np.log1p(counts)) + .25 * scale(dense))
            np.testing.assert_allclose(model(1, (1,)).values, expected, atol=1e-6)

    def test_prior_cache_read_only_and_revision(self):
        with tempfile.TemporaryDirectory() as folder:
            old, new = [Path(folder) / name for name in ("before", "after")]
            encoder = FixtureEncoder()
            vectors(["first"], encoder, old)
            before = hashlib.sha256(old.read_bytes()).digest()
            seed_cache(new, [old])
            self.assertEqual(vectors(["first", "more"], encoder, new)[1], 1)
            encoder.revision = "different"
            self.assertEqual(vectors(["first"], encoder, new)[1], 1)
            self.assertEqual(before, hashlib.sha256(old.read_bytes()).digest())
            with self.assertRaises(ValueError):
                seed_cache(old, [old])


class ExperimentTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with tempfile.TemporaryDirectory() as folder:
            synthetic(Path(folder))
            cls.split = validation_only(load(Path(folder), official=False), False)

    def test_ablation(self):
        movies = self.split.movies
        self.assertEqual(texts(movies, "title")[0], movies[0].title)
        self.assertEqual(texts(movies, "genres")[0], " | ".join(movies[0].genres))
        self.assertEqual(texts(movies, "title_genres")[0], movies[0].title + "\n" + movies[0].genres[0])
        changed = tuple(replace(m, genres=()) for m in movies)
        a, b = lexical(movies, "title"), lexical(changed, "title_genres")
        np.testing.assert_array_equal(a(7, (2, 4)).values, b(7, (2, 4)).values)
        np.testing.assert_allclose(LexicalMax(a)(7, (2, 4)).values,
                                   np.maximum(a(7, (2,)).values, a(7, (4,)).values), atol=1e-6)
        none = lexical(changed, "genres")
        dense = Semantic(np.eye(len(movies), dtype="f4"), "cpu")
        np.testing.assert_array_equal(ContentRRF(none, dense)(4, (1,)).values, dense(4, (1,)).values)

    def test_frozen_evaluation_and_visibility(self):
        judge = evaluator(self.split)
        calls = []

        def scorer(user, prefix):
            calls.append((user, prefix))
            return Prediction(random_scores(user, len(self.split.movies)))

        row, scores, _ = measure(judge, scorer, 5)
        self.assertEqual(calls, [(case.user, case.support[:5]) for case in judge.cases])
        prior, old_scores = judge.measure(scorer, 5)
        np.testing.assert_array_equal(scores, old_scores)
        for k, v in prior.items():
            if not k.startswith("latency"):
                self.assertEqual(row[k], v)
        first = judge.cases[0]
        judge.cases[0] = replace(first, targets=frozenset())
        revised, _, _ = measure(judge, scorer, 5)
        self.assertEqual(revised["n_users"], row["n_users"])
        self.assertEqual(revised["n_labeled"], row["n_labeled"] - 1)
        self.assertEqual(revised["coverage_at_10"], row["coverage_at_10"])

    def test_matrix_and_comparisons(self):
        report = evaluate(self.split, "cpu", None, lambda _: FixtureEncoder())
        json.dumps(report, allow_nan=False)
        rows = {(r["model"], r["feedback_budget"]): r for r in report["results"]}
        self.assertEqual(len(rows), 19 * len(BUDGETS))
        for (name, b), row in rows.items():
            interaction = name in ("popularity", "als", "als_tuned") or name.startswith("hybrid")
            self.assertEqual(row["uses_population_interactions"], interaction)
            self.assertEqual(row["model_family"] == "content", not interaction)
            for ref, suffix in (("als", "als"), ("als_tuned", "reference")):
                self.assertAlmostEqual(row["ndcg_delta_vs_" + suffix],
                                       row["ndcg_at_10"] - rows[ref, b]["ndcg_at_10"])
        trials = report["fusion_validation"]
        self.assertEqual(len(trials), 6)
        self.assertEqual(report["selected_fusion"], max(trials, key=lambda t: t["ndcg_at_10"]))
        for pair in report["primary_comparisons"]:
            self.assertAlmostEqual(pair["ndcg_delta"], rows[pair["model"], 5]["ndcg_at_10"]
                                   - rows[pair["baseline"], 5]["ndcg_at_10"])
        self.assertEqual(interval([0.] * 4), (0., 0.))
