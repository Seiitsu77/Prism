"""Synthetic 6C contract, stable partition and permission checks. Run as a module for the matrix."""

import hashlib
import json
import random
import unittest
from copy import deepcopy
from dataclasses import replace
from unittest.mock import patch

from ml import phase6b_trial as base
from ml import phase6c_trial as trial

# SHA-256 of all 16 complete 6B objects, measured at 01dca25 before adding 6C.
FROZEN = "6fb4c7d42e44c7ef8ede0aee9825029b4d85e1e41e350bd74dfbc254da01effa"
CODES = tuple(format(n, "04b") for n in range(16))
FILMS = {f.id: f for f in base._FILMS}


def state(code):
    like, taste, tonight, evidence = (bit == "1" for bit in code)
    return dict(liked=["f2"] if like else [], max_minutes=110, taste=taste, tonight=tonight, evidence=evidence)


def violations(request, order):
    return sum(code == "f2" or FILMS[code].minutes > request["max_minutes"]
               or (request["tonight"] and (not request["evidence"] or FILMS[code].pacing != "fast"))
               for code in order)


def matrix():
    """Print only the synthetic comparison, never include diagnostic fields in the handoff."""
    def display(codes):
        return ", ".join(codes) or "-"

    for code in CODES:
        request = state(code)
        for variant in ("control", "direct"):
            result = trial.run_trial(request, variant)
            before, after = result["base"]["order"], result["order"]
            yield (code, variant, display(sorted(set(after))), display(before), display(after),
                   display(result["matches"]), display(before[:1]) + " -> " + display(after[:1]),
                   str(violations(request, after)))


class ReplayTests(unittest.TestCase):
    def test_frozen_baseline_and_all_32_pairs(self):
        frozen = {code: base.run_trial(state(code)) for code in CODES}
        data = json.dumps(frozen, sort_keys=True, allow_nan=False).encode()
        self.assertEqual(hashlib.sha256(data).hexdigest(), FROZEN)
        expected = {"0111": ["b3"], "0101": ["b3", "b1"]}
        changes = set()
        for code in CODES:
            for variant in ("control", "direct"):
                with self.subTest(code=code, variant=variant):
                    request = state(code)
                    result = trial.run_trial(request, variant)
                    self.assertEqual(request, state(code))
                    self.assertEqual(result, json.loads(json.dumps(result, allow_nan=False)))
                    self.assertEqual(set(result), {"snapshot", "variant", "base", "order", "matches"})
                    self.assertEqual(result["snapshot"], "synthetic-prism-6b-v1")
                    self.assertEqual(result["variant"], variant)
                    self.assertEqual(result["base"], frozen[code])
                    before, after = frozen[code]["order"], result["order"]
                    self.assertIsNot(after, result["base"]["order"])
                    self.assertCountEqual(after, before)
                    self.assertEqual(violations(request, after), 0)
                    hits = expected.get(code, []) if variant == "direct" else []
                    self.assertEqual(result["matches"], hits)
                    self.assertEqual([k for k in before if k in hits], hits)
                    self.assertEqual(after, hits + [k for k in before if k not in hits])
                    if after != before:
                        changes.add((code, variant))
                        self.assertEqual(min(before.index(k) for k in hits), 1 if code == "0111" else 2)
                        self.assertEqual(after[0], hits[0])
        self.assertEqual(changes, {("0111", "direct"), ("0101", "direct")})

    def test_withdrawals_and_repeat_confirmation(self):
        request = state("1111")
        reference = trial.run_trial(request, "direct")
        self.assertTrue(reference["base"]["likes"])
        self.assertIn("semantic", [f["channel"] for f in reference["base"]["rows"][0]["ranking"]["factors"]])
        request["liked"] = []
        direct = trial.run_trial(request, "direct")
        self.assertEqual(direct["order"], reference["order"])
        self.assertEqual(direct["matches"], ["b3"])
        self.assertNotIn(base._REFERENCE, json.dumps(direct))
        request["taste"] = False
        self.assertEqual(trial.run_trial(request, "direct")["order"], ["b2", "b3"])
        request["taste"] = True
        self.assertEqual(trial.run_trial(request, "direct"), direct)
        request["evidence"] = False
        self.assertEqual(trial.run_trial(request, "direct")["order"], [])
        request["tonight"] = False
        relaxed = trial.run_trial(request, "direct")
        self.assertEqual(relaxed["order"], ["b5", "b2", "b3", "b1"])
        self.assertEqual(relaxed["base"]["likes"], [])
        self.assertEqual(relaxed["matches"], [])

    def test_no_reference_annotations_or_vectors_in_cold_start(self):
        original = base._reviewed

        def candidates_only(notes, items):
            self.assertNotIn(base._REFERENCE, {n.item_key for n in notes})
            return original(notes, items)

        with (patch.object(base, "_reviewed", side_effect=candidates_only),
              patch.object(base, "ExactVectors", side_effect=AssertionError("cold vector"))):
            for variant in ("control", "direct"):
                result = trial.run_trial(state("0111"), variant)
                for row in result["base"]["rows"]:
                    self.assertEqual(row["ranking"]["factors"], [])
                    self.assertEqual(row["comparisons"], [])
                    self.assertEqual(row["selection"]["method"], "cold-start-1")

    def test_reject_bad_state_or_variant(self):
        for change in (dict(liked=["f2", "f2"]), dict(liked=["b3"]), dict(liked=None),
                       dict(taste=1), dict(tonight="fast"), dict(evidence=None), dict(max_minutes=111),
                       dict(max_minutes=110.0), dict(review="payoff"), dict(variant="direct")):
            with self.assertRaises(ValueError):
                trial.run_trial(dict(state("0111"), **change), "direct")
        for variant in ("", "Direct", None, [], False):
            with self.assertRaises(ValueError):
                trial.run_trial(state("0111"), variant)
        with self.assertRaises(ValueError):
            trial.run_trial({}, "direct")

    def test_reject_inconsistent_base(self):
        request = state("0111")
        valid = base.run_trial(request)
        for broken in (None, {}, dict(valid, snapshot="synthetic-old"), dict(valid, likes=[base._REFERENCE]),
                       dict(valid, order=["b3", "b3"]), dict(valid, order=["b3", "b2"]),
                       dict(valid, order=["b2"], rows=valid["rows"][:1]),
                       dict(valid, rows=valid["rows"] * 2)):
            with patch.object(base, "_trial", return_value=broken), self.assertRaises(ValueError):
                trial.run_trial(request, "direct")
        for change in (dict(version="old"), dict(snapshot="synthetic-old"), dict(selection={"rank": 2}),
                       dict(item_key="movie:other:b2")):
            broken = deepcopy(valid)
            broken["rows"][0].update(change)
            with patch.object(base, "_trial", return_value=broken), self.assertRaises(ValueError):
                trial.run_trial(request, "direct")


class CounterfactualTests(unittest.TestCase):
    def test_label_swap_title_and_permutation(self):
        request = state("0111")
        original = trial.run_trial(request, "direct")
        swap = {"b2.narrative": "payoff", "b3.narrative": "chase"}
        notes = [replace(n, value=swap.get(n.locator, n.value)) for n in base._NOTES]
        changed = trial._trial(request, "direct", notes=notes)
        self.assertEqual(changed["base"], original["base"])
        self.assertEqual(changed["matches"], ["b2"])
        self.assertEqual(changed["order"], ["b2", "b3"])
        self.assertEqual(trial._trial(request, "control", notes=notes), trial.run_trial(request, "control"))
        rng = random.Random(6)
        catalog = [replace(m, title="payoff") for m in base._CATALOG]
        notes = list(base._NOTES)
        for code in ("0111", "0101"):
            rng.shuffle(notes)
            rng.shuffle(catalog)
            self.assertEqual(trial._trial(state(code), "direct", catalog=catalog, notes=notes),
                             trial.run_trial(state(code), "direct"))

    def test_all_none_unknown_and_duplicate_notes(self):
        request = state("0111")
        for label, hits in (("payoff", ["b2", "b3"]), ("chase", [])):
            notes = [replace(n, value=label) if n.dimension == "narrative" else n for n in base._NOTES]
            result = trial._trial(request, "direct", notes=notes * 2)
            self.assertEqual(result["matches"], hits)
            self.assertEqual(result["order"], result["base"]["order"])
        missing = [n for n in base._NOTES if n.locator != "b3.narrative"]
        self.assertEqual(trial._trial(request, "direct", notes=missing)["matches"], [])
        partial = trial._trial(state("0101"), "direct", notes=missing)
        self.assertEqual(partial["matches"], ["b1"])
        self.assertEqual(partial["order"], ["b1", "b5", "b2", "b3"])
        empty = trial._trial(state("0101"), "direct", notes=[])
        self.assertEqual(empty["matches"], [])
        self.assertEqual(empty["order"], empty["base"]["order"])

    def test_rank_explain_filter_and_source_are_independent(self):
        def revoke(locator, purpose):
            return trial._trial(state("0111"), "direct", revoked={(locator, purpose)})

        visible = revoke("b3.narrative", "rank")
        self.assertEqual(visible["matches"], [])
        self.assertEqual(visible["order"], ["b2", "b3"])
        hidden = revoke("b3.narrative", "explain")
        self.assertEqual(hidden["matches"], ["b3"])
        self.assertEqual(hidden["order"], ["b3", "b2"])
        self.assertNotIn("b3.narrative", json.dumps(hidden))
        blocked = revoke("b3.pacing", "filter")
        self.assertEqual(blocked["matches"], [])
        self.assertEqual(blocked["order"], ["b2"])
        self.assertEqual(trial._trial(state("0110"), "direct", notes=None)["order"], [])

    def test_reject_bad_catalog_or_untrusted_annotation(self):
        request = state("0111")
        film = base._CATALOG[1]
        old = replace(film, provenance=replace(film.provenance, snapshot="synthetic-old"))
        for catalog in (base._CATALOG[:-1], (*base._CATALOG, film), (base._CATALOG[0], old, *base._CATALOG[2:])):
            with self.assertRaises(ValueError):
                trial._trial(request, "direct", catalog=catalog)
        fact = next(n for n in base._NOTES if n.locator == "b3.narrative")
        for bad in (replace(fact, method_version="old"), replace(fact, snapshot="synthetic-old"),
                    replace(fact, origin="inferred"), replace(fact, locator="b2.narrative"),
                    replace(fact, value="chase"), replace(fact, item_key="movie:synthetic:foreign"), None):
            with self.assertRaises(ValueError):
                trial._trial(request, "direct", notes=(*base._NOTES, bad))


if __name__ == "__main__":
    for record in matrix():
        print("| " + " | ".join(record) + " |")
