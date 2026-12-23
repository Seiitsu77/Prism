"""Synthetic acquisition manifests and local pilot files. No external data or model runs."""

import hashlib
import json
import tempfile
import unittest
from datetime import date
from pathlib import Path

from ml.wikidata_cohorts import VISIBILITY, analyze
from ml.wikidata_fixture import claim, film, year


class PilotTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.a = Path(directory.name) / "years.jsonl"
        self.b = Path(directory.name) / "visibility.jsonl"
        self.write(self.a)
        self.write(self.b)

    def write(self, path, *, count=250, redirect=None, review=True, seed=None):
        visibility = path == self.b
        snapshot = "fixture-pilot"  # Both runs may occur on one day.
        start = 1000 if visibility else 2000
        lines = []
        for index in range(count):
            number = start + index
            row = film(number, P577=[year(1950 + 10 * (index % 8))], P136=["Q157443"])
            row["provenance"]["snapshot"] = snapshot
            entity = row["entity"]
            entity["lastrevid"] = number
            if not index:
                row["provenance"]["review"] = ["P921 Q9 fixture"]
                if redirect:
                    entity["id"] = redirect
            if visibility:
                # Wikimedia projects, deliberately no Wikipedia language editions.
                links = (0, 2, 9, 29, 30)[index % 5]
                entity["sitelinks"] = {f"site{i}": {} for i in range(links)}
                entity["claims"]["P444"] = [
                    claim("P444", "2,5/5", P447=["Q4"], P459=["Q900700"])]
            elif index == 1:
                entity["labels"] = {}
            lines.append(json.dumps(row) + "\n")
        payload = "".join(lines).encode()
        path.write_bytes(payload)
        manifest = dict(schema_version=1, films=count, snapshot=snapshot,
                        sha256=hashlib.sha256(payload).hexdigest(),
                        selection=dict(visibility=VISIBILITY if visibility else [],
                                       seed=seed or path.stem),
                        report=dict(strata={"example": {"films": count}},
                                    review={f"Q{start}": ["P921 Q9 fixture"]} if review else {}))
        path.with_name(path.name + ".manifest.json").write_text(json.dumps(manifest), encoding="utf-8")

    def analyze(self):
        return analyze(self.a, self.b, as_of=date(2026, 12, 22))

    def test_two_independent_reports_no_synthetic_method_or_vocabulary_leakage(self):
        result = self.analyze()
        self.assertEqual(set(result), {"years", "visibility"})
        a, b = result["years"], result["visibility"]
        self.assertEqual((a["films"], b["films"]), (250, 250))
        self.assertEqual(a["metadata"]["titleless"], 1)
        self.assertEqual(a["ratings"]["films"], 249)
        self.assertEqual(a["bands"]["1960s"]["invalid"], 1)
        self.assertEqual(a["bands"]["1950s"]["review"], 1)
        self.assertEqual(a["ratings"]["coverage"]["rated"]["films"], 0)
        self.assertEqual(b["ratings"]["coverage"]["rated"]["films"], 250)
        self.assertEqual(b["ratings"]["issues"]["unknown_method"], 250)
        self.assertFalse(b["ratings"]["methods"])
        self.assertEqual(b["metadata"]["unmapped"][0]["status"], "proposed")
        self.assertEqual(b["metadata"]["unmapped"][0]["films"], 250)
        self.assertEqual(b["ratings"]["wikipedia_editions"], {"0": 250})
        self.assertEqual(set(b["bands"]), {"0", "1-2", "3-9", "10-29", "30+"})
        for band in b["bands"].values():
            self.assertEqual((band["films"], band["raw_genre"], band["mapped_genre"]), (50, 50, 0))
        self.assertEqual(json.dumps(result, sort_keys=True), json.dumps(self.analyze(), sort_keys=True))

    def test_no_shared_ids_even_after_redirect(self):
        self.write(self.b, redirect="Q2001")
        with self.assertRaisesRegex(ValueError, "overlapping"):
            self.analyze()
        self.write(self.b, redirect="Q1001")
        with self.assertRaisesRegex(ValueError, "duplicate"):
            self.analyze()

    def test_no_short_reversed_or_same_seed_cohorts(self):
        with self.assertRaisesRegex(ValueError, "sampling design"):
            analyze(self.b, self.a, as_of=date(2026, 12, 22))
        self.write(self.b, seed=self.a.stem)
        with self.assertRaisesRegex(ValueError, "seeds"):
            self.analyze()
        self.write(self.b, count=249)
        with self.assertRaisesRegex(ValueError, "size"):
            self.analyze()

    def test_manifest_integrity_and_flags_are_checked(self):
        self.write(self.a, review=False)
        with self.assertRaisesRegex(ValueError, "review markers"):
            self.analyze()
        self.write(self.a)
        self.a.write_bytes(self.a.read_bytes().replace(b"Q157443", b"Q157444"))
        with self.assertRaisesRegex(ValueError, "changed cohort"):
            self.analyze()
