import json
import math
import unittest
from dataclasses import replace

from backend.domains.evidence_v3 import Annotation, DIMENSIONS, project
from backend.domains.media import Media, Provenance
from backend.domains.semantic_v3 import ExactVectors, Neighbour, experiment
from backend.domains.structured import recommend_movies, redundancy
from ml.phase5_eval import (ARMS, BUDGETS, SNAPSHOT, content_match, diversity, evaluate, fixture,
                            grounded, percentile, relevance)

FILTERS = {"domain": "movie", "themes": []}


def film(key, **fields):
    return Media(item_key="movie:synthetic:" + key, title="Private title",
                 provenance=Provenance(SNAPSHOT), **fields)


def space(*pairs):
    return ExactVectors(SNAPSHOT, "fixture-1", "semantic", {m.item_key: v for m, v in pairs})


def rank(items, likes=(), channel=None, **kwargs):
    kwargs.setdefault("filters", FILTERS)
    kwargs.setdefault("excluded", [])
    kwargs.setdefault("share", 1 if channel else 0)
    return experiment(catalog=items, liked=likes, snapshot=SNAPSHOT, channel=channel, **kwargs)


def proof(slate, marks=()):
    keys = frozenset(slate.likes).union(d.item.item_key for d in slate.decisions)
    return project(slate, snapshot=SNAPSHOT, allowed_keys=keys,
                   active_likes=frozenset(slate.likes), annotations=marks)


def mark(m, dim, value, origin="extracted"):
    return Annotation(m.item_key, SNAPSHOT, dim, value, origin, "span-1", "test-1")


class Phase5Ranking(unittest.TestCase):
    def test_structured_parity_including_cold_and_mmr(self):
        items, people, *_ = fixture(users=1)
        for budget in BUDGETS:
            for diverse in (False, True):
                with self.subTest(budget=budget, diverse=diverse):
                    likes = people[0][0][:budget]
                    expected = recommend_movies(catalog=lambda: items, liked=likes, filters=FILTERS, limit=10,
                                                seed=json.dumps(FILTERS, sort_keys=True), excluded=[],
                                                diversify=diverse)
                    slate = rank(reversed(items), likes, diversify=diverse)
                    self.assertEqual(slate.rows, expected)
                    self.assertEqual(slate.selection == "cold-start-1", not budget)

    def test_multi_interest_cosine_ties_and_undo(self):
        a, b, x, y = map(film, "abxy")
        index = space((a, [2, 0]), (b, [0, 3]), (x, [0, 4]), (y, [1, 1]))
        slate = rank([y, x], [b, a, a], index)
        self.assertEqual([d.neighbour.reference_key for d in slate.decisions], [b.item_key, a.item_key])
        self.assertEqual(slate.rows, rank([x, y], [a, b], index).rows)
        self.assertEqual(rank([y, x], [a], index).rows[0]["item_key"], y.item_key)
        cold = rank([x, y], [], index)
        self.assertEqual(cold.rows, rank([x, y]).rows)
        self.assertTrue(all(not grounded(row) for row in proof(cold)))

    def test_filters_before_retrieval(self):
        like = film("l")
        ok = film("ok", genres=("Café",), minutes=90)
        avoid = replace(ok, item_key="movie:synthetic:avoid", tags=("horror",))
        watched = replace(ok, item_key="movie:synthetic:watched")
        items = [like, ok, ok, watched, avoid, film("none"), film("other", genres=("A",), minutes=50)]
        items += [film(str(n), genres=ok.genres, minutes=n) for n in (0, 91, None)]

        class Probe:
            kind, version, snapshot = "semantic", "probe-1", SNAPSHOT

            def recall(self, references, eligible):
                self.eligible = eligible
                return [Neighbour(ok.item_key, like.item_key, 1)]

        probe = Probe()
        filters = dict(FILTERS, themes=[" Cafe\u0301 "], max_minutes=90)
        slate = rank(items, [like], probe, avoided=["horror"], filters=filters, excluded=[watched.item_key])
        self.assertEqual(probe.eligible, {ok.item_key})
        self.assertEqual(slate.rows[0]["evidence"], ["Café"])
        self.assertEqual(proof(slate)[0]["filters"]["matched"], ["Café"])
        self.assertFalse(grounded(proof(slate)[0]))

    def test_no_signal_and_partial_coverage(self):
        a, x, y = (film(k, genres=("A",)) for k in "axy")
        index = space((a, [1]), (x, [-1]))
        self.assertEqual(rank([x, y], [a], index).selection, "cold-start-1")
        self.assertEqual(rank([x, y], [a], index, share=.5).rows, rank([x, y], [a]).rows)
        partial = rank([x, y], [a], space((a, [1]), (x, [1])), share=.5)
        self.assertEqual(partial.decisions[1].share, .5)
        self.assertIsNone(partial.decisions[1].neighbour)
        self.assertEqual(rank([], [a], index).selection, "empty")

    def test_bad_vectors_or_experiment(self):
        x, y = film("x"), film("y")
        for bad in ([0], [], [True], [math.nan], [math.inf], [1, 0]):
            with self.assertRaises(ValueError):
                space((x, [1]), (y, bad))
        for weight in (True, math.nan, -.1, 1.1, 0):
            with self.assertRaises(ValueError):
                rank([x], [y], space(), share=weight)
        with self.assertRaises(ValueError):
            rank([x], [y], replace(space(), snapshot="synthetic-other"))
        with self.assertRaises(ValueError):
            rank([x], [y], share=.3)

    def test_foreign_or_conflicting_records(self):
        x = film("x")
        for wrong in (replace(x, title="Other"), replace(x, provenance=Provenance("synthetic-other")),
                      replace(x, item_key="movie:other:x"), replace(x, item_key="anime:synthetic:x")):
            with self.assertRaises(ValueError):
                rank([x, wrong])
            with self.assertRaises(ValueError):
                rank([x], [wrong])

    def test_untrusted_retrieval(self):
        x, y = film("x"), film("y")

        class Bad:
            kind, version, snapshot = "semantic", "bad-1", SNAPSHOT

            def recall(self, references, eligible):
                return [self.pair]

        index = Bad()
        for pair in (Neighbour("other", y.item_key, 1), Neighbour(x.item_key, "other", 1),
                     Neighbour(x.item_key, y.item_key, math.nan), Neighbour(x.item_key, y.item_key, 2)):
            index.pair = pair
            with self.assertRaises(ValueError):
                rank([x], [y], index)

    def test_mmr_penalty_and_family(self):
        a, x, y, z = (film(k, genres=("A",), family_id="s" if k in "xy" else None) for k in "axyz")
        slate = rank([x, z, y], [a], diversify=True)
        self.assertEqual([d.item for d in slate.decisions], [x, z])
        self.assertEqual(slate.rows[1]["score"], .5)
        self.assertAlmostEqual(proof(slate)[1]["selection"]["mmr_penalty"],
                               slate.decisions[0].relevance / 3 * redundancy(x, z))


class EvidenceTests(unittest.TestCase):
    def setUp(self):
        self.a = film("a", genres=("A",), creators=("C",), studios=("S",), family_id="series")
        self.b = film("b", genres=("A",))
        self.x = replace(self.a, item_key="movie:synthetic:x", description="Private synopsis")
        self.index = space((self.a, [0, 1]), (self.b, [1, 0]), (self.x, [1, 0]))
        self.slate = rank([self.x], [self.a, self.b], self.index, share=.25)

    def test_per_channel_causes_and_sum(self):
        data = proof(self.slate)[0]
        a, b = data["ranking"]["factors"]
        self.assertEqual([a["reference_key"], b["reference_key"]], [self.a.item_key, self.b.item_key])
        self.assertEqual(a["repetition_sources"]["A"], [self.a.item_key, self.b.item_key])
        self.assertEqual(a["shared"], dict(genres=["A"], studios=["S"], creators=["C"], family_id="series"))
        self.assertAlmostEqual(sum(a["contributions"].values()) + b["contributions"]["cosine"],
                               self.slate.rows[0]["score"])
        self.assertNotIn("Private", json.dumps(data, allow_nan=False))
        self.assertFalse(data["comparisons"])

    def test_annotations_need_two_sides_and_do_not_change_ranking(self):
        marks = [mark(self.a, d, "first", "fact") for d in DIMENSIONS]
        self.assertFalse(proof(self.slate, marks)[0]["comparisons"])
        marks.extend(mark(self.x, d, "second" if d == "pacing" else "first") for d in DIMENSIONS)
        data = proof(self.slate, marks)[0]
        self.assertEqual(data["ranking"], proof(self.slate)[0]["ranking"])
        self.assertEqual(len(data["comparisons"]), len(DIMENSIONS))
        for c in data["comparisons"]:
            self.assertEqual(c["use"], "display_only")
            self.assertEqual(c["confidence"], ["text_supported", "recorded"])
            self.assertEqual(c["relation"] == "different", c["dimension"] == "pacing")

    def test_cosine_and_model_inference_are_insufficient(self):
        slate = rank([self.x], [self.b], self.index)
        marks = [mark(m, "mood", "sad", "inferred") for m in (self.x, self.b)]
        self.assertFalse(grounded(proof(slate)[0]))
        self.assertFalse(content_match(proof(slate, marks)[0]))
        self.assertFalse(grounded(proof(slate, marks)[0]))

    def test_revoke_an_input_or_change_version(self):
        all_keys = frozenset(m.item_key for m in (self.a, self.b, self.x))
        likes = frozenset(self.slate.likes)
        for key in all_keys:
            with self.assertRaises(ValueError):
                project(self.slate, snapshot=SNAPSHOT, allowed_keys=all_keys - {key}, active_likes=likes)
        with self.assertRaises(ValueError):
            project(self.slate, snapshot="synthetic-next", allowed_keys=all_keys, active_likes=likes)
        m = mark(self.a, "theme", "trust")
        for marks in ([replace(m, snapshot="synthetic-next")], [m, replace(m, value="loss")]):
            with self.assertRaises(ValueError):
                proof(self.slate, marks)
        for fields in (dict(origin="guess"), dict(dimension="plot"), dict(value="free text")):
            with self.assertRaises(ValueError):
                replace(m, **fields)

    def test_undo_even_when_the_title_is_still_visible(self):
        with self.assertRaises(ValueError):
            project(self.slate, snapshot=SNAPSHOT, active_likes=frozenset([self.a.item_key]),
                    allowed_keys=frozenset(m.item_key for m in (self.a, self.b, self.x)))
        with self.assertRaises(TypeError):
            self.slate.filters["themes"] = ["B"]

    def test_weak_signals_cannot_explain_preference(self):
        x, a = (film(k, release_year=2010, minutes=100) for k in "xa")
        slate = rank([x], [a])
        marks = [mark(m, "theme", "rescue") for m in (x, a)]
        self.assertGreater(slate.decisions[0].relevance, 0)
        self.assertFalse(grounded(proof(slate, marks)[0]))


class EvalTests(unittest.TestCase):
    def test_metrics(self):
        self.assertEqual(relevance(["x"], {"x"}), (1, 1))
        self.assertEqual(relevance(["x"] * 10 + ["y"], {"y"}), (0, 0))
        self.assertAlmostEqual(relevance(["x", "y"], {"y"})[0], 1 / math.log2(3))
        self.assertEqual(percentile(list(range(1, 21)), .95), 19)
        self.assertIsNone(diversity([film("x")]))
        self.assertEqual(diversity([film(k, genres=(k,)) for k in "xy"]), 1)

    def test_repeatability_and_budgets(self):
        def run():
            return [{k: v for k, v in r.items() if k not in ("p50", "p95")} for r in evaluate(users=2)]
        results = run()
        self.assertEqual(results, run())
        self.assertEqual(len(results), len(BUDGETS) * len(ARMS))
        self.assertTrue(all(r["cold"] == 2 and not r["evidence"] for r in results if r["budget"] == 0))
