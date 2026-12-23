import json
import tempfile
import unittest
from pathlib import Path

from backend.domains import recommend_from
from backend.domains.cold_start import ColdStart
from ml.adapters import WikidataMovieAdapter
from ml.missingness_benchmark import Preference, evaluate, fixtures
from ml.wikidata import Vocabulary
from ml.wikidata_audit import audit
from ml.wikidata_fixture import SNAPSHOT, claim, film, samples

ROOT = Path(__file__).resolve().parents[2]


class AuditTests(unittest.TestCase):
    def test_local_review_queue_and_conflicting_labels(self):
        proposed = Vocabulary.load(ROOT / "ml/wikidata_vocabulary.json")
        self.assertFalse(proposed.genres or proposed.themes)
        row = film(1, P136=["Q157443", "Q157443"], P921=["Q157443", "Q349"])
        row["referenced"]["Q157443"] = {"labels": {
            "zh": {"value": "悬疑"}, "en": {"value": "A"}, "fr": {"language": "en", "value": "B"}}}
        row["entity"]["claims"]["P136"].append(claim("P136", "Q8", "deprecated"))
        other = film(2, P136=["Q157443"])
        other["referenced"]["Q157443"] = {"labels": {"en": {"value": "C"}}}
        other["entity"]["labels"] = {}
        result = audit([row, row, other], snapshot=SNAPSHOT, vocabulary=proposed)
        self.assertEqual(result["duplicates"], 1)
        self.assertEqual(result["unmapped"], [
            dict(property="P136", qid="Q157443", films=2, status="proposed",
                 labels={"zh": ["悬疑"], "en": ["A", "C"]}),
            dict(property="P921", qid="Q157443", films=1, status="unmapped",
                 labels={"zh": ["悬疑"], "en": ["A"]}),
            dict(property="P921", qid="Q349", films=1, status="proposed", labels={}),
        ])
        item = WikidataMovieAdapter(proposed).normalize(row, snapshot=SNAPSHOT)
        self.assertFalse(item.themes or item.genres or item.tags)

    def test_verified_only_with_version_review_and_property_scope(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "v.json"
            entry = dict(status="verified", term="喜剧", basis="invented fixture rev1", reviewer="fixture")
            data = dict(version=3, P136={"Q4": entry}, P921={})

            def load():
                path.write_text(json.dumps(data), encoding="utf-8")
                return Vocabulary.load(path)

            v = load()
            row = film(3, P136=["Q4"], P921=["Q4"])
            item = WikidataMovieAdapter(v).normalize(row, snapshot=SNAPSHOT)
            self.assertEqual((item.genres, item.themes), (("喜剧",), ()))
            self.assertEqual([r["property"] for r in audit(
                [row], snapshot=SNAPSHOT, vocabulary=v)["unmapped"]], ["P921"])
            data["version"] = 4
            self.assertNotEqual(load().adapter, v.adapter)
            for k, value in (("term", "任意词"), ("status", "accepted"), ("basis", " "), ("reviewer", None)):
                data["P136"]["Q4"] = {**entry, k: value}
                with self.assertRaises(ValueError):
                    load()

    def test_tiers_breakdowns_and_invalid_rows(self):
        stats = audit([*samples(), None, {}, film(910001)], snapshot=SNAPSHOT)
        self.assertEqual(stats["tiers"], {"tier1": 1, "tier2": 2, "tier3": 3, "invalid": 3})
        self.assertEqual((stats["valid"], stats["duplicates"]), (6, 1))
        self.assertEqual(stats["by"]["era"]["2010s"], {"tier1": 1, "tier2": 1})
        self.assertEqual(stats["by"]["genre"]["悬疑"], {"tier1": 1, "tier3": 1})
        self.assertEqual(stats["by"]["language"]["en"], {"tier1": 1})
        self.assertEqual(stats["by"]["wikipedia"]["visible"], {"tier1": 1})
        self.assertEqual(stats["co_missing"]["themes+runtime"], 5)
        self.assertIsNone(audit([], snapshot=SNAPSHOT)["features"]["year"]["missing_fraction"])

    def test_observed_zero_is_not_missing_and_never_promotes_a_tier(self):
        row = film(1)
        row["entity"]["sitelinks"] = {}
        row["entity"]["claims"] = {
            "P166": [{"mainsnak": {"property": "P166", "snaktype": "novalue"}}],
            "P444": [claim("P444", "0/5", P7887=[{"amount": "+0"}])]}
        stats = audit([row, film(2)], snapshot=SNAPSHOT)
        self.assertEqual(stats["tiers"]["tier3"], 2)
        for feature in ("wikipedia", "awards", "rating", "votes"):
            self.assertEqual(stats["features"][feature],
                             dict(missing=1, observed=1, missing_fraction=.5, zero=1))
        self.assertEqual(stats["by"]["wikipedia"], {"none": {"tier3": 1}, "unknown": {"tier3": 1}})
        self.assertEqual(stats["co_missing"]["rating+votes"], 1)
        item = WikidataMovieAdapter().normalize(row, snapshot=SNAPSHOT)
        self.assertIsNone(item.rating_count)
        self.assertIsNone(item.quality_prior)

    def test_joint_missingness_is_not_an_exclusion(self):
        sparse = film(1, P136=["Q900200"])
        items = [WikidataMovieAdapter().normalize(row, snapshot=SNAPSHOT)
                 for row in (sparse, film(2))]
        cold = ColdStart()
        for policy in ({}, dict(score=cold.score, rerank=cold.rerank)):
            for constraints, count in (({}, 2), ({"max_minutes": 180}, 0),
                                       ({"themes": ["悬疑"]}, 1), ({"themes": ["喜剧"]}, 0)):
                result = recommend_from(catalog=lambda: items, filters={"domain": "movie",
                                        "themes": [], **constraints}, limit=5, excluded=[], **policy)
                self.assertEqual(len(result), count)
                if count == 1:
                    self.assertEqual(result[0]["evidence"], ["悬疑"])

    def test_confidence_shrinkage_and_all_missing(self):
        score = Preference("悬疑", "心理博弈", 197)
        zero = Preference("悬疑", "心理博弈", 197, True)
        complete, partial, genre, empty = [WikidataMovieAdapter().normalize(row, snapshot=SNAPSHOT)
                                            for row in list(fixtures())[:4]]
        self.assertEqual(score(complete), zero(complete))
        self.assertEqual(score(complete).value, 1)
        self.assertAlmostEqual(score(partial).value, .8)
        self.assertAlmostEqual(score(genre).value, .7)
        self.assertAlmostEqual(zero(genre).value, .4)
        self.assertAlmostEqual(Preference("喜剧", "心理博弈", 197)(genre).value, .3)
        self.assertEqual(score(empty).value, .5)
        self.assertEqual(zero(empty).value, 0)

    def test_reproducible_comparison_across_masks(self):
        stats = evaluate()
        self.assertEqual(stats, evaluate())
        for methods in stats.values():
            for result in methods.values():
                self.assertEqual(result["eligible"], methods["cold"]["eligible"])
                self.assertEqual(sum(result["selected"].values()), 120)
                self.assertEqual((result["violations"], result["franchise_duplicates"]), (0, 0))
        self.assertEqual(stats["cap"]["aware"]["selected"], {"tier1": 120})
        self.assertEqual(stats["sparse"]["cold"]["selected"], {"tier3": 120})
        self.assertNotEqual(stats["open"]["aware"]["selected"], stats["open"]["zero"]["selected"])
