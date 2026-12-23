"""Synthetic validation replays without data, network, or pretrained artifacts."""

import json
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import Mock

from ml.benchmark.data import load, synthetic
from ml.benchmark.split import CUTOFF, split_hash
from ml.multistage.base import Base
from ml.multistage.history import historical, synthetic_history
from ml.multistage.pipeline import recommend
from ml.research.fixture import FixtureEncoder
from ml.research.selection import validation_only
from ml.selection.__main__ import confirm, seal
from ml.selection.controls import confirmation
from ml.selection.knn import ItemKNN
from ml.selection.scoring import ALS, LTR, MODELS, POP, predict, rank, remask
from ml.selection.training import train


class IsolationTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with tempfile.TemporaryDirectory() as tmp:
            synthetic(Path(tmp))
            cls.data = load(Path(tmp), official=False)
        cls.split = validation_only(cls.data, False)
        h = historical(synthetic_history(cls.data), False)
        cls.users = set(h.base_users).union(c.user for c in h.requests)
        cls.tree, _ = train(h, FixtureEncoder(), None, "cpu", 1)
        cls.base = Base(cls.split.train, cls.split.movies, FixtureEncoder(), None, "cpu", 1, True)
        cls.knn = ItemKNN(cls.split.train, cls.base.counts)

    def test_confirmation_is_disjoint_and_late(self):
        held = confirmation(self.data, self.split, self.users)
        ids = {c.user for c in held.validation}
        self.assertTrue(ids)
        self.assertTrue(ids.isdisjoint(self.users))
        self.assertTrue(ids.isdisjoint(c.user for c in self.split.validation))
        self.assertTrue(all(split_hash(i) % 100 < 10 for i in ids))
        self.assertTrue(all(e["time"] >= CUTOFF for e in self.data.events if e["user"] in ids))
        self.assertIs(held.train, self.split.train)
        with self.assertRaises(ValueError):
            confirmation(self.data, self.split, ids)

    def test_lock_is_immutable_and_confirmation_deduplicates(self):
        report = dict(run_id="test", selection={"selected": ALS}, params={}, results=[])
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            seal(Mock(), folder, report)
            self.assertEqual(json.loads((folder / "selection.json").read_text())["selection"],
                             report["selection"])
            with self.assertRaises(FileExistsError):
                seal(Mock(), folder, report)
        result = confirm(self.data, self.split, self.users, ALS, self.base, self.knn,
                         self.tree, {POP: {}, ALS: {}})
        self.assertEqual(result["models"], (POP, ALS))
        self.assertEqual(len(result["results"]), 2)

    def test_raw_reuse_equals_recomputing_with_recipient_mask(self):
        a = self.split.validation[0]
        b = next(c for c in self.split.validation if c.blocked != a.blocked)
        for budget in (0, 1, 3, 5, 10):
            p = a.prefix(budget)
            scores = predict(self.base, self.knn, a.user, p, a.blocked, MODELS)
            actual = remask(scores, b.user, b.blocked)
            direct = predict(self.base, self.knn, b.user, p, b.blocked, MODELS)
            lhs, rhs = [rank(s, MODELS, p, self.base.genres, self.tree) for s in (actual, direct)]
            previous = recommend(self.base, {LTR: self.tree}, b.user, p, b.blocked)
            for k in MODELS:
                self.assertEqual(lhs[k].top, rhs[k].top)
                self.assertTrue(set(lhs[k].top).isdisjoint(b.blocked))
                if k in previous:
                    self.assertEqual(lhs[k].top, previous[k].ids[:10].tolist())

    def test_confirmation_ratings_cannot_change_training_or_validation(self):
        events = self.data.events.copy()
        ids = {c.user for c in confirmation(self.data, self.split, self.users).validation}
        for event in events:
            if event["user"] in ids:
                event["rating"] = 1
        changed = replace(self.data, events=events)
        split = validation_only(changed, False)
        self.assertEqual(split.validation, self.split.validation)
        self.assertEqual(split.movies, self.split.movies)
        self.assertEqual((split.train != self.split.train).nnz, 0)
        before, after = [historical(synthetic_history(d), False) for d in (self.data, changed)]
        self.assertEqual((before.train != after.train).nnz, 0)
        self.assertEqual(before.requests, after.requests)
