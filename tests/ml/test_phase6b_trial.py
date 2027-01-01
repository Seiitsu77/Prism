"""Replay only the fixed Phase 6B fixture. No model, session store or service."""

import json
import random
import unittest
from dataclasses import replace
from unittest.mock import patch

from backend.domains.evidence_v3 import project
from backend.domains.media import Provenance
from backend.domains.structured import recommend_movies
from ml import phase6b_trial as trial

KEY = "movie:synthetic:"
LIKE = KEY + "f2"
INITIAL = dict(liked=["f2"], max_minutes=110, taste=False, tonight=False, evidence=True)
BOTH = dict(INITIAL, taste=True, tonight=True)


def row(result, code):
    return result["rows"][result["order"].index(code)]


class TrialTests(unittest.TestCase):
    def test_six_states_and_positive_contributions(self):
        # taste, tonight, source, order, positive cosine, rows with comparisons
        cases = [
            (False, False, True,  ["b1", "b2", "b3", "b5"], [], 3),
            (False, True,  True,  ["b2", "b3"], [], 2),
            (True,  False, True,  ["b1", "b3", "b2", "b5"], ["b1", "b3"], 3),
            (True,  True,  True,  ["b3", "b2"], ["b3"], 2),
            (True,  True,  False, [], [], 0),
            (True,  False, False, ["b1", "b2", "b3", "b5"], [], 0),
        ]
        for i, (taste, tonight, evidence, order, positive, coverage) in enumerate(cases):
            with self.subTest(state=i):
                state = dict(INITIAL, taste=taste, tonight=tonight, evidence=evidence)
                result = trial.run_trial(state)
                self.assertEqual(set(result), {"snapshot", "order", "likes", "rows"})
                self.assertEqual(result["snapshot"], "synthetic-prism-6b-v1")
                self.assertEqual(result["likes"], [LIKE])
                self.assertEqual(result["order"], order)
                self.assertEqual([r["item_key"] for r in result["rows"]], [KEY + k for k in order])
                self.assertEqual(sum(bool(r["comparisons"]) for r in result["rows"]), coverage)
                for rank, code in enumerate(order, 1):
                    r = row(result, code)
                    self.assertEqual(r["selection"]["rank"], rank)
                    self.assertEqual(r["filters"]["minutes"], 98)
                    self.assertEqual(r["filters"]["max_minutes"], 110)
                    self.assertNotIn("tonight", r["filters"])
                    ranking = r["ranking"]
                    self.assertEqual(ranking["effective_share"], .5 if positive else 0)
                    factors = ranking["factors"]
                    self.assertEqual([f["channel"] for f in factors],
                                     ["structured", "semantic"] if code in positive else ["structured"])
                    self.assertEqual(set(factors[0]["contributions"]), {"genres", "repetition", "year", "minutes"})
                    if code in positive:
                        self.assertEqual(factors[1]["contributions"], {"cosine": .5})
                        self.assertEqual(factors[1]["space"], "trial-narrative-v1")
                    self.assertTrue(all(f["reference_key"] == LIKE for f in factors))
                    parts = [v for f in factors for v in f["contributions"].values()]
                    self.assertTrue(all(v > 0 for v in parts))
                    self.assertAlmostEqual(sum(parts), ranking["relevance"])
                    dims = {"pacing", "narrative"} if evidence and code != "b5" else set()
                    self.assertEqual({c["dimension"] for c in r["comparisons"]}, dims)
                    for c in r["comparisons"]:
                        self.assertEqual(c["use"], "display_only")
                        for side, key in (("candidate", code), ("reference", "f2")):
                            self.assertEqual(c[side]["locator"], key + "." + c["dimension"])
                            self.assertEqual(c[side]["origin"], "fact")
                            self.assertEqual(c[side]["method_version"], "editorial-6b-v1")

    def test_raw_projection_and_repeatability(self):
        state = json.loads(json.dumps(BOTH))
        with (patch.object(trial, "project", wraps=project) as call,
              patch.object(trial, "experiment", wraps=trial.experiment) as rank):
            result = trial.run_trial(state)
        call.assert_called_once()
        inputs = rank.call_args.kwargs
        self.assertEqual(inputs["filters"], dict(domain="movie", themes=[], max_minutes=110))
        self.assertCountEqual([m.external_id for m in inputs["catalog"]], ["b2", "b3", "b4"])
        self.assertEqual(inputs["channel"].vectors, {LIKE: (1, 0), KEY + "b2": (0, 1), KEY + "b3": (1, 0)})
        slate = call.call_args.args[0]
        self.assertEqual(result["likes"], sorted(slate.likes))
        expected = project(slate, snapshot=trial.SNAPSHOT, active_likes=frozenset([LIKE]),
                           allowed_keys=frozenset(m.item_key for m in trial._CATALOG), annotations=trial._NOTES)
        self.assertEqual(result["rows"], expected)
        self.assertEqual(json.loads(json.dumps(result)), trial.run_trial(BOTH))
        self.assertEqual(state, BOTH)
        result["rows"].clear()
        self.assertEqual(len(trial.run_trial(state)["rows"]), 2)

    def test_narrative_only_swap_and_shuffle(self):
        swap = {"b2.narrative": "payoff", "b3.narrative": "chase"}
        notes = [replace(n, value=swap.get(n.locator, n.value)) for n in trial._NOTES]
        fast = dict(BOTH, taste=False)
        self.assertEqual(trial._trial(fast, notes=notes)["order"], trial.run_trial(fast)["order"])
        swapped = trial._trial(BOTH, notes=notes)
        self.assertEqual(swapped["order"], ["b2", "b3"])
        self.assertEqual(row(swapped, "b2")["ranking"], row(trial.run_trial(BOTH), "b3")["ranking"])
        rng = random.Random(6)
        catalog, notes = list(trial._CATALOG), list(trial._NOTES)
        for state in (INITIAL, fast, dict(BOTH, tonight=False), BOTH):
            rng.shuffle(catalog)
            rng.shuffle(notes)
            self.assertEqual(trial._trial(state, catalog=catalog, notes=notes), trial.run_trial(state))

    def test_independent_permissions_for_candidate_and_reference(self):
        for locator in ("b3.narrative", "f2.narrative"):
            with self.subTest(locator=locator):
                visible = trial._trial(BOTH, revoked={(locator, "rank")})
                self.assertEqual(visible["order"], ["b2", "b3"])
                b3 = row(visible, "b3")
                self.assertEqual(b3["ranking"]["effective_share"], 0)
                self.assertEqual(b3["comparisons"], row(trial.run_trial(BOTH), "b3")["comparisons"])
                ranked = trial._trial(BOTH, revoked={(locator, "explain")})
                self.assertEqual(ranked["order"], ["b3", "b2"])
                self.assertEqual(row(ranked, "b3")["ranking"], row(trial.run_trial(BOTH), "b3")["ranking"])
                self.assertEqual([c["dimension"] for c in row(ranked, "b3")["comparisons"]], ["pacing"])
                self.assertNotIn(locator, json.dumps(ranked))
        self.assertEqual(trial._trial(BOTH, revoked={("b3.pacing", "filter")})["order"], ["b2"])
        hidden = trial._trial(BOTH, revoked={("b3.pacing", "explain")})
        self.assertEqual(hidden["order"], ["b3", "b2"])
        self.assertNotIn("b3.pacing", json.dumps(hidden))

    def test_no_vectors_and_whole_source_withdrawal(self):
        pacing = [n for n in trial._NOTES if n.dimension == "pacing"]
        with patch.object(trial, "ExactVectors", side_effect=AssertionError("unexpected channel")):
            self.assertEqual(trial._trial(BOTH, notes=pacing),
                             trial._trial(dict(BOTH, taste=False), notes=pacing))
            self.assertEqual(trial.run_trial(dict(BOTH, evidence=False))["rows"], [])
            fallback = trial.run_trial(dict(BOTH, tonight=False, evidence=False))
            self.assertEqual(fallback, trial._trial(INITIAL, notes=[]))
            self.assertEqual(trial._trial(INITIAL, notes=pacing)["order"], fallback["order"])

    def test_conflicts_and_wrong_snapshot_rejected_before_retrieval(self):
        note = next(n for n in trial._NOTES if n.locator == "b3.narrative")
        film = next(m for m in trial._CATALOG if m.item_key == KEY + "b3")
        self.assertEqual(trial._trial(BOTH, notes=(*trial._NOTES, note)), trial.run_trial(BOTH))
        with patch.object(trial, "experiment", side_effect=AssertionError("stale inputs")):
            for bad in (replace(note, value="chase"), replace(note, snapshot="synthetic-old"),
                        replace(note, locator="b2.narrative"), replace(note, origin="inferred")):
                with self.assertRaises(ValueError):
                    trial._trial(BOTH, notes=(*trial._NOTES, bad))
            for bad in (replace(film, minutes=97), replace(film, provenance=Provenance("synthetic-old"))):
                with self.assertRaises(ValueError):
                    trial._trial(BOTH, catalog=(*trial._CATALOG, bad))

    def test_no_review_or_old_projection_input(self):
        for change in (dict(review="R9"), dict(taste="payoff"), dict(evidence=1), dict(liked=["b3"]),
                       dict(max_minutes=True), dict(rows=[]), dict(snapshot="synthetic-old")):
            with self.assertRaises(ValueError):
                trial.run_trial(dict(INITIAL, **change))

    def test_structured_path_unchanged(self):
        def baseline():
            filters = dict(domain="movie", themes=[], max_minutes=110)
            return recommend_movies(catalog=lambda: trial._CATALOG, filters=filters,
                                    liked=[trial._CATALOG[0]], limit=10, excluded=[])

        before = baseline()
        trial.run_trial(BOTH)
        self.assertEqual(baseline(), before)
        for state in (INITIAL, dict(BOTH, tonight=False, evidence=False)):
            self.assertEqual([(r["item_key"], r["ranking"]["relevance"]) for r in trial.run_trial(state)["rows"]],
                             [(r["item_key"], r["score"]) for r in before])


class _Session:
    """Trusted caller simulation only. One current request per in-memory session."""

    def __init__(self):
        self.state = dict(INITIAL)
        self.update()

    def update(self, **changes):
        self.state.update(changes)
        self.pending = self.current = None

    def clear(self):
        self.update(taste=False, tonight=False)

    def request(self):
        self.pending = object()
        return self.pending, trial.run_trial(self.state)

    def accept(self, token, result):
        if token is None or token is not self.pending or result != trial.run_trial(self.state):
            return False
        self.pending = None
        self.current = result
        return True


class CallerTests(unittest.TestCase):
    def test_undo_one_or_both_and_clear(self):
        session = _Session()
        for changes in (dict(taste=False), dict(tonight=False), dict(taste=False, tonight=False)):
            session.update(**BOTH)
            self.assertTrue(session.accept(*session.request()))
            session.update(**changes)
            self.assertIsNone(session.current)
            self.assertTrue(session.accept(*session.request()))
            self.assertEqual(session.current, trial.run_trial(dict(BOTH, **changes)))
        session.update(taste=True, tonight=True, evidence=False)
        session.clear()
        self.assertIsNone(session.current)
        self.assertIsNone(session.pending)
        self.assertEqual(session.state, dict(INITIAL, evidence=False))

    def test_like_withdrawal_has_no_implicit_recovery(self):
        session = _Session()
        session.update(**BOTH)
        old = session.request()
        session.update(liked=[])
        self.assertFalse(session.accept(*old))
        with patch.object(trial, "ExactVectors", side_effect=AssertionError("Like withdrawn")):
            self.assertTrue(session.accept(*session.request()))
        cold = session.current
        self.assertEqual(cold["likes"], [])
        self.assertCountEqual(cold["order"], ["b2", "b3"])
        self.assertNotIn(LIKE, json.dumps(cold))
        for r in cold["rows"]:
            self.assertEqual(r["selection"]["method"], "cold-start-1")
            self.assertEqual(r["ranking"]["factors"], [])
            self.assertEqual(r["comparisons"], [])
        session.clear()
        self.assertEqual(session.state, dict(INITIAL, liked=[]))

    def test_expiry_cross_session_and_out_of_order(self):
        session, other = _Session(), _Session()
        session.update(**BOTH)
        old = session.request()
        other.request()
        self.assertFalse(other.accept(*old))
        self.assertEqual(other.state, INITIAL)
        session.clear()  # trusted expiry event
        self.assertEqual(session.state, INITIAL)
        self.assertFalse(session.accept(*old))
        session.update(taste=True, tonight=True)  # fresh confirmations, identical output
        latest = session.request()
        self.assertEqual(old[1], latest[1])
        self.assertFalse(session.accept(*old))
        self.assertTrue(session.accept(*latest))
        self.assertFalse(session.accept(*latest))

    def test_same_order_does_not_authorize_old_rows(self):
        session = _Session()
        token, before = session.request()
        session.update(taste=True, evidence=False)
        current, after = session.request()
        self.assertEqual(before["order"], after["order"])
        self.assertFalse(session.accept(token, before))
        self.assertFalse(session.accept(current, before))
        self.assertFalse(session.accept(current, dict(after, snapshot="synthetic-old")))
        self.assertTrue(session.accept(current, after))
        self.assertTrue(all(not r["comparisons"] for r in session.current["rows"]))
