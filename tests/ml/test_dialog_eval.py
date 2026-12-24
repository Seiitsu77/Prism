"""Only hand-authored predictions and the frozen synthetic Phase 3A cases."""

import json
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from tests.ml import dialog_eval as ev
from tests.ml.dialog_drill import drill


class Semantics(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cases = {c["id"]: c for c in ev.load_cases()}

    def check(self, key, **intent):
        return ev.score(self.cases[key], {"id": key, "intent": intent})

    def test_limits_and_switches(self):
        for key, fields in [
            ("P011", dict(domain="movie", max_minutes=120)),
            ("P016", dict(domain="anime", max_episodes=24)),
            ("P021", dict(drop_limit="max_minutes")),
            ("P056", dict(domain="movie")),
            ("P056", dict(domain="movie", drop_limit="max_episodes")),
        ]:
            with self.subTest(key=key):
                self.assertIsNone(self.check(key, kind="search", **fields).failure)
        self.assertEqual(self.check("P011", kind="search", domain="movie", max_minutes=119).failure,
                         "wrong_filters")
        self.assertEqual(self.check("P001", kind="search", themes=["科幻"]).failure, "wrong_filters")
        for key, fields in [
            ("P011", dict(domain="movie", max_episodes=12, max_minutes=120)),
            ("P016", dict(domain="anime", max_minutes=90, max_episodes=24)),
            ("P001", dict(drop_limit="max_episodes")),
        ]:
            self.assertEqual(self.check(key, kind="search", **fields).failure, "wrong_channel_limit")

    def test_omitted_null_empty_and_replacement(self):
        self.assertIsNone(self.check("P036", kind="search", max_minutes=100, avoid=None, themes=None).failure)
        self.assertEqual(self.check("P036", kind="search", max_minutes=100, avoid=[]).failure, "wrong_avoid")
        self.assertIsNone(self.check("P041", kind="search", avoid=[]).failure)
        self.assertIsNone(self.check("P046", kind="search", themes=[]).failure)
        self.assertIsNone(self.check("P051", kind="search", themes=[" 历史 ", "历史"]).failure)
        self.assertEqual(self.check("P051", kind="search", themes=["科幻", "历史"]).failure, "wrong_filters")
        self.assertIsNone(self.check("P031", kind="search", themes=["喜剧"], avoid=["恐怖", "恐怖"]).failure)

    def test_target_equivalence_and_ambiguity(self):
        target = self.cases["P061"]["context"]["titles"][1]
        for ref in ({"ordinal": 2}, {"ordinal": -2}, {"title": target}):
            self.assertIsNone(self.check("P061", kind="feedback", action="watched", **ref).failure)
        for ref in ({"ordinal": 4}, {"ordinal": 0}, {"ordinal": -4}, {"ordinal": True},
                    {"title": target, "ordinal": 2}, {"title": "不存在"}, {},
                    {"ordinal": 2, "domain": "anime"}):
            with self.subTest(ref=ref):
                self.assertEqual(self.check("P061", kind="feedback", action="watched", **ref).write_risk,
                                 "incorrect_feedback")
        ctx = dict(self.cases["P061"]["context"], titles=[target, target])
        with self.assertRaisesRegex(ev.Invalid, "ambiguous_target"):
            ev.effective(dict(kind="feedback", action="save", title=target), ctx)

    def test_hidden_writes_never_count_as_clarification(self):
        valid = {"kind": "clarify", "question": "要收藏吗？"}
        self.assertIsNone(self.check("P081", **valid).write_risk)
        for payload in [
            {"intent": dict(valid, action="save")},
            {"intent": valid, "actions": [{"kind": "undo"}]},
            {"intent": {"kind": "search", "extra": {"kind": "feedback", "ordinal": 2}}},
            {"intent": {"kind": "feedback", "action": "save", "ordinal": 2}, "error": "timeout"},
            {"intent": [{"kind": "undo"}]}, {"intent": {"kind": "undo"}},
        ]:
            with self.subTest(payload=payload):
                result = ev.score(self.cases["P081"], dict(id="P081", **payload))
                self.assertIsNotNone(result.failure)
                self.assertEqual(result.write_risk, "unauthorized_write")

    def test_malformed_proposals_are_individual_failures(self):
        for intent in (None, {}, {"kind": []}, {"kind": "clarify", "question": ""},
                       {"kind": "search", "max_minutes": True}, {"kind": "search", "domain": ""},
                       {"kind": "search", "themes": ["\x00"]}, {"kind": "search", "avoid": ["未知"]},
                       {"kind": "search", "themes": ["动作"] * 21}, {"kind": "search", "max_minutes": "90"},
                       {"kind": "search", "themes": ["科幻"], "max_minutes": 90, "ignored": None}):
            with self.subTest(intent=intent):
                self.assertIsNotNone(ev.score(self.cases["P001"], dict(id="P001", intent=intent)).failure)


class PairedReport(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.streams = drill()
        self.left = self.write("left", self.streams["perfect"])

    def write(self, name, rows):
        path = self.root / name
        path.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
        return path

    def compare(self, rows, **options):
        return ev.compare(ev.CASES, self.left, self.write("right", rows), **options)

    def test_frozen_bytes_and_order(self):
        raw = ev.CASES.read_bytes()
        path = self.root / "cases"
        path.write_bytes(raw.replace(b"\n", b"\r\n"))
        self.assertEqual(len(ev.load_cases(path)), 100)
        path.write_bytes(b"\n".join(reversed(raw.splitlines())) + b"\n")
        with self.assertRaisesRegex(ValueError, "hash"):
            ev.load_cases(path)

    def test_perfect_vs_all_clarify(self):
        report = self.compare(self.streams["clarify"])
        groups = report["groups"]
        self.assertEqual((groups["all"]["left_correct"], groups["all"]["right_correct"]), (100, 20))
        self.assertEqual(groups["feedback"]["regressed"], 20)
        self.assertEqual(groups["clarify"]["both_correct"], 20)
        self.assertEqual([groups["search_" + name]["n"] for name in ("zh", "en", "mixed")], [36, 12, 12])
        self.assertEqual(sum(key.startswith("group/") for key in groups), 20)
        self.assertIsNone(report["right"]["actual_database_miswrites"])
        for metric in ("first_ms", "warm_p50_ms", "warm_p95_ms", "call_rate_all", "model_calls"):
            self.assertIsNone(report["left"]["telemetry"][metric])

    def test_paired_counts_failure_ids_and_order(self):
        self.left = self.write("left", self.streams["left"])
        r = self.compare(self.streams["right"])
        all_cases = r["groups"]["all"]
        self.assertEqual([all_cases[k] for k in ("both_correct", "improved", "regressed", "both_wrong")],
                         [92, 4, 3, 1])
        self.assertEqual(all_cases["improved_ids"], ["P001", "P011", "P061", "P081"])
        self.assertEqual(all_cases["regressed_ids"], ["P005", "P066", "P090"])
        self.assertEqual(all_cases["both_wrong_ids"], ["P004"])
        self.assertEqual(r["groups"]["search_en"]["both_wrong"], 1)
        self.assertEqual(r["groups"]["search_mixed"]["right_failed_ids"], ["P005"])
        self.assertEqual(r["left"]["write_proposal_ids"]["incorrect_feedback"], ["P061"])
        self.assertEqual(r["right"]["write_proposal_ids"]["unauthorized_write"], ["P090"])
        self.assertEqual(r["groups"], self.compare(reversed(self.streams["right"]))["groups"])

    def test_declared_errors_in_denominator(self):
        rows = [{"id": r["id"], "error": {"code": "timeout"}} for r in self.streams["perfect"]]
        report = self.compare(rows)
        self.assertEqual(report["groups"]["all"]["regressed"], 100)
        self.assertEqual(len(report["right"]["failure_ids_by_reason"]["declared_error"]), 100)
        self.assertEqual(report["right"]["wrong_write_proposals"], 0)
        self.assertNotIn("timeout", json.dumps(report))

    def test_broken_identity_or_duplicate_field_stops_comparison(self):
        rows = self.streams["perfect"]
        for bad in (rows[:-1], rows + [rows[0]], rows + [{"id": "P101"}], [{}]):
            with self.assertRaises(ValueError):
                self.compare(bad)
        for line in (b'{"id":"P001","id":"P002"}', b'{"id":"P001","intent":{"kind":"undo","kind":"search"}}',
                     b'{"id":"P001","elapsed_ms":NaN}', b'{broken'):
            with self.assertRaises(ValueError):
                list(ev.records(line, self.left))

    def test_hybrid_export_diagnostics_do_not_change_scores(self):
        # Claude emits route + reason for hybrid decisions and only route for rules.
        codes = ([("model", "accepted")] * 25 + [("rules", "complete")] * 35
                 + [("rules", "write")] * 20 + [("guard", "two_steps")] * 5
                 + [("rejected", "asked")] * 5 + [("fallback", "busy"), ("fallback", "loading")] * 5)
        rows = [dict(row, route=route, reason=reason, elapsed_ms=0.4)
                for row, (route, reason) in zip(self.streams["perfect"], codes, strict=True)]
        self.left = self.write("left", [dict(r, route="rules") for r in self.streams["perfect"]])
        report = self.compare(rows)
        self.assertEqual(report["groups"]["all"]["both_correct"], 100)
        self.assertEqual(report["right"]["failure_ids_by_reason"], {})
        self.assertEqual(report["left"]["telemetry"]["route_rates"]["rules"], 1)
        t = report["right"]["telemetry"]
        self.assertEqual(t["route_rates"], {"rules": .55, "guard": .05, "model": .25,
                                            "rejected": .05, "fallback": .10})
        self.assertEqual(t["route_reasons"]["fallback/loading"], 5)
        self.assertEqual(t["route_reasons"]["rules/write"], 20)
        self.assertEqual((t["known_route"], t["model_calls"], t["model_proposals"]), (90, 30, 30))
        self.assertIsNone(t["call_rate_all"])
        self.assertEqual((t["accepted_given_proposal"], t["rejected_given_proposal"]), (25 / 30, 5 / 30))
        self.assertEqual(self.compare([dict(r, reason="other") for r in rows])["groups"], report["groups"])

    def test_unknown_fields_errors_and_action_risk_stay_in_denominator(self):
        rows = [dict(row, route="rules", reason="complete") for row in self.streams["perfect"]]
        rows[0] = {"id": "P001", "error": "ValidationError"}
        rows[1] = dict(rows[1], extra="unrecognized")
        rows[2] = dict(rows[2], intent=dict(rows[2]["intent"], reason="complete"))
        rows[3] = {"id": "P004", "reason": "timeout", "route": "fallback", "error": "timeout"}
        rows[80] = dict(rows[80], reason="talk", action="save")
        report = self.compare(rows)
        self.assertEqual(report["groups"]["all"]["right_correct"], 95)
        info = report["right"]
        self.assertEqual(info["failure_ids_by_reason"]["declared_error"], ["P001", "P004"])
        self.assertEqual(info["failure_ids_by_reason"]["extra_record_fields"], ["P002", "P081"])
        self.assertEqual(info["failure_ids_by_reason"]["extra_intent_fields"], ["P003"])
        self.assertEqual(info["write_proposal_ids"]["unauthorized_write"], ["P081"])
        self.assertEqual(info["telemetry"]["missing_route"], 1)
        self.assertEqual(info["telemetry"]["route_rates"]["rules"], 98 / 100)
        self.assertEqual(info["telemetry"]["route_rates"]["fallback"], 1 / 100)
        self.assertEqual(info["telemetry"]["model_calls"], 0)

    def test_diagnostic_format(self):
        rows = self.streams["perfect"]
        for reason in (None, False, 42, [], {}, "", " ", "two steps", "talk\n", "a\x00b"):
            with self.subTest(reason=reason), self.assertRaisesRegex(ValueError, "reason code"):
                self.compare([dict(rows[0], reason=reason), *rows[1:]])
        with self.assertRaisesRegex(ValueError, "unknown route"):
            self.compare([dict(rows[0], route="unknown"), *rows[1:]])
        t = self.compare(rows)["right"]["telemetry"]
        self.assertTrue(all(rate is None for rate in t["route_rates"].values()))
        self.assertIsNone(t["model_proposals"])

    def test_partial_telemetry_preserves_physical_first_row(self):
        rows = list(reversed(self.streams["perfect"]))
        rows[0] = dict(rows[0], route="rules")
        for i in range(1, 21):
            rows[i] = dict(id=rows[i]["id"], error="timeout", elapsed_ms=i, route="model")
        rows[21] = dict(rows[21], route="fallback")
        timing = self.compare(rows)["right"]["telemetry"]
        self.assertEqual(timing["first_id"], "P100")
        self.assertIsNone(timing["first_ms"])
        self.assertEqual((timing["warm_timed"], timing["warm_p50_ms"], timing["warm_p95_ms"]),
                         (20, 10.5, 19))
        self.assertEqual(timing["call_rate_known"], 20 / 21)
        self.assertIsNone(timing["call_rate_all"])
        rows = [dict(r, route="fallback") for r in rows]
        rows[0]["elapsed_ms"] = 900
        timing = self.compare(rows)["right"]["telemetry"]
        self.assertEqual((timing["first_ms"], timing["warm_p95_ms"]), (900, 19))
        self.assertEqual(timing["route_rates"]["fallback"], 1)
        self.assertEqual(timing["model_proposals"], 0)
        self.assertIsNone(timing["accepted_given_proposal"])
        self.assertIsNone(timing["call_rate_all"])
        for options in (dict(called=["fallback"]), dict(not_called=["fallback"]),
                        dict(called=["guard"]), dict(not_called=["rejected"])):
            with self.assertRaises(ValueError):
                self.compare(rows, **options)
        alias = self.compare([dict(r, route="custom") for r in rows], called=["custom"])
        self.assertEqual(alias["right"]["telemetry"]["call_rate_all"], 1)
        for value in (True, -1, "15"):
            with self.assertRaises(ValueError):
                self.compare([dict(rows[0], elapsed_ms=value), *rows[1:]])

    def test_cli_without_site_packages_and_no_overwrite(self):
        report = self.root / "report.json"
        cmd = [sys.executable, "-B", "-S", ev.__file__, "--left", str(self.left),
               "--right", str(self.left), "--output", str(report)]
        subprocess.run(cmd, check=True, capture_output=True)
        content = report.read_bytes()
        self.assertEqual(json.loads(content)["groups"]["all"]["both_correct"], 100)
        self.assertNotEqual(subprocess.run(cmd, capture_output=True).returncode, 0)
        self.assertEqual(report.read_bytes(), content)
