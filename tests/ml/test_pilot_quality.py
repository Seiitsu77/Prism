"""Synthetic tests for the aggregate-only frozen pilot analysis."""

import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from ml import pilot_quality as pilot
from ml import wikidata as wd
from ml.adapters import WikidataMovieAdapter
from ml.wikidata_fixture import claim, duration, film, year


class PilotQualityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.adapter = WikidataMovieAdapter(wd.Vocabulary.load(pilot.VOCABULARY))
        cls.draft = json.loads(pilot.VOCABULARY.read_text(encoding="utf-8"))

    def observe(self, row):
        return pilot.observe(row, self.adapter, self.draft)

    def test_all_four_hashes_required_before_parsing(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            pins = {k: hashlib.sha256(k.encode()).hexdigest() for k in pilot.PINS}
            self.assertEqual(len(pins), 4)
            for k in pins:
                (folder / k).write_bytes(k.encode())
            with patch.object(pilot, "PINS", pins), patch.object(pilot, "read_cohort") as read:
                pilot.verify(folder)
                for k in pins:
                    (folder / k).write_bytes(b"changed")
                    with self.assertRaisesRegex(ValueError, "checksum mismatch"):
                        pilot.tables(folder)
                    (folder / k).write_bytes(k.encode())
                read.assert_not_called()

    def test_thresholds_require_date_and_genre_or_subject(self):
        common = dict(P57=["Q1"], P161=["Q2"], P577=[year(1999)],
                      P921=["Q362"], P364=["Q3"])
        row = film(10, **common)
        row["entity"]["sitelinks"] = {k: {} for k in ("enwiki", "commonswiki", "frwiki")}
        obs = self.observe(row)
        self.assertEqual(obs.visibility, "3-9")
        self.assertEqual([obs.eligible(n) for n in (4, 5, 6)], [True, True, False])
        self.assertFalse(obs.item.themes)
        self.assertEqual(obs.preview["themes"], ("战争",))
        self.assertFalse(obs.normalized()["creators"] or obs.normalized()["language"])
        self.assertTrue(obs.normalized()["themes"])
        self.assertEqual(pilot.tier(obs.raw), "tier1")
        self.assertEqual(pilot.tier(obs.normalized()), "tier2")
        counts = list(pilot.thresholds("A", [obs]))
        self.assertEqual([r["n"] for r in counts[:4]], [1, 1, 1, 0])
        for prop in ("P577", "P921"):
            subset = {k: v for k, v in common.items() if k != prop}
            other = self.observe(film(11, **subset, P272=["Q4"], P179=["Q7"]))
            self.assertFalse(other.eligible(4))
        common["P577"] = [year(2026)]
        self.assertFalse(self.observe(film(12, **common)).eligible(4))

    def test_inventory_keeps_raw_suppressed_counts_and_language_conflicts(self):
        a = film(1, P136=["Q8", "Q8"], P921=["Q8"])
        a["entity"]["claims"]["P136"].append(claim("P136", "Q9", "deprecated"))
        b = film(2, P136=["Q8"])
        for row, label in ((a, "One"), (b, "Two")):
            row["referenced"]["Q8"] = {"labels": {"en": {"value": label}, "fr": {"value": "Un"}}}
        rows = list(pilot.inventory({"A": [a], "B": [b]}, self.draft))
        self.assertEqual(len(rows), 3)
        self.assertEqual(rows[0]["labels"], {"en": ["One", "Two"], "fr": ["Un"]})
        self.assertEqual((rows[0]["A"], rows[0]["B"]), (1, 1))
        self.assertEqual((rows[1]["A"], rows[1]["A_active"]), (1, 0))
        self.assertEqual((rows[2]["property"], rows[2]["B"]), ("P921", 0))

    def test_normalization_loss_and_missing_pairs(self):
        obs = self.observe(film(6, P136=["Q130232"], P179=["Q1", "Q2"], P2047=[duration(0)]))
        self.assertTrue(obs.raw["runtime"] and obs.raw["family"])
        self.assertFalse(obs.verified["runtime"] or obs.verified["family"])
        self.assertFalse(obs.item.genres)
        stats = pilot.summary([obs])
        self.assertEqual((stats["norm_genres"], stats["verified_genres"], stats["preview_genres"]), (1, 0, 1))
        pairs = [r for r in pilot.missing("B", [obs]) if r["first"] == "genres" and r["second"] == "runtime"]
        self.assertEqual([r["both_missing"] for r in pairs], [0, 0, 1])

    def test_provider_denominators_and_no_raw_records_in_output(self):
        row = film(99111, P136=["Q130232"], P577=[year(2020)])
        row["entity"]["claims"]["P444"] = [
            claim("P444", v, P447=[k]) for k, v in (("Q3", "3/5"), ("Q3", "2/5"), ("Q4", "A"))]
        row["entity"]["labels"]["zh"]["value"] = "private-film"
        held = film(99112, P577=[year(2019)])
        held["provenance"]["review"] = ["private-flag"]
        items = [self.observe(row), self.observe(held)]
        providers = list(pilot.providers("A", [row, held]))
        self.assertEqual([(r["raw_films"], r["parsed_films"]) for r in providers], [(1, 1), (1, 0)])
        results = list(pilot.ranking("A", items))
        self.assertTrue(all(r["eligible"] == (r["cap"] == "open") for r in results))
        self.assertEqual(results[0]["known"], 0)
        self.assertEqual(results[8]["known"], 1)
        self.assertEqual(items[0].item.genres, ())
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp) / "reports"
            payload = dict(providers=providers, ranking=results, coverage=list(pilot.strata("A", items)))
            pilot.publish(payload, dest)
            with self.assertRaises(ValueError):
                pilot.publish(payload, dest)
            for key, rows in payload.items():
                output = (dest / (key + ".json")).read_text(encoding="utf-8")
                self.assertEqual(json.loads(output), rows)
                for private in ("Q99111", "private-film", "private-flag", "movie:wikidata:"):
                    self.assertNotIn(private, output)
