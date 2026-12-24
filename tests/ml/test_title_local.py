"""No acquired data, model service, GPU or actual backend required."""

import json
import sqlite3
import subprocess
import unittest
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import Mock, patch

from ml.title_pilot import cases, local, models, pipeline, telemetry

BAD_TEXT = ("图\u200b书", "\ufeff书", "图\u202e书", "图\ue000书", "图\ud800书", "图\x00书",
            "图\n书", "图\t书", "图\u00a0书", "图  书", " 图书", "图书 ", "", "e\u0301", "字" * 301)
OK_TEXT = ("图书", "图 书", "é", "字" * 300, "𠮷" * 300)


def answer(candidate):
    return json.dumps(dict(decision="suggest", candidate=candidate))


def fake_adapter():
    return SimpleNamespace(provider="ollama", model=local.MODEL, version="a" * 64,
                           options=models.Ollama.options, generate=Mock(return_value=answer("雨天")))


def isolated_batch():
    frozen = cases.synthetic()
    adapter = fake_adapter()
    # An invalid reply in the mandatory inspection batch must not poison later rows.
    replies = [answer("雨天")] * 200
    replies[3] = answer("雨\u200b天")
    replies[-1] = '{"decision":"abstain","candidate":null}'
    adapter.generate.side_effect = replies
    with closing(sqlite3.connect(":memory:")) as db:
        journal = pipeline.Journal(db)
        args = frozen["cases"], adapter, pipeline.Limits(200, 2_000_000, 200), cases.SYNTHETIC
        first = journal.execute(*args, continue_after_check=True)
        final = journal.execute(*args, continue_after_check=True)
        return frozen, first, final


class Compatibility(unittest.TestCase):
    def test_plain(self):
        for name in BAD_TEXT:
            with self.subTest(name=repr(name)), self.assertRaises(ValueError):
                models.parse_output(answer(name))
        for name in OK_TEXT:
            self.assertEqual(models.parse_output(answer(name)), name)

    def test_199_reviewable(self):
        frozen, first, final = isolated_batch()
        self.assertEqual(first["status"], "inspect_first_20")
        self.assertEqual(len(pipeline.review(first)["items"]), 19)
        self.assertEqual(final["status"], "complete")
        self.assertEqual(len(final["records"]), 200)
        self.assertEqual(final["records"][3]["decision"], "invalid_schema")
        metrics = local.metrics(final)
        self.assertEqual(metrics["structured_rate"], 199 / 200)
        self.assertEqual(metrics["abstention_rate"], 1 / 200)
        self.assertEqual(metrics["invalid_keys"], [frozen["cases"][3]["case_id"]])
        self.assertEqual(len(pipeline.review(final)["items"]), 199)
        # A pre-fix checkpoint must also be safe on export.
        final["records"][3].update(decision="suggest", candidate="雨\u200b天")
        self.assertEqual(len(pipeline.review(final)["items"]), 199)

    def test_blinding_even_when_answer_looks_like_year(self):
        record = dict(item_key="movie:wikidata:Q1", title_en="Invented", title_zh_cn="２０２０",
                      candidates=["20\u200b20", "20-20", "另名"], year=2020, director="2020")
        row, = cases.freeze([record], set())["cases"]
        self.assertEqual(row["input"], dict(title_en="Invented", candidates=["另名"], year=None, director=None))
        self.assertNotIn("２０２０", models.public_input(row["input"]))


class LocalEntry(unittest.TestCase):
    def test_check_model_first_on_every_path(self):
        for action, reviewed in (("start", None), ("resume", "b" * 64), ("check", None)):
            with patch.object(local.subprocess, "run", side_effect=subprocess.CalledProcessError(1, [])) as run, \
                    patch.object(local, "sample") as sample, patch.object(models, "Ollama") as ollama:
                with self.assertRaises(subprocess.CalledProcessError):
                    local.run(action, reviewed)
                run.assert_called_once()
                self.assertTrue(run.call_args.kwargs["check"])
                self.assertEqual(run.call_args.kwargs["cwd"], local.CLAUDE)
                self.assertEqual(run.call_args.args[0][-11:], [
                    "check-model", "--source", "wikidata", "--snapshot", "wikidata-2026-12-23",
                    "--provider", "ollama", "--model", "qwen3.5:9b", "--folder", str(local.PERMISSIONS)])
                sample.assert_not_called()
                ollama.assert_not_called()

    def test_false_or_wrong_use_is_not_a_grant(self):
        for reply in (b'{"allowed":true,"use":"external_llm"}', b'{"allowed":false}'):
            with patch.object(local, "backend", return_value=reply), self.assertRaises(PermissionError):
                local.check_model()

    def test_no_inference_on_check_or_changed_permission(self):
        with patch.object(local, "check_model") as permission, \
                patch.object(local, "sample", return_value=cases.synthetic()), \
                patch.object(models, "Ollama") as ollama:
            self.assertEqual(local.run("check")["sizes"], cases.TARGETS)
            permission.side_effect = [None, PermissionError()]
            with self.assertRaises(PermissionError):
                local.run("start")
            ollama.assert_not_called()

    def test_pin_and_input_checks_fail_before_model(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "bad.json"
            path.write_bytes(b"{}")
            with self.assertRaises(ValueError):
                local.pinned_json(path, "0" * 64)
        with patch.object(local, "check_model"), patch.object(models, "Ollama") as ollama, \
                patch.object(local.bt, "catalog_keys", side_effect=ValueError("catalog mismatch")):
            with self.assertRaisesRegex(ValueError, "catalog mismatch"):
                local.run("start")
            ollama.assert_not_called()

    def test_first_run_cannot_skip_review_or_change_model(self):
        adapter = fake_adapter()
        frozen = cases.synthetic()
        with closing(sqlite3.connect(":memory:")) as db, \
                patch.object(local, "LIMITS", pipeline.Limits(200, 2_000_000, 200)), \
                patch.object(local, "publish", return_value="f" * 64) as publish, \
                patch.object(local, "backend") as backend, \
                patch.object(local, "pinned_json") as pin, \
                patch.object(telemetry, "used_mib", return_value=4321):
            def run(token):
                return local._run_session(db, frozen, adapter, token)

            with self.assertRaises(ValueError):
                run("f" * 64)
            adapter.generate.assert_not_called()
            first = run(None)
            self.assertEqual(first["status"], "inspect_first_20")
            self.assertEqual(first["gpu"]["sampled_peak_used_mib"], 4321)
            self.assertEqual(first["reviewable"], 20)
            self.assertIn("checklist", first)
            self.assertEqual(backend.call_args.args[0], "list-titles")
            self.assertEqual(publish.call_args.args[0], "first20.json")
            self.assertEqual(run(None)["status"], "inspect_first_20")
            with self.assertRaises(ValueError):
                run("e" * 64)
            adapter.version = "b" * 64
            with self.assertRaises(ValueError):
                run(first["sha256"])
            adapter.version = "a" * 64
            adapter.model = models.LOCAL[1]
            with self.assertRaises(ValueError):
                run(first["sha256"])
            adapter.model = local.MODEL
            self.assertEqual(adapter.generate.call_count, 20)
            self.assertEqual(run(first["sha256"])["status"], "complete")
            pin.assert_called_once_with(local.OUTPUT / "first20.json", first["sha256"])
            self.assertEqual(adapter.generate.call_count, 200)
            self.assertEqual(publish.call_args.args[0], "candidates.json")
            self.assertEqual(db.execute("SELECT count(*) FROM sessions").fetchone()[0], 3)

    def test_telemetry_optional(self):
        with patch.object(telemetry.subprocess, "check_output", side_effect=FileNotFoundError()):
            with telemetry.GpuMonitor() as gpu:
                pass
        self.assertIsNone(gpu.stats()["sampled_peak_used_mib"])
