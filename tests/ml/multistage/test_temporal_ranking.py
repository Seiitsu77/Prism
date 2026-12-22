"""Synthetic tests of temporal isolation, grouping and counterfactual feature invariance."""

import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

import numpy as np

from ml.benchmark.data import load, synthetic
from ml.benchmark.split import CUTOFF, WINDOW, split_hash
from ml.multistage.base import Base
from ml.multistage.history import START, historical, request, synthetic_history
from ml.multistage.pipeline import recommend
from ml.multistage.ranker import examples, fit, training_query
from ml.multistage.retrieval import ALS, BGE, POP, REC, TF
from ml.research.fixture import FixtureEncoder
from ml.research.selection import validation_only


class TemporalTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with tempfile.TemporaryDirectory() as tmp:
            synthetic(Path(tmp))
            cls.data = synthetic_history(load(Path(tmp), official=False))
        cls.h = historical(cls.data, False)
        cls.base = Base(cls.h.train, cls.h.movies, FixtureEncoder(), None, "cpu", 1, True)
        cls.matrix = examples(cls.base, cls.h.requests)
        cls.models, _ = fit(cls.matrix)

    def test_disjoint_users(self):
        val = validation_only(self.data, False)
        base_ids = set(self.h.base_users)
        rank_ids = {c.user for c in self.h.requests}
        self.assertTrue(base_ids and rank_ids)
        self.assertTrue(base_ids.isdisjoint(rank_ids))
        self.assertTrue(all(split_hash(int(u)) % 100 < 80 for u in base_ids | rank_ids))
        self.assertTrue((rank_ids | base_ids).isdisjoint(c.user for c in val.validation))
        self.assertFalse(val.test)

    def test_no_future_rating_or_validation_in_training(self):
        events = self.data.events.copy()
        other = np.array([split_hash(int(u)) % 100 >= 80 for u in events["user"]])
        events["rating"][other | (events["time"] >= CUTOFF)] = 1
        changed = historical(replace(self.data, events=events), False)
        self.assertEqual(changed.requests, self.h.requests)
        self.assertEqual((changed.train != self.h.train).nnz, 0)
        events["rating"][events["time"] >= START] = 1
        later = historical(replace(self.data, events=events), False)
        self.assertFalse(later.requests)
        self.assertEqual(later.movies, self.h.movies)
        self.assertEqual((later.train != self.h.train).nnz, 0)

    def test_same_second_and_full_window(self):
        e = self.data.events[:15].copy()
        e["rating"] = 5
        e["time"] = START + np.arange(len(e))
        e["time"][10] = e["time"][9]
        positions = np.arange(64)
        case = request(1, e, positions)
        self.assertIn(10, case.blocked)
        self.assertNotIn(10, case.targets)
        self.assertEqual(case.targets, {11, 12, 13, 14})
        e["time"] += CUTOFF - WINDOW - int(e["time"][9])
        self.assertIsNone(request(1, e, positions))
        e["time"][0] = START - 1
        self.assertIsNone(request(1, e, positions))

    def test_targets_and_hidden_order_cannot_change_features(self):
        case = self.h.requests[0]
        ids, names, x, y = training_query(self.base, case, 5)
        altered = replace(case, targets=frozenset(),
                          support=case.support[:5] + case.support[5:][::-1])
        ids2, _, x2, y2 = training_query(self.base, altered, 5)
        np.testing.assert_array_equal(ids, ids2)
        np.testing.assert_array_equal(x, x2)
        self.assertTrue(y.any())
        self.assertFalse(y2.any())
        self.assertTrue(set(ids).isdisjoint(case.blocked))
        self.assertTrue(set(names).isdisjoint({"user", "item", "targets", "label"}))
        # Force a retrieval miss. No target may be inserted to make a positive pair.
        missed = ids[~y.astype(bool)]
        with patch("ml.multistage.ranker.fuse", return_value=(missed, None)):
            actual, _, _, labels = training_query(self.base, case, 5)
        np.testing.assert_array_equal(actual, missed)
        self.assertFalse(labels.any())

    def test_groups_are_contiguous_and_complete(self):
        names, x, y, groups = self.matrix
        self.assertEqual(len(groups), len(self.h.requests))
        self.assertEqual(sum(groups), len(x))
        self.assertEqual(len(y), len(x))
        self.assertEqual(x.shape[1], len(names))
        for i, b in enumerate((1, 3, 5, 5, 10)):
            start = sum(groups[:i])
            _, _, features_i, labels_i = training_query(self.base, self.h.requests[i], b)
            np.testing.assert_array_equal(features_i, x[start:start+groups[i]])
            np.testing.assert_array_equal(labels_i, y[start:start+groups[i]])
        with self.assertRaises(ValueError):
            fit((names, x, y, [len(y)-1]))
        with self.assertRaises(ValueError):
            examples(self.base, self.h.requests[:1] * 2)
        self.assertIsNone(examples(self.base, [replace(self.h.requests[0], targets=frozenset())]))

    def test_identical_pools_and_ablation_columns(self):
        c = self.h.requests[0]
        out = recommend(self.base, self.models, c.user, c.prefix(5), c.blocked)
        for key in (*self.models, "ltr_mmr"):
            self.assertEqual(set(out[key].ids), set(out["weighted"].ids))
        self.assertEqual(set(out["ltr_als_pool"].ids), set(out[ALS].ids))
        for key, removed in (("ltr_no_semantic", (BGE, "semantic_embedding", "bge_top2")),
                             ("ltr_no_collab", (ALS, REC)), ("ltr_no_pop", (POP,)),
                             ("ltr_no_recvae", (REC,))):
            columns = self.models[key][0].feature_name()
            self.assertTrue(all(not name.startswith(removed) for name in columns))

    def test_content_order_independent_of_collaborative_scores(self):
        c = self.h.requests[0]
        args = self.base, {}, c.user, c.prefix(5), c.blocked
        first = recommend(*args)
        with patch.object(self.base, "counts", self.base.counts[::-1]), \
             patch.object(self.base, "als", self.base.tf), patch.object(self.base, "rec", None):
            second = recommend(*args)
        for name, result in first.items():
            if result.family == "content":
                np.testing.assert_array_equal(result.ids, second[name].ids)
        self.assertNotIn(REC, second)
        self.assertEqual(first[TF].family, "content")

    def test_zero_feedback_does_not_learn_personalization(self):
        out = recommend(self.base, self.models, 3, (), ())
        for r in out.values():
            expected = out[BGE] if r.family == "content" else out[POP]
            np.testing.assert_array_equal(expected.ids, r.ids)
