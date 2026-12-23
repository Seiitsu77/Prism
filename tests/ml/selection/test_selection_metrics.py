"""Hand-check the sparse graph, matched controls, denominators and decision rules."""

import unittest
from dataclasses import replace
from math import log2
from unittest.mock import patch

import numpy as np
from scipy.sparse import csr_matrix

from ml.benchmark.split import Case
from ml.selection.controls import SEEDS, derangement, recipients, sample_pairs
from ml.selection.decision import decide
from ml.selection.knn import ItemKNN, graph
from ml.selection.metrics import dissimilarity, novelty, personalization, tail_relevance


class SelectionMetricsTest(unittest.TestCase):
    def test_sparse_cosine_and_unknown(self):
        x = csr_matrix([[1, 1, 0, 0], [1, 0, 1, 0], [1, 1, 1, 0]], dtype=float)
        with patch.object(csr_matrix, "toarray", side_effect=AssertionError):
            model = ItemKNN(x, np.asarray(x.sum(axis=0)).ravel())
        self.assertEqual(model.graph.nnz, 6)
        self.assertAlmostEqual(model.graph[1, 2], .5)
        self.assertAlmostEqual(model.graph[0, 1], 2 / np.sqrt(6))
        self.assertTrue(model(3, (3,)).fallback)
        self.assertTrue(model(3, ()).fallback)
        self.assertEqual(model(3, (0, 3)).unknown, 1)
        self.assertEqual(model(3, (1, 2)).values.argmax(), 0)

    def test_block_boundary_and_neighbor_ties(self):
        g = graph(csr_matrix(np.ones((2, 132))))
        self.assertEqual(g.nnz, 13200)
        for i in (0, 99, 127, 128, 131):
            self.assertEqual(g[i].indices.tolist(), [j for j in range(132) if i != j][:100])

    def test_tail_uses_real_position_and_all_tail_labels(self):
        groups = [0, 1, 2, 2, 2]
        score, n = tail_relevance([0, 1, 2], {0, 2, 3}, groups)
        self.assertEqual(n, 2)
        self.assertAlmostEqual(score, .5 / (1 + 1/log2(3)))
        self.assertEqual(tail_relevance([0], {0, 1}, groups), (None, 0))
        self.assertEqual(tail_relevance([0], {2}, groups), (0., 1))

    def test_novelty_and_pair_strata(self):
        np.testing.assert_allclose(novelty([0, 2]), [2., -log2(.75)])
        pairs = sample_pairs(160)
        self.assertEqual(len(set(pairs)), 10000)
        self.assertTrue(all(0 <= j < i < 160 for i, j in pairs))
        self.assertEqual(pairs, sample_pairs(160))
        r = dissimilarity([[1], [1], [2]], [{0}, {0}, {4}], sample_pairs(3))
        self.assertAlmostEqual(r["dissimilarity_at_10"], 2/3)
        self.assertEqual(r["shared_dissimilarity_at_10"], 0.)
        self.assertEqual(r["disjoint_dissimilarity_at_10"], 1.)

    def test_blind_permutations_and_collision_veto(self):
        cases = [Case(i, tuple(range(i*10, i*10+10)), (), frozenset()) for i in range(7)]
        for seed in SEEDS:
            idx = derangement(7, seed, 5)
            np.testing.assert_array_equal(idx, derangement(7, seed, 5))
            self.assertEqual(sorted(idx), list(range(7)))
            self.assertTrue(all(i != j for i, j in enumerate(idx)))
        original = recipients(cases, 5)
        self.assertEqual(sum(map(len, original)), len(SEEDS)*7)
        # Veto all incoming profiles for one recipient without reassigning anyone.
        cases[0] = replace(cases[0], targets=frozenset(range(10, 70)))
        self.assertEqual(recipients(cases, 5), [[i for i in x if i != 0] for x in original])
        self.assertFalse(any(recipients(cases, 0)))

    def test_pair_users_after_seed_aggregation(self):
        real = np.array([.9, .5, .1])
        controls = [[.2, .4], [], [.1], []]
        labeled = np.array([True, False, True, True])
        d = personalization(real, controls, real, labeled, 5)
        self.assertEqual(d["shuffle_users"], 2)
        self.assertAlmostEqual(d["matched_ndcg_at_10"], .7)
        self.assertAlmostEqual(d["shuffled_ndcg_at_10"], .2)
        self.assertAlmostEqual(d["personalization_gain"], .5)
        self.assertAlmostEqual(d["personalization_relative"], 2.5)
        self.assertEqual(d["ndcg_delta_vs_popularity"], 0)
        nulls = personalization(real, [[]]*4, real, labeled, 0)
        self.assertIsNone(nulls["personalization_gain"])
        self.assertIsNone(nulls["personalization_relative"])

    def test_decision_conjunctive_fallback(self):
        ref = dict(model="als_tuned", feedback_budget=5, ndcg_at_10=.2, recall_at_10=.1,
                   hit_rate_at_10=.4, diversity_at_10=.7, top_1pct_exposure_at_10=.6,
                   coverage_at_10=.1, tail_ndcg_at_10=.03, novelty_at_10=10,
                   delta_vs_reference_ci_low=0, personalization_relative=.1, latency_p95_ms=2)
        alt = dict(ref, model="ltr", ndcg_at_10=.22, recall_at_10=.11,
                   delta_vs_reference_ci_low=.01, latency_p95_ms=25)
        selected = decide([ref, alt])
        self.assertEqual(selected["selected"], "ltr")
        self.assertCountEqual(selected["pareto"], ["ltr", "als_tuned"])
        for key, v in (("delta_vs_reference_ci_low", 0), ("top_1pct_exposure_at_10", .63),
                       ("novelty_at_10", 9), ("personalization_relative", None)):
            result = decide([ref, dict(alt, **{key: v})])
            self.assertTrue(result["fallback"])
            self.assertEqual(result["selected"], "als_tuned")
