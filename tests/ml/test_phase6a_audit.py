"""Acceptance checks for the isolated synthetic work-matching audit."""

import json
import random
import unittest
from dataclasses import replace
from unittest.mock import patch

from ml.phase6a_audit import SNAPSHOT, SyntheticRecord, audit, fixture


class ReviewAuditTests(unittest.TestCase):
    def setUp(self):
        self.rows, self.grants = fixture()
        self.report = audit(self.rows, self.grants)
        self.cases = {row["case"]: row for row in self.report["cases"]}

    def test_fixed_cases(self):
        summary = self.report["summary"]
        self.assertEqual(self.report["snapshot"], "prism-6a-synth-v1")
        self.assertEqual((summary["raw"], summary["unique_keys"], summary["duplicates"]), (10, 9, 1))
        self.assertEqual(summary["statuses"], dict(matched=4, ambiguous=2, conflict=1,
                                                   product_excluded=1, unmatched=1))
        self.assertEqual({k: v["work"] for k, v in self.cases.items() if v["work"]},
                         {"R1": "F1", "R8": "F5", "R9": "F2", "R10": "F1"})
        self.assertEqual(summary["identity_coverage"], dict(films=3, denominator=5))
        self.assertEqual(summary["community_coverage"], dict(films=1, denominator=5))
        self.assertEqual(summary["community_per_film"], dict(F1=1, F2=0, F3=0, F4=0, F5=0))
        self.assertEqual(self.cases["R2"]["duplicate_of"], "R1")
        for label, reason, candidates in (
            ("R3", "multiple_years", ["F1", "F2"]), ("R4", "same_year_title", ["F3", "F4"]),
            ("R5", "year_disagrees", []), ("R6", "bundle", []), ("R7", "no_candidate", []),
        ):
            result = self.cases[label]
            self.assertEqual((result["reason"], result["candidates"], result["uses"]), (reason, candidates, []))

    def test_disjoint_uses_and_spoiler(self):
        self.assertEqual(self.cases["R1"]["uses"], ["community_experience"])
        self.assertEqual(self.cases["R8"]["uses"], [])
        self.assertEqual(self.cases["R9"]["uses"], ["session_preference", "tonight_constraint"])
        self.assertEqual(self.cases["R10"]["uses"], ["work_fact"])
        self.assertEqual(self.cases["R10"]["display"],
                         {"attribution": "虚构资料馆 · 潮汐档案 · v1", "collapsed": True})
        self.assertEqual(self.report["summary"]["uses"],
                         dict(community_experience=1, work_fact=1, session_preference=1, tonight_constraint=1))
        wrong = audit(self.rows, {row.record_id: "aggregate" for row in self.rows})
        self.assertEqual(wrong["summary"]["community_per_film"], self.report["summary"]["community_per_film"])
        self.assertFalse(any(r["uses"] for r in wrong["cases"] if r["case"] != "R1"))

    def test_revocation_rebuilds_without_cached_uses(self):
        for index in (0, 8, 9):
            row = self.rows[index]
            remaining = dict(self.grants)
            del remaining[row.record_id]
            after = audit(self.rows, remaining)
            self.assertEqual(after["summary"]["identity_coverage"], dict(films=3, denominator=5))
            self.assertEqual(after["cases"][index]["uses"], [])
            self.assertNotIn("display", after["cases"][index])
            self.assertEqual(after, audit(reversed(self.rows), remaining))
            self.assertEqual(after["summary"]["community_coverage"]["films"], int(index != 0))
        denied = audit(self.rows, {})
        self.assertFalse(any(denied["summary"]["uses"].values()))
        self.assertNotIn("虚构资料馆", json.dumps(denied, ensure_ascii=False))
        self.assertEqual(audit(*fixture()), self.report)

    def test_no_text_normalization_without_grants(self):
        # Key-only identity checks need no text, even when a payload exists.
        with patch("ml.phase6a_audit.clean", side_effect=AssertionError("unexpected text access")):
            report = audit([self.rows[0], self.rows[8], self.rows[9]], {})
        self.assertEqual(report["summary"]["statuses"], {"matched": 3})
        self.assertFalse(any(report["summary"]["uses"].values()))

    def test_shuffle_and_repeated_batch(self):
        rows = list(self.rows)
        random.Random(606).shuffle(rows)
        self.assertEqual(audit(rows, self.grants), self.report)
        repeated = audit(rows + rows, self.grants)
        self.assertEqual(repeated, audit(reversed(rows + rows), self.grants))
        self.assertEqual(repeated["summary"], {**self.report["summary"], "raw": 20, "duplicates": 11})
        self.assertEqual(audit([], {})["summary"]["identity_coverage"], dict(films=0, denominator=5))

    def test_similar_independent_reviews_do_not_merge(self):
        first = self.rows[0]
        for text in (first.body, first.body + "！"):
            other = replace(first, delivery=15, upstream=515, body=text)
            report = audit([first, other], {**self.grants, other.record_id: "aggregate"})
            self.assertEqual(report["summary"]["community_per_film"]["F1"], 2)
            self.assertEqual(report["summary"]["community_coverage"]["films"], 1)
        other_source = replace(first, source="synth-third-party", delivery=16)
        self.assertEqual(audit([first, other_source], self.grants)["summary"]["unique_keys"], 2)

    def test_conflicting_revision_quarantines_every_delivery(self):
        first, duplicate = self.rows[:2]
        for conflict in (replace(first, body="另一条虚构评论"), replace(first, year=2019)):
            rows = [duplicate, replace(conflict, delivery=20), first]
            report = audit(rows, self.grants)
            self.assertEqual(report, audit(reversed(rows), self.grants))
            self.assertEqual(report["summary"]["statuses"], {"quarantined": 1})
            for case in report["cases"]:
                self.assertEqual(case["status"], "quarantined")
                self.assertFalse(case["work"] or case["uses"] or case["candidates"])
        next_version = replace(first, delivery=21, revision=2)
        versions = audit([first, next_version], self.grants)
        self.assertEqual(versions["summary"]["statuses"], {"revision_review": 2})
        self.assertFalse(versions["summary"]["uses"]["community_experience"])

    def test_only_verified_uncontested_keys_can_match(self):
        first = self.rows[0]
        for changes, reason in (
            (dict(namespace="other-synthetic"), "foreign_namespace"),
            (dict(key="F77"), "unknown_key"), (dict(title="Paper Orbit"), "title_disagrees"),
            (dict(edition="alternate"), "cut_not_verified"), (dict(minutes=118), "runtime_disagrees"),
            (dict(bundle=("F1", "F2")), "bundle"), (dict(verified=False, title="潮汐档案"), "verification_required"),
        ):
            with self.subTest(changes=changes):
                case = audit([replace(first, **changes)], self.grants)["cases"][0]
                self.assertEqual(case["reason"], reason)
                self.assertFalse(case["work"] or case["uses"])
        unique = replace(first, verified=False, title=" tide   ARCHIVE ")
        self.assertEqual(audit([unique], self.grants)["cases"][0]["candidates"], ["F1"])
        same_year = replace(self.rows[3], minutes=92)
        self.assertEqual(audit([same_year], {})["cases"][0]["candidates"], ["F3", "F4"])

    def test_confirmation_and_session_scope(self):
        personal = self.rows[8]
        for changes, expected in (
            (dict(confirmed=False), []), (dict(body="不喜欢伏笔回收"), []),
            (dict(body="喜欢伏笔回收"), ["session_preference"]),
            (dict(body="今晚不想看慢热的"), ["tonight_constraint"]),
        ):
            self.assertEqual(audit([replace(personal, **changes)], self.grants)["cases"][0]["uses"], expected)

    def test_no_raw_data_in_output_or_external_source_input(self):
        report = json.dumps(self.report, ensure_ascii=False)
        for row in self.rows:
            if row.body:
                self.assertNotIn(row.body, report)
            self.assertNotIn(row.source, report)
        self.assertNotIn("upstream", report)
        withheld = replace(self.rows[9], attribution="untrusted-credit")
        self.assertNotIn("untrusted-credit", json.dumps(audit([withheld], self.grants)))
        with self.assertRaises(ValueError):
            audit([{"namespace": SNAPSHOT}], {})
        with self.assertRaises(ValueError):
            SyntheticRecord(11, "external", 1)
        with self.assertRaises(ValueError):
            replace(self.rows[0], verified="yes")
