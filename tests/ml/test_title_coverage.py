"""Only invented title bundles. The pinned local files are never read by tests."""

import hashlib
import json
import unittest
from unittest.mock import Mock, patch

from ml import title_coverage as tc


class TitleCoverageTests(unittest.TestCase):
    def setUp(self):
        pairs = [("甲", None), ("乙", "B"), (" ", "暂无片名"), (None, "D")]
        self.items = [dict(item_key=f"movie:wikidata:Q{i}", title_zh_cn=cn, title_en=en)
                      for i, (cn, en) in enumerate(pairs, 1)]
        self.bundle = dict(schema_version=1, source="wikidata", snapshot=tc.bt.SNAPSHOT, items=self.items)
        self.keys = {item["item_key"] for item in self.items}

    def test_four_buckets_and_han_flags_are_independent(self):
        report = tc.summarize(self.bundle, self.keys)
        self.assertEqual([report[name] for name in ("both", "cn_only", "en_only", "missing")], [1]*4)
        self.assertEqual((report["en_limit"], report["cn_fallback_limit"]), (2, 3))
        self.items[1]["title_en"] = "乙"
        self.items[3]["title_en"] = "D 𠀀"
        flagged = tc.summarize(self.bundle, self.keys)
        self.assertEqual((flagged["en_han"], flagged["en_han_without_cn"]), (2, 1))
        self.assertEqual((flagged["en_without_flag"], flagged["cn_fallback_without_flag"]), (0, 2))
        self.assertEqual(flagged["missing_en"], 2)
        self.assertTrue(all(type(value) is int for value in flagged.values()))

    def test_no_fallback_to_legacy_or_wrong_revision(self):
        for change in (dict(source="other"), dict(snapshot="other"), dict(schema_version=True),
                       dict(items=self.items[:-1]), dict(items=self.items + self.items[:1]),
                       dict(items=[dict(self.items[0], title="旧名"), *self.items[1:]])):
            with self.assertRaises(ValueError):
                tc.summarize({**self.bundle, **change}, self.keys)

    def test_verify_before_reporting(self):
        raw = json.dumps(self.bundle).encode()
        path = Mock()
        with patch.object(tc, "TITLES", path), patch.object(tc.bt, "catalog_keys", return_value=self.keys), \
                patch.object(tc, "TITLES_SHA", hashlib.sha256(raw).hexdigest()):
            path.read_bytes.return_value = raw
            self.assertEqual(tc.audit()["total"], 4)
            path.read_bytes.return_value = raw + b" "
            with self.assertRaisesRegex(ValueError, "checksum"):
                tc.audit()
