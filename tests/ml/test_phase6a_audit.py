"""Acceptance checks for the isolated synthetic work-matching audit."""

import json
import random
import unittest
from dataclasses import replace
from unittest.mock import patch

from ml import phase6a_audit as module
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

    def test_c5_similar_independent_reviews_do_not_merge(self):
        first = self.rows[0]
        for number, text in ((515, first.body), (516, first.body + "！")):
            other = replace(first, delivery=number - 500, upstream=number, body=text)
            grants = {**self.grants, other.record_id: "aggregate"}
            report = audit([first, other], grants)
            self.assertEqual(report["summary"]["community_per_film"]["F1"], 2)
            self.assertEqual(report["summary"]["community_coverage"]["films"], 1)
            state = module.AuditState()
            audit([other], grants, state=state)
            self.assertEqual(audit([first], grants, state=state), report)
            repeated = audit([first, other], grants, state=state)
            self.assertEqual(repeated["summary"]["uses"]["community_experience"], 2)
            self.assertNotIn("author", json.dumps(repeated))
        unreviewed = replace(first, upstream=517)
        self.assertFalse(audit([unreviewed], {unreviewed.record_id: "aggregate"})["cases"][0]["uses"])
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

    def test_edited_session_text_requires_fresh_review(self):
        personal = self.rows[8]
        for changes in (
            dict(confirmed=False), dict(body="不喜欢伏笔回收"),
            dict(body="喜欢伏笔回收"), dict(body="今晚不想看慢热的"),
        ):
            self.assertEqual(audit([replace(personal, **changes)], self.grants)["cases"][0]["uses"], [])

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


class ReplayTests(unittest.TestCase):
    def setUp(self):
        self.rows, self.grants = fixture()
        self.first, self.personal, self.plot = self.rows[0], self.rows[8], self.rows[9]

    def test_c1_cross_batch_conflict_cannot_be_replayed_away(self):
        altered = replace(self.rows[1], body="虚构改写")
        for left, right in ((self.first, altered), (altered, self.first)):
            state = module.AuditState()
            audit([left], self.grants, state=state)
            for batch in ([right], [self.first], [right, left], []):
                result = audit(batch, self.grants, state=state)
                self.assertEqual(result["summary"]["statuses"], {"quarantined": 1})
                self.assertTrue(all(not c["uses"] and not c["work"] for c in result["cases"]))
                self.assertEqual(result["summary"]["community_per_film"]["F1"], 0)

    def test_c2_single_changed_payload_cannot_inherit_grant(self):
        for changes in (dict(key="F5", year=2023), dict(body="虚构改写")):
            with self.subTest(fields=tuple(changes)):
                report = audit([replace(self.first, **changes)], self.grants)
                self.assertEqual(report["summary"]["uses"]["community_experience"], 0)
                self.assertFalse(report["cases"][0]["work"])

    def test_c3_approval_is_per_record_and_per_choice(self):
        another = replace(self.personal, delivery=19, upstream=519, body="今晚不想看慢热的")
        copied = {**self.grants, another.record_id: self.grants[self.personal.record_id]}
        self.assertEqual(audit([another], copied)["cases"][0]["uses"], [])
        for selected in (["session_preference"], ["tonight_constraint"],
                         ["session_preference", "tonight_constraint"], []):
            with self.subTest(selected=selected):
                grants = {**self.grants, self.personal.record_id: frozenset(selected)}
                rows = audit([self.personal, another], grants)["cases"]
                self.assertEqual([r["uses"] for r in rows], [selected, []])
        self.assertEqual(audit([self.personal], {})["cases"][0]["uses"], [])

    def test_c3_update_then_revoke_within_one_stream(self):
        state = module.AuditState()
        new = replace(self.personal, delivery=19, upstream=519, body="今晚不想看慢热的")
        initial = audit([self.personal], self.grants, state=state)
        self.assertEqual(len(initial["cases"][0]["uses"]), 2)
        single = {self.personal.record_id: frozenset({"session_preference"})}
        updated = audit([new], single, state=state)
        self.assertEqual([c["uses"] for c in updated["cases"]], [["session_preference"], []])
        self.assertEqual(updated["summary"]["uses"]["tonight_constraint"], 0)
        self.assertEqual(audit([], {}, state=state)["summary"]["uses"]["session_preference"], 0)
        self.assertFalse(any(audit([], self.grants, state=state)["summary"]["uses"].values()))
        self.assertFalse(audit([self.personal], {self.personal.record_id: "session"})["cases"][0]["uses"])

    def test_c4_display_is_bound_to_attribution_work_and_spoiler(self):
        for changes in (dict(key="F5", year=2023, attribution="虚构资料馆 · 纸上轨道 · v1"),
                        dict(attribution="另一个署名"), dict(spoiler=False), dict(body="虚构改写")):
            with self.subTest(fields=tuple(changes)):
                case = audit([replace(self.plot, **changes)], self.grants)["cases"][0]
                self.assertNotIn("display", case)
                self.assertEqual(case["uses"], [])
                state = module.AuditState()
                audit([self.plot], self.grants, state=state)
                audit([replace(self.plot, **changes)], self.grants, state=state)
                result = audit([self.plot], self.grants, state=state)
                self.assertFalse(any("display" in r for r in result["cases"]))

    def test_unordered_revisions_stay_blocked_across_batches(self):
        other = replace(self.first, delivery=21, revision=2)
        grants = {**self.grants, other.record_id: "aggregate"}
        for left, right in ((self.first, other), (other, self.first)):
            state = module.AuditState()
            audit([left], grants, state=state)
            result = audit([right], grants, state=state)
            self.assertEqual(result, audit([left, right], grants))
            self.assertEqual(result["summary"]["statuses"], {"revision_review": 2})
            self.assertEqual(result["summary"]["uses"]["community_experience"], 0)

    def test_unlicensed_third_party_body_is_never_accessed(self):
        third = self.rows[7]
        rows = [third, replace(third, delivery=18, body="未许可的合成正文")]
        get = SyntheticRecord.__getattribute__

        def guard(record, name):
            if name == "body" and record.source == "synth-third-party":
                raise AssertionError("third-party body read")
            return get(record, name)

        with patch.object(SyntheticRecord, "__getattribute__", guard):
            result = audit(rows, self.grants)
            self.assertTrue(all(not c["uses"] for c in result["cases"]))
            state = module.AuditState()
            for row in rows:
                audit([row], {third.record_id: "aggregate"}, state=state)
            self.assertEqual(audit([], {}, state=state), result)
