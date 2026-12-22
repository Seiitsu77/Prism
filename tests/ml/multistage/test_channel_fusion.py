"""Exact fixed-budget rankings on synthetic lists larger than the candidate budget."""

import unittest
from types import SimpleNamespace

import numpy as np

from ml.multistage.metrics import Overlap
from ml.multistage.retrieval import diversify, fuse


class FusionTest(unittest.TestCase):
    def test_deduplicate_and_refill(self):
        orders = {"a": np.array([2, 1, 3, 4]), "b": np.array([2, 1, 4, 5])}
        ids, _ = fuse(orders, {"a": 1, "b": 2}, "quota", 4)
        self.assertEqual(ids.tolist(), [2, 1, 3, 4])
        for method in ("quota", "weighted", "rrf"):
            self.assertEqual(len(fuse(orders, {"a": 1, "b": 2}, method)[0]), 5)

    def test_equal_budget_and_rank_fusion_differential(self):
        rng = np.random.default_rng(2201)
        weights = dict(a=37, b=37, c=10, d=6, e=10)
        for _ in range(50):
            orders = {k: rng.choice(500, 200, replace=False) for k in weights}
            for method in ("rrf", "weighted", "quota"):
                ids, scores = fuse(orders, weights, method)
                self.assertEqual(len(set(ids)), 200)
                self.assertTrue(set(ids) <= set().union(*orders.values()))
                if method == "quota":
                    continue
                expected = {}
                for key, items in orders.items():
                    for i, item in enumerate(items, 1):
                        contribution = (1 if method == "rrf" else weights[key]) / (60 + i)
                        expected[item] = expected.get(item, 0) + contribution
                wanted = sorted(expected, key=lambda i: (-expected[i], i))[:200]
                self.assertEqual(ids.tolist(), wanted)
                np.testing.assert_allclose(scores, [expected[i] for i in wanted])

    def test_relevance_used_only_for_overlap_accounting(self):
        outputs = {k: SimpleNamespace(ids=np.array(v)) for k, v in
                   dict(a=[1, 2], b=[2, 3], weighted=[1, 2]).items()}
        overlap = Overlap(["a", "b"])
        overlap.add(outputs, {1, 2, 3, 4})
        result = overlap.report()
        self.assertAlmostEqual(result["jaccard"][0]["mean"], 1/3)
        self.assertEqual(result["unique"][0]["fraction"], .25)
        self.assertEqual(result["unique"][1]["retained"], 0)

    def test_diversify_keeps_pool_and_breaks_ties_by_id(self):
        ids = np.arange(12)
        scores = np.array([1., .99, .98] + [0.]*9)
        genres = [{"a"}, {"a"}, {"b"}] + [set()]*9
        ranked = diversify(ids, scores, genres)
        self.assertEqual(ranked.tolist()[:3], [0, 2, 1])
        self.assertEqual(set(ranked), set(ids))
        self.assertEqual(len(ranked), 12)
        np.testing.assert_array_equal(diversify(ids, scores, genres, 0), ids)
