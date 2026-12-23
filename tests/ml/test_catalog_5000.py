"""Synthetic tests for the offline batch gate. No real files or network needed."""

import hashlib
import io
import json
import sys
import tempfile
import unittest
from importlib.util import find_spec
from pathlib import Path
from unittest.mock import patch

from ml import catalog_5000 as batch
from ml import wikidata as wd
from ml.adapters import WikidataMovieAdapter
from ml.wikidata_fixture import SNAPSHOT, film, year


def stream(*rows):
    return io.StringIO("".join(json.dumps(r) + "\n" for r in rows))


class BatchCase(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def synthetic_review(self):
        # Exercise the schema with a single invented ID, never with actual proposals.
        entry = dict(term="惊悚", status="proposed", basis="synthetic")
        mock = patch.object(batch, "proposal", return_value={"version": 3, "P136": {"Q900001": entry}})
        mock.start()
        self.addCleanup(mock.stop)
        signed = dict(entry, status="verified", reviewer="TEST-ONLY")
        return dict(version=4, P136={"Q900001": signed}, P921={})


class BatchTests(BatchCase):
    def test_only_proposed_and_inactive(self):
        draft = batch.proposal()
        vocab = wd.Vocabulary.load(batch.DRAFT)
        self.assertEqual(len(vocab.proposals), 13)
        self.assertFalse(vocab.genres or vocab.themes)
        row = film(1, P136=list(draft["P136"]), P921=["Q2484376"])
        for mapping in (vocab, None):
            item = WikidataMovieAdapter(mapping).normalize(row, snapshot=SNAPSHOT)
            self.assertFalse(item.genres or item.themes)
        for key, entry in draft["P136"].items():
            self.assertRegex(entry["basis"], rf"title={key}&oldid=[1-9][0-9]+$")
        with self.assertRaises(ValueError):
            batch.convert(stream(row), self.root / "out", batch.DRAFT)
        self.assertFalse((self.root / "out").exists())

    def test_approved_v4_matches_frozen_proposal(self):
        signed = batch.DRAFT.with_name("catalog_5000_approved_v4.json")
        data = json.loads(signed.read_text(encoding="utf-8"), object_pairs_hook=wd.distinct_keys)
        expected = batch.proposal()
        expected["version"] = 4
        for entry in expected["P136"].values():
            entry.update(status="verified", reviewer="Prism 产品负责人")
        self.assertEqual(data, expected)
        vocab = batch.approved(signed)
        self.assertEqual(len(vocab.genres), 13)
        self.assertFalse(vocab.themes or vocab.proposals)
        adapter = WikidataMovieAdapter(vocab)
        for ids, terms in [
            (["Q2484376"], {"惊悚"}), (["Q200092"], {"恐怖"}),
            (["Q2484376", "Q200092"], {"惊悚", "恐怖"}),
            (["Q859369", "Q860626", "Q19367312"], set()),
            (["Q1054574", "Q17013749", "Q93204"], {"恋爱", "历史", "纪录"}),
        ]:
            with self.subTest(ids=ids):
                row = film(1, P136=ids, P921=["Q130232"])
                item = adapter.normalize(row, snapshot=SNAPSHOT)
                self.assertEqual(set(item.genres), terms)
                self.assertFalse(item.themes)

    def test_wrong_file_rejected_before_open(self):
        with patch.object(sys, "argv", ["batch", "preview", "wrong.jsonl"]), \
                patch.object(Path, "open") as opened, patch("sys.stderr", io.StringIO()):
            with self.assertRaises(SystemExit):
                batch.main()
            opened.assert_not_called()

    def test_two_independent_checksums(self):
        path = self.root / "catalog-5000.jsonl"
        manifest = path.with_suffix(".jsonl.manifest.json")
        digest = hashlib.sha256(b"x").hexdigest()
        data = dict(file=path.name, films=batch.SIZE, snapshot=batch.SNAPSHOT, sha256=digest, bytes=1)
        manifest.write_bytes(json.dumps(data).encode())
        with patch.object(batch, "CATALOG_SHA", digest), patch.object(
                batch, "MANIFEST_SHA", hashlib.sha256(manifest.read_bytes()).hexdigest()):
            source = io.BytesIO(b"x")
            batch.checked_input(path, source)
            self.assertEqual(source.tell(), 0)
            with self.assertRaisesRegex(ValueError, "catalog checksum"):
                batch.checked_input(path, io.BytesIO(b"y"))
            manifest.write_bytes(b"{}")
            with self.assertRaisesRegex(ValueError, "manifest checksum"):
                batch.checked_input(path, source)

    def test_review_flags_and_title_sources(self):
        row = film(1, P1476=[dict(language="zh-Hant", text="甲")])
        row["provenance"]["review"] = ["synthetic"]
        with self.assertRaisesRegex(ValueError, "flagged"):
            batch.preview(stream(row), SNAPSHOT, 1)
        self.assertEqual(batch.chinese_title(row["entity"], "甲"), "original")
        self.assertEqual(batch.chinese_title(row["entity"], "乙"), "other")

    def test_incomplete_changed_or_out_of_scope_review(self):
        data = self.synthetic_review()
        entry = data["P136"]["Q900001"]
        path = self.root / "synthetic.json"
        for bad in (dict(data, version=3), dict(data, P921={"Q123": dict(entry, term="恋爱")}),
                    dict(P136={"Q900001": "惊悚"}, P921={}), dict(data, P136={}),
                    *(dict(data, P136={"Q900001": dict(entry, **overrides)}) for overrides in
                      [dict(reviewer=" "), dict(basis="changed"), dict(term="恐怖")])):
            path.write_text(json.dumps(bad), encoding="utf-8")
            with self.assertRaises(ValueError):
                batch.approved(path)


@unittest.skipUnless(all(find_spec(p) for p in ("pydantic", "sqlalchemy", "pgvector")),
                     "run with the backend parser dependencies")
class ParserTests(BatchCase):
    def test_preview_exact_ids_and_nonadditive_gains(self):
        a = film(1, P577=[year(2001)], P136=["Q2484376", "Q2484376", "Q21"])
        b = film(2, P577=[year(2001)], P136=["Q21", "Q22", "Q859369"], P921=["Q200092"])
        c = film(3, P577=[year(2001)], P136=["Q200092", "Q1200678"])
        result = batch.preview(stream(a, b, c, c), SNAPSHOT, 4)
        self.assertEqual(result["duplicate_keys"], 1)
        self.assertEqual(result["genres"], {"惊悚": 1, "恐怖": 1})
        self.assertEqual(result["without_genre"], 1)
        self.assertEqual(result["unmapped"][0]["films"], 2)
        self.assertEqual(result["unmapped"][-1]["cumulative"], 1)
        self.assertEqual(sum(v["gain"] for v in result["unmapped"]), 3)
        self.assertNotIn("纸城", json.dumps(result, ensure_ascii=False))

    def test_rank_precedence_and_deprecated_values(self):
        row = film(1, P577=[year(2001)], P136=["Q2484376", "Q200092", "Q130232"])
        claims = row["entity"]["claims"]["P136"]
        claims[1]["rank"] = "preferred"
        claims[2]["rank"] = "deprecated"
        report = batch.preview(stream(row), SNAPSHOT, 1)
        self.assertEqual(report["raw_genres"], {"惊悚": 1, "恐怖": 1})
        self.assertEqual(report["genres"], {"恐怖": 1})

    def test_conversion_and_rejected_pairs(self):
        data = self.synthetic_review()
        signed = self.root / "synthetic.json"
        signed.write_text(json.dumps(data), encoding="utf-8")
        out = self.root / "batch"
        row = film(1, P136=["Q900001"], P577=[year(2001)])
        with patch.object(batch, "SIZE", 1), patch.object(batch, "SNAPSHOT", SNAPSHOT):
            with self.assertRaises(ValueError):
                batch.convert(stream(film(2)), out, signed)
            self.assertFalse(out.exists())
            self.assertEqual(batch.convert(stream(row), out, signed)["genres"], {"惊悚": 1})
            with self.assertRaises(ValueError):
                batch.convert(stream(row), out, signed)
        catalog = (out / "catalog.jsonl").read_bytes().splitlines()
        card = json.loads((out / "presentations.jsonl").read_bytes())
        vocab = batch.approved(signed)
        for bad in (dict(card, item_key="movie:wikidata:Q9"),
                    dict(card, provenance=dict(card["provenance"], revision="changed"))):
            with self.assertRaisesRegex(ValueError, "unpaired"):
                batch.validate_pair(catalog, [json.dumps(bad)], vocab, SNAPSHOT, 1)
        for change in (dict(quality_prior=0.5), dict(rating_count=0), dict(themes=["恋爱"])):
            bad = dict(json.loads(catalog[0]), **change)
            with self.assertRaises(ValueError):
                batch.validate_pair([json.dumps(bad)], [json.dumps(card)], vocab, SNAPSHOT, 1)
