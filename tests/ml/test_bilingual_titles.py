"""Invented titles only. No real catalog, model or application dependencies."""

import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from ml import bilingual_titles as titles

SNAPSHOT = "synthetic-bilingual-1"


def row(number=1, **labels):
    return {
        "item_id": f"Q{900000+number}",
        "entity": {"id": "Q1234567", "labels": {
            code: {"language": code, "value": value} for code, value in labels.items()
        }},
        "provenance": {"snapshot": SNAPSHOT},
    }


def key(number):
    return f"movie:wikidata:Q{900000+number}"


def example():
    return [
        row(1, **{"zh-cn": "回声之城", "en": "City of Echoes"}),
        row(2, en="Harbor in June"),
        row(3, **{"zh-hans-cn": "夜班列车"}),
        row(4),
    ]


def convert(rows, overrides=None):
    return titles.convert(rows, keys={key(n) for n in range(1, 5)}, snapshot=SNAPSHOT,
                          overrides=overrides)


class TitleTests(unittest.TestCase):
    def test_bundle_matches_format_order_nulls_and_counts(self):
        bundle, report = convert(reversed(example()))
        self.assertEqual(bundle, {
            "schema_version": 1, "snapshot": SNAPSHOT, "source": "wikidata",
            "items": [
                {"item_key": key(1), "title_zh_cn": "回声之城", "title_en": "City of Echoes"},
                {"item_key": key(2), "title_zh_cn": None, "title_en": "Harbor in June"},
                {"item_key": key(3), "title_zh_cn": "夜班列车", "title_en": None},
                {"item_key": key(4), "title_zh_cn": None, "title_en": None},
            ]})
        self.assertEqual(report["before"], report["after"])
        self.assertEqual(report["before"], dict(both=1, cn_only=1, en_only=1, missing=1,
                                                fallback_to_en=0.25, without_cn=0.5))

    def test_no_other_region_title_or_original_promotion(self):
        labels = {k: "别区片名" for k in ("zh", "zh-hans", "zh-hant", "zh-tw", "zh-hk",
                                          "zh-mo", "zh-sg", "zh-my", "en-ca", "mul")}
        source = row(**labels)
        source["title"] = "旧片名"
        source["entity"]["labels"]["zh-cn"] = {"language": "zh-hk", "value": "不可信"}
        source["entity"]["aliases"] = {"zh-cn": [{"value": "别名"}]}
        self.assertEqual(titles.extract(source, SNAPSHOT),
                         dict(item_key=key(1), title_zh_cn=None, title_en=None))

    def test_precedence_and_validation(self):
        names = {"en-gb": "UK", "en-us": "US", "en": "  Cafe\u0301   Hall ",
                 "zh-hans-cn": "第二", "zh-CN": "第一"}
        for bad, cn, en in ((None, "第一", "Café Hall"), (" ", "第二", "US"),
                            ("x"*301, "第二", "US"), ("bad\0", "第二", "US"),
                            (42, "第二", "US"), ("\ud800", "第二", "US")):
            data = names if bad is None else {**names, "en": bad, "zh-CN": bad}
            selected = titles.extract(row(**data), SNAPSHOT)
            self.assertEqual((selected["title_zh_cn"], selected["title_en"]), (cn, en))
        self.assertEqual(titles.extract(row(**{"en-GB": "Last"}), SNAPSHOT)["title_en"], "Last")
        with self.assertRaises(ValueError):
            titles.extract(row(en="First", EN="Second"), SNAPSHOT)

    def test_identity_scope_and_review(self):
        first, *rest = example()
        for invalid in (None, {}, row(5), row(2), dict(first, item_id="Q01"),
                        dict(first, provenance={"snapshot": "other"}),
                        dict(first, provenance={"snapshot": SNAPSHOT, "source": "TMDB"}),
                        row(en="https://example.invalid/poster.jpg"),
                        dict(first, provenance={"snapshot": SNAPSHOT, "review": ["pending"]}),
                        dict(first, provenance={"snapshot": SNAPSHOT, "research_only": True})):
            with self.assertRaises(ValueError):
                convert([invalid, *rest])
        with self.assertRaises(ValueError):
            convert(rest)

    def test_corrections_are_explicit_local_and_auditable(self):
        data = dict(schema_version=1, snapshot=SNAPSHOT,
                    items={key(2): dict(title_zh_cn="六月港口", basis="合成例的人工确认")})
        rows = example()
        bundle, report = convert(rows, data)
        self.assertEqual(report["after"]["both"], 2)
        self.assertEqual(report["after"]["fallback_to_en"], 0)
        self.assertEqual(report["before"]["en_only"], 1)
        self.assertEqual(bundle["items"][1], dict(item_key=key(2), title_en="Harbor in June",
                                                  title_zh_cn="六月港口"))
        self.assertEqual(rows, example())
        for bad in (dict(data, snapshot="stale"), dict(data, schema_version=True),
                    dict(data, items={key(100): data["items"][key(2)]}),
                    dict(data, items={key(2): {"title_zh_cn": "新"}}),
                    dict(data, items={key(2): {"title_zh_cn": "新", "basis": "   "}}),
                    dict(data, items={key(2): {"title_en": "New", "basis": "test"}})):
            with self.assertRaises(ValueError):
                convert(rows, bad)

    def test_ignore_gate_exclusive_write_and_cleanup(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder).resolve()
            path = root / "ml/raw/titles-v1.json"
            with patch.object(titles, "ROOT", root), patch.object(titles, "RAW", root/"ml/raw"), \
                    patch.object(titles.subprocess, "run") as git:
                with self.assertRaises(ValueError):
                    titles.save_new({}, root/"tracked.json")
                git.return_value.returncode = 1
                with self.assertRaises(ValueError):
                    titles.save_new({}, path)
                self.assertFalse(path.exists())
                git.return_value.returncode = 0
                with patch.object(titles.os, "link", side_effect=OSError):
                    with self.assertRaises(OSError):
                        titles.save_new({}, path)
                self.assertEqual(list(path.parent.iterdir()), [])
                bundle, _ = convert(example())
                self.assertEqual(titles.save_new(bundle, path), hashlib.sha256(path.read_bytes()).hexdigest())
                with self.assertRaises(FileExistsError):
                    titles.save_new({}, path)
                self.assertEqual(json.loads(path.read_bytes()), bundle)

    def test_checksum_and_ignored_paths(self):
        with self.assertRaises(ValueError):
            titles.run(Path("wrong.jsonl"))
        with tempfile.TemporaryDirectory() as folder:
            file = Path(folder) / "catalog-5000.jsonl"
            file.write_bytes(b"untrusted")
            file.with_suffix(".jsonl.manifest.json").write_bytes(b"{}")
            with self.assertRaisesRegex(ValueError, "manifest checksum"):
                titles.run(file)
            with patch.object(titles, "V4", file):
                with self.assertRaisesRegex(ValueError, "catalog checksum"):
                    titles.catalog_keys()
