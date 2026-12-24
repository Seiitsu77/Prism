"""Synthetic fixtures only. No service, credentials or acquired catalog."""

import json
import sqlite3
import unittest
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import Mock, patch

from ml.title_pilot import audit, cases, models, pipeline
from ml.title_pilot.pipeline import Journal, Limits

ABSTAIN = '{"decision":"abstain","candidate":null}'
ANSWER = '{"decision":"suggest","candidate":"纸月"}'
LIMITS = Limits(1000, 1_000_000, 1000)
KEY = "movie:wikidata:Q1"
DATA = dict(title_en="Paper moon 001", year=2020, director=None, candidates=["纸舟"])
ROWS = [dict(case_id=KEY, stratum="both", accepted=["纸月"], input=DATA),
        dict(case_id="movie:wikidata:Q2", stratum="en_only", accepted=None,
             input=dict(DATA, title_en="Paper moon 002"))]


def raw(qid):
    return dict(item_id=qid, provenance={"snapshot": "test"}, entity={
        "labels": {"zh": {"value": "纸 月"}, "zh-cn": {"value": "纸月"},
                   "zh-tw": {"value": "紙月"}, "en": {"value": DATA["title_en"]}},
        "sitelinks": {"zhwiki": {"title": "纸月 (电影)"}}})


class AuditCases(unittest.TestCase):
    def test_overlap_images_and_before_after(self):
        def claim(rank, value):
            return dict(rank=rank, mainsnak=dict(snaktype="value", datavalue={"value": value}))
        row = raw("Q1")
        del row["entity"]["labels"]["zh-cn"]
        row["entity"]["claims"] = {
            "P3383": [claim("preferred", "a"), claim("normal", "b"), claim("deprecated", "c")],
            "P18": [claim("normal", "d"), claim("normal", " "), None]}
        report = audit.audit([row], {KEY}, "test", {KEY: "纸月"})
        self.assertEqual(report["pictures"], dict(P3383_statements=2, P3383_films=1,
                                                 P18_statements=1, P18_films=1, both=1, either=1))
        before = report["hints_before"]
        self.assertEqual((before["zhwiki"], before["zh-tw"], before["union"]), (1, 1, 1))
        self.assertEqual((before["first_zh"], before["first_zhwiki"]), (1, 0))
        self.assertEqual(report["hints_after"]["union"], 0)
        self.assertNotIn("纸月", cases.compact(report))

    def test_snapshot_and_keys(self):
        row = raw("Q1")
        for batch in ([], [row, row], [raw("Q2")], [dict(row, provenance={"snapshot": "bad"})],
                      [dict(row, provenance={"snapshot": "test", "review": True})],
                      [dict(row, provenance={"snapshot": "test", "research_only": True})]):
            with self.assertRaises(ValueError):
                audit.audit(batch, {KEY}, "test", {})

    def test_blinding_unblinded_baseline_and_no_clues(self):
        film = cases.features(raw("Q1"), "test")
        other = dict(film, item_key="other", title_zh_cn=None, title_en=None, candidates=[])
        sample = cases.freeze([film, other, dict(film, item_key="exclude")], {"exclude"})
        self.assertEqual(sample["skipped"], {"corrected": 1, "unidentifiable": 1})
        self.assertEqual(sample["cases"][0]["input"]["candidates"], ["紙月"])
        self.assertEqual(sample["unblinded_lookup"], {"matches": 1, "n": 1})
        row = raw("Q1")
        del row["entity"]["labels"]["zh"]
        row["entity"]["sitelinks"] = {}
        self.assertEqual(cases.freeze([cases.features(row, "test")], set())["unblinded_lookup"]["matches"], 0)
        self.assertEqual(cases.freeze([dict(film, title_en="纸 月")], set())["cases"], [])
        self.assertEqual(cases.freeze([film, other], set()), cases.freeze([other, film], set()))

    def test_future_sampling_checks_keys_and_excludes_corrections(self):
        with self.assertRaises(ValueError):
            cases.approved_sample([raw("Q1")], {"other"}, "test", {})
        sample = cases.approved_sample([raw("Q1")], {KEY}, "test", {KEY: "corrected"})
        self.assertFalse(sample["cases"])
        self.assertEqual(sample["skipped"], {"corrected": 1})

    def test_seed_and_caps(self):
        sample = cases.synthetic()
        self.assertEqual(sample["sample_sha256"], "e12d84f0e9a1cd3890f9fecc6f86bc1759e39671112b5bfa6eac297bd9ecbae8")
        self.assertEqual(sample["sizes"], {"both": 100, "en_only": 50, "missing": 50})
        for rows in ([], ROWS * 2, sample["cases"] + ROWS,
                     [dict(ROWS[0], input=dict(DATA, candidates=["纸 月"]))],
                     [dict(ROWS[0], input=dict(DATA, year=True))],
                     [dict(ROWS[0], input=dict(DATA, title_en=None, candidates=[]))]):
            with self.assertRaises(ValueError):
                cases.validate(rows)
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "cases.json"
            path.write_bytes(cases.compact(ROWS).encode())
            with self.assertRaises(ValueError):
                cases.smoke(path)


class Adapters(unittest.TestCase):
    def test_schema(self):
        self.assertIsNone(models.parse_output(ABSTAIN))
        self.assertEqual(models.parse_output(ANSWER), "纸月")
        for invalid in (None, "[]", "{}", '{"candidate":"a","candidate":"b","decision":"suggest"}',
                        ABSTAIN.replace("null", '"x"'), ANSWER.replace("纸月", " "),
                        ANSWER.replace("纸月", "x" * 301), ANSWER[:-1] + ',"tool":true}'):
            with self.assertRaises(ValueError):
                models.parse_output(invalid)

    def test_inventory_and_loopback(self):
        request = Mock(return_value={"models": []})
        with self.assertRaises(ValueError):
            models.Ollama("remote:cloud", request)
        request.assert_not_called()
        with self.assertRaisesRegex(models.Pause, "not_installed"):
            models.Ollama(models.LOCAL[0], request)
        with patch("ml.title_pilot.models.http.client.HTTPConnection") as connection:
            reply = connection.return_value.getresponse.return_value
            reply.status = 302
            with self.assertRaises(models.Pause):
                models.loopback("/api/tags")
            connection.assert_called_once_with("127.0.0.1", 11434, timeout=150)
            connection.return_value.request.assert_called_once()
            connection.return_value.close.assert_called_once()

    def test_local_is_blind_and_version_pinned(self):
        name = models.LOCAL[0]
        tag = {"name": name, "digest": "local"}
        responses = {"/api/tags": {"models": [tag]}, "/api/show": {},
                     "/api/chat": dict(model=name, done=True, message={"content": ANSWER})}
        req = Mock(side_effect=lambda route, *args: responses[route])
        adapter = models.Ollama(name, req)
        self.assertEqual(adapter.generate(DATA), ANSWER)
        body = req.call_args.args[1]
        self.assertEqual(json.loads(body["messages"][1]["content"]), DATA)
        self.assertNotIn("纸月", cases.compact(body))
        self.assertFalse(body["think"])
        self.assertEqual(body["options"], dict(num_ctx=8192, num_predict=160, temperature=0))
        responses["/api/chat"]["done_reason"] = "length"
        with self.assertRaises(ValueError):
            adapter.generate(DATA)
        tag["digest"] = "changed"
        with self.assertRaisesRegex(models.Pause, "version_changed"):
            adapter.generate(DATA)
        responses["/api/show"]["remote_model"] = "remote"
        with self.assertRaisesRegex(models.Pause, "remote_disabled"):
            models.Ollama(name, req)

    def test_cloud_closed_and_fake_stateless_sdk(self):
        for name in models.GOOGLE:
            with self.assertRaisesRegex(models.Pause, "cloud_disabled"):
                models.Gemini.connect(name, "test")
            client = Mock()
            adapter = models.Gemini(name, "test", client=client)
            with self.assertRaises(ValueError):
                adapter.generate(dict(DATA, messages=["private"]))
            create = client.interactions.create
            create.assert_not_called()
            create.return_value = SimpleNamespace(status="completed", model=name, output_text=ABSTAIN)
            self.assertEqual(adapter.generate(DATA), ABSTAIN)
            kwargs = create.call_args.kwargs
            self.assertEqual(json.loads(kwargs["input"]), DATA)
            self.assertFalse(kwargs["store"])
            self.assertEqual(kwargs["response_format"]["schema"], models.SCHEMA)
            err = RuntimeError("untrusted")
            err.response = SimpleNamespace(status_code=429, headers={"Retry-After": "15"})
            create.side_effect = err
            with self.assertRaises(models.Throttled) as caught:
                adapter.generate(DATA)
            self.assertEqual(caught.exception.seconds(0, 2), 15)
            err.response.status_code = 404
            with self.assertRaisesRegex(models.Pause, "^unavailable$"):
                adapter.generate(DATA)


class Pipeline(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        self.now = 0
        self.adapter = SimpleNamespace(provider="ollama", model=models.LOCAL[0], version="fixture-only",
                                       options=models.Ollama.options, generate=Mock(return_value=ANSWER))

    def wait(self, delay):
        self.now += delay

    def execute(self, rows=ROWS, limits=LIMITS, proceed=False):
        journal = Journal(self.db, lambda: self.now, self.wait)
        return journal.execute(rows, self.adapter, limits, cases.SYNTHETIC, continue_after_check=proceed)

    def test_resume_and_changed_inputs_and_version(self):
        send = self.adapter.generate
        send.side_effect = [ANSWER, KeyboardInterrupt()]
        with self.assertRaises(KeyboardInterrupt):
            self.execute()
        send.side_effect = None
        result = self.execute()
        self.assertEqual([r["cached"] for r in result["records"]], [True, False])
        self.assertEqual(send.call_count, 3)
        self.assertIsNone(pipeline.summary(self.execute(), ROWS)["first_ms"])
        changed = deepcopy(ROWS)
        changed[1]["input"]["year"] += 1
        self.assertNotEqual(result["run"], self.execute(changed)["run"])
        self.assertEqual(send.call_count, 4)
        self.adapter.version = "new"
        self.execute()
        self.assertEqual(send.call_count, 6)
        self.db.execute("UPDATE results SET checksum='wrong'")
        with self.assertRaisesRegex(ValueError, "checkpoint"):
            self.execute()

    def test_metrics_and_review_never_publish(self):
        self.adapter.generate.side_effect = [ABSTAIN, ANSWER]
        result = self.execute()
        stats = pipeline.summary(result, ROWS)
        self.assertIsNotNone(stats["warm_p95_ms"])
        self.assertEqual(stats["groups"]["reference"]["exact"], 0)
        self.assertIsNone(stats["groups"]["reference"]["answered_exact"])
        self.assertNotIn("exact", stats["groups"]["unlabelled"])
        manual = pipeline.summary(result, ROWS, verified={ROWS[1]["case_id"]: ["纸月"]})
        self.assertEqual(manual["groups"]["manual"]["exact"], 1)
        review = pipeline.review(result)
        self.assertEqual(set(review), {"items", "schema_version", "source", "snapshot",
                                       "candidate_provider", "model", "model_version", "prompt_version"})
        self.assertEqual(review["items"][0], dict(item_key=KEY, decision="abstain",
                                                  candidate=None, review_status="pending"))
        self.assertEqual(review["items"][1]["review_status"], "pending")
        self.assertNotIn("title_zh_cn", cases.compact(review))

    def test_malformed_results_are_not_abstentions(self):
        self.adapter.generate.side_effect = ["not json", "{}"]
        result = self.execute()
        stats = pipeline.summary(result, ROWS)["groups"]
        self.assertEqual(stats["reference"]["invalid_json_rate"], 1)
        self.assertEqual(stats["unlabelled"]["invalid_schema_rate"], 1)
        self.assertEqual(pipeline.review(result)["items"], [])

    def test_daily_pause_then_resume(self):
        limited = Limits(10, 100000, 1)
        result = self.execute(limits=limited)
        self.assertEqual(result["status"], "daily_limit")
        with self.assertRaises(ValueError):
            pipeline.review(result)
        self.assertEqual(self.execute(limits=limited)["status"], "daily_limit")
        self.wait(86401)
        self.assertEqual(self.execute(limits=limited)["status"], "complete")
        self.assertEqual(self.adapter.generate.call_count, 2)

    def test_rpm_tpm_and_retry_after(self):
        self.assertEqual(self.execute(limits=Limits(1, 1, 5))["status"], "input_over_tpm")
        self.adapter.generate.assert_not_called()
        self.execute(limits=Limits(1, 100000, 5))
        self.assertEqual(self.now, 60)
        self.wait(60)
        self.adapter.version = "other"
        self.execute(limits=Limits(10, 1800, 5))
        self.assertEqual(self.now, 180)
        self.adapter.version = "third"
        self.adapter.generate.side_effect = [models.Throttled("7"), ABSTAIN, ANSWER]
        self.assertEqual(self.execute()["status"], "complete")
        self.assertEqual(self.now, 187)
        self.assertEqual(models.Throttled("Thu, 01 Jan 1970 00:01:00 GMT").seconds(10, 2), 50)

    def test_provider_daily_exhaustion_survives_restart(self):
        client = Mock()
        self.adapter = models.Gemini(models.GOOGLE[0], "test", client=client)
        err = RuntimeError("untrusted")
        err.status_code = 429
        err.body = {"quotaId": "RequestsPerDay"}
        client.interactions.create.side_effect = err
        self.assertEqual(self.execute()["status"], "daily_limit")
        self.assertEqual(self.execute()["status"], "retry_later")
        client.interactions.create.assert_called_once()
        self.assertEqual(self.now, 0)

    def test_retry_bound_and_persistent_cooldown(self):
        self.adapter.generate.side_effect = models.Throttled("1")
        self.assertEqual(self.execute()["status"], "rate_limited")
        self.assertEqual(self.adapter.generate.call_count, 3)
        self.adapter.generate.side_effect = models.Throttled("300")
        self.assertEqual(self.execute()["status"], "retry_later")
        self.assertEqual(self.execute()["status"], "retry_later")
        self.assertEqual(self.adapter.generate.call_count, 4)

    def test_first_twenty_and_cap(self):
        rows = cases.synthetic()["cases"]
        self.assertEqual(self.execute(rows, proceed=True)["status"], "inspect_first_20")
        self.assertEqual(self.adapter.generate.call_count, 20)
        self.assertEqual(self.execute(rows, proceed=True)["status"], "complete")
        self.assertEqual(self.adapter.generate.call_count, 200)
        self.adapter.version = "bad"
        self.adapter.generate.return_value = "no"
        self.assertEqual(self.execute(rows)["status"], "format_failed")
        self.assertEqual(self.execute(rows, proceed=True)["status"], "format_failed")
        self.assertEqual(self.adapter.generate.call_count, 220)
