"""Synthetic differential checks for the new protocol and frozen 2.2 components."""

import json
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

import numpy as np
import torch
from scipy.sparse import csr_matrix

from ml.benchmark.data import load, synthetic
from ml.benchmark.evaluation import Evaluator, interval
from ml.benchmark.models import fit
from ml.benchmark.split import BUDGETS, partition, split_hash
from ml.research.comparison import compare, deltas
from ml.research.fixture import FixtureEncoder
from ml.research.recvae import RecVAE, composite, minibatches, train_model
from ml.research.selection import GRID, TunedALS, evaluator, validation_only


class ValidationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with tempfile.TemporaryDirectory() as folder:
            synthetic(Path(folder))
            cls.data = load(Path(folder), official=False)
        cls.split = validation_only(cls.data, False)

    def test_validation_matches_original_and_excludes_test(self):
        frozen = partition(self.data, development=False)
        self.assertTrue(frozen.test)
        self.assertEqual(self.split.validation, frozen.validation)
        self.assertEqual(self.split.movies, frozen.movies)
        self.assertEqual((self.split.train != frozen.train).nnz, 0)
        self.assertFalse(self.split.test)
        self.assertNotIn("test", self.split.stats)
        with self.assertRaises(ValueError):
            evaluator(frozen)
        with patch("ml.research.selection.partition", wraps=partition) as call:
            validation_only(self.data, True)
        ids = np.unique(call.call_args.args[0].events["user"])
        self.assertTrue(all(split_hash(int(u)) % 100 < 90 for u in ids))

    def test_unified_report_and_frozen_baselines(self):
        result = compare(self.split, "cpu", None, True, FixtureEncoder())
        json.dumps(result, allow_nan=False)
        rows = {(r["model"], r["feedback_budget"]): r for r in result["results"]}
        self.assertEqual(len(rows), 30)
        self.assertEqual(len(result["als_tuned_validation"]), 1 + len(GRID))
        self.assertEqual({f for f, *_ in GRID}, {32, 64, 128, 256})
        self.assertEqual(result["als_tuned_config"], max(
            result["als_tuned_validation"], key=lambda r: r["ndcg_at_10"]))
        judge = Evaluator(replace(self.split, test=self.split.validation))
        for name in ("popularity", "tfidf_title_genres", "als"):
            model = fit(name, self.split, 32)
            for b in BUDGETS:
                expected, _ = judge.measure(model, b)
                for k, v in expected.items():
                    if not k.startswith("latency") and k != "unknown_item_fallback_rate":
                        self.assertEqual(rows[name, b][k], v)
        for (name, b), row in rows.items():
            self.assertEqual(row["n_users"], len(self.split.validation))
            self.assertEqual(row["uses_population_interactions"],
                             name not in {"tfidf_title_genres", "semantic_embedding"})
            for ref, suffix in (("als", "als"), ("als_tuned", "reference")):
                self.assertAlmostEqual(row["ndcg_delta_vs_" + suffix],
                                       row["ndcg_at_10"] - rows[ref, b]["ndcg_at_10"])

    def test_tuned_fold_in_and_unknown_items(self):
        matrix = csr_matrix(np.array([[1, 0, 1, 0], [0, 1, 1, 0], [1, 1, 0, 0]], "f4"))
        for reg, alpha in ((.1, 20), (.01, 10), (1., 40)):
            model = TunedALS(matrix, 2, reg, alpha, 2)
            factors = model.model.item_factors.astype(float)
            weights = np.diag([alpha, 1., alpha])
            expected = np.linalg.solve(factors.T @ weights @ factors + reg * np.eye(2),
                                       factors.T @ weights @ [1., 0., 1.])
            result = model(7, (0, 2, 3))
            np.testing.assert_allclose(result.values[:3], factors @ expected,
                                       rtol=2e-4, atol=1e-5)
            self.assertEqual(result.unknown, 1)
            self.assertEqual(result.values[3], 0)
            np.testing.assert_array_equal(model(7, (3,)).values, model.popularity)

    def test_paired_intervals_have_independent_references(self):
        obs = {("als", 5): np.array([.1, .2, .3]), ("als_tuned", 5): np.array([.6, .8, .9]),
               ("recvae", 5): np.array([.4, .4, .5])}
        row = dict(model="recvae", feedback_budget=5)
        deltas([row], obs)
        self.assertGreater(row["ndcg_delta_vs_als"], 0)
        self.assertLess(row["ndcg_delta_vs_reference"], 0)
        self.assertEqual((row["delta_ci_low"], row["delta_ci_high"]),
                         interval(obs["recvae", 5] - obs["als", 5]))
        self.assertEqual((row["delta_vs_reference_ci_low"], row["delta_vs_reference_ci_high"]),
                         interval(obs["recvae", 5] - obs["als_tuned", 5]))

    def test_composite_prior_and_gradients(self):
        z = torch.tensor([-.1, 1.2])
        mu, logvar = z + .7, z - 1
        normal = torch.distributions.Normal
        reference = (.15 * normal(0., 1.).log_prob(z).exp() +
                     .75 * normal(mu, (.5 * logvar).exp()).log_prob(z).exp() +
                     .10 * normal(0., np.exp(5.)).log_prob(z).exp())
        torch.testing.assert_close(composite(z, (mu, logvar)),
                                   reference.log() + .5 * np.log(2*np.pi))
        net = RecVAE(6, hidden=8, latent=2)
        net.loss(torch.eye(6), True).backward()
        self.assertTrue(all(p.grad is None for p in net.prior.parameters()))
        self.assertTrue(all(torch.isfinite(p.grad).all() for p in net.encoder.parameters()))

    def test_batches_early_stop_and_restore(self):
        batches = list(minibatches(self.split.train, np.random.default_rng(1), "cpu", 17))
        self.assertTrue(all(len(x) <= 17 for x in batches))
        self.assertEqual(sum(int(x.sum()) for x in batches), self.split.train.nnz)
        snapshots = []

        def decline(scorer, cases):
            snapshots.append(scorer(1, (1, 2)).values.copy())
            return 1 / len(snapshots)

        with patch("ml.research.recvae.objective", side_effect=decline):
            scorer, info = train_model(self.split, "cpu")
        self.assertEqual((info["best_cycle"], len(snapshots)), (1, 3))
        np.testing.assert_array_equal(scorer(1, (1, 2)).values, snapshots[0])
        self.assertTrue(scorer(1, ()).fallback)
