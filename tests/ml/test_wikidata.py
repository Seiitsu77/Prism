"""Offline adapters and dual-output contract. All examples are invented."""

import io
import json
import re
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path

from ml.adapters import WikidataMovieAdapter
from ml.ingest import ingest, write_pair
from ml.wikidata import GENRES, THEMES, Vocabulary, exports
from ml.wikidata_fixture import SNAPSHOT, claim, duration, film, samples, year


def normalize(row):
    return WikidataMovieAdapter().normalize(row, snapshot=SNAPSHOT)


def stream(rows):
    return io.StringIO("".join(json.dumps(row) + "\n" for row in rows))


class WikidataTest(unittest.TestCase):
    def test_exact_handoff(self):
        doc = Path(__file__).resolve().parents[2] / "docs/agent/wikidata-adapter-handoff.md"
        raw = doc.read_text(encoding="utf-8")
        entity, catalog, shown = map(json.loads, re.findall(
            r"^```json\n(.*?)^```", raw, re.M | re.S))
        self.assertTrue(set(re.search(r"^> (.+)$", raw, re.M)[1].split("、")) <= set(GENRES+THEMES))
        out, display = io.StringIO(), io.StringIO()
        stats = ingest(stream([entity]), source="wikidata", output=out, presentations=display,
                       snapshot=entity["provenance"]["snapshot"], errors=io.StringIO())
        self.assertEqual((stats["accepted"], stats["presentations"]), (1, 1))
        # The handoff pins the previous adapter revision. All other fields are unchanged.
        for example in (catalog, shown):
            example["provenance"]["adapter"] = "wikidata-movie-3"
        self.assertEqual((json.loads(out.getvalue()), json.loads(display.getvalue())), (catalog, shown))

    def test_redirect_and_provenance_priority(self):
        row = next(samples())
        row["entity"]["id"] = "Q111"
        row["provenance"].update(extra={"nested": [4]}, semantic_fields=["title"], dataset="bogus")
        original = deepcopy(row)
        media = normalize(row)
        c, p = exports(row, media)
        self.assertEqual(row, original)
        self.assertEqual(c["item_key"], "movie:wikidata:Q910001")
        self.assertEqual(c["metadata_json"], {"cast_ids": ["Q920003"], "award_ids": ["Q920006"],
                                             "entity_id": "Q111", "imdb_id": "tt0000001"})
        self.assertIsNone(media.semantic_text)
        self.assertEqual(c["provenance"]["semantic_fields"], [])
        self.assertEqual(c["provenance"]["dataset"], "wikidata")
        self.assertEqual(c["provenance"]["extra"], row["provenance"]["extra"])
        self.assertEqual(p["provenance"], dict(row["provenance"], adapter="wikidata-movie-3"))
        self.assertEqual((media.creators, media.studios), (("云舟",), ("纸城工作室",)))
        self.assertEqual((media.genres, media.themes, media.tags), (("悬疑",), ("心理博弈",), ()))
        for k in ("quality_prior", "rating_count", "popularity", "episodes", "description"):
            self.assertIsNone(c[k])
        self.assertNotIn("relations", c)

    def test_outer_structure_and_research_rejected(self):
        row = film(123)
        for change in ({"schema_version": True}, {"item_id": "Q0"}, {"item_id": "Q01"},
                       {"item_id": "q45"}, {"item_id": "Q４"}, {"item_id": 1},
                       {"entity": {}}, {"provenance": {}}, {"extra": [float("inf")]},
                       {"nested": {"text": "n\x00ul"}}):
            with self.assertRaises(ValueError):
                normalize({**row, **change})
        for change in ({"snapshot": "different"}, {"retrieved_at": "2026-01-01T00:00:00"},
                       {"research_only": True}, {"other": "mal-4"}, {"revision": "movielens"}):
            with self.assertRaises(ValueError):
                normalize(dict(row, provenance=dict(row["provenance"], **change)))

    def test_claim_priority_unknowns_and_optional_malformed_fields(self):
        row = film(2, P179=["Q3", "Q4"], P577=[year(1920)], P136=["Q900201"],
                   P345=["tt0000002", "tt0000001"], P57=["Q5"])
        claims = row["entity"]["claims"]
        claims["P577"].extend([claim("P577", year(2001), "preferred"),
                               claim("P577", year(2000), "preferred"),
                               claim("P577", year(1800), "deprecated"),
                               claim("P577", {**year(1850), "precision": 8}, "preferred")])
        claims["P136"].append({"rank": "preferred", "mainsnak": {"snaktype": "novalue"}})
        claims["P921"] = [None, {}, {"mainsnak": {"snaktype": "somevalue"}}]
        claims["P2047"] = [claim("P2047", []), claim("P2047", {"amount": 8})]
        m = normalize(row)
        self.assertEqual(m.release_year, 2000)
        self.assertEqual((m.genres, m.themes, m.creators, m.tags), ((), (), (), ()))
        self.assertIsNone(m.family_id)
        self.assertIsNone(m.minutes)
        self.assertEqual(m.to_database_record()["metadata_json"], {})

    def test_runtime_exact_ceiling_and_longest(self):
        one = lambda amount, unit: {"amount": amount, "unit": unit}
        for raw, result in ((one("+0.001", "Q25235"), 1), (one("+6210", "Q11574"), 104),
                            (one("+1.75", "Q25235"), 105), (one("+60.01", "Q7727"), 61),
                            (one("+1", "Q9"), None), (duration(2**31), None),
                            (duration(0), None), (one("+NaN", "Q7727"), None)):
            self.assertEqual(normalize(film(3, P2047=[raw])).minutes, result)
        self.assertEqual(normalize(film(3, P2047=[duration(90), duration(105)])).minutes, 105)

    def test_title_order_and_sparse_presentation(self):
        row = film(4, P1476=[{"text": "Cafe\u0301  Film"}], P577=[year(1800)])
        e = row["entity"]
        e["labels"] = {"en": {"value": "English title"}}
        self.assertEqual(normalize(row).title, "English title")
        self.assertEqual(normalize(row).original_title, "Café Film")
        e["claims"]["P1476"].append(claim("P1476", {"text": "Another"}))
        self.assertEqual(normalize(row).title, "English title")
        self.assertIsNone(normalize(row).original_title)
        e["labels"].update({k: {"value": k} for k in ("zh", "zh-tw", "zh-cn", "zh-hans")})
        e["aliases"] = {"zh": [{"value": "A"}, {"value": " A "}, {"value": "a"*201}]}
        m = normalize(row)
        self.assertEqual((m.title, m.original_title, m.alternative_titles), ("zh-hans", None, ("A",)))
        self.assertIsNone(exports(row, m)[1])
        e["claims"]["P1476"] = [claim("P1476", {"text": "a"*301})]
        self.assertIsNone(exports(row, normalize(row))[1])

    def test_multilingual_fallback_and_conflicting_originals(self):
        row = film(8, P364=["Q6"], P1476=[{"text": "Original"}, {"text": " Original "}])
        row["referenced"]["Q6"] = {"claims": {"P305": [claim("P305", "pt-BR")]}}
        entity = row["entity"]
        labels = entity["labels"] = {k: {"value": k} for k in
                                     ("fr", "de", "mul", "pt", "pt-br", "en", "zh-hant")}
        labels.update({"not_a_tag": {"value": "bad"}, "aa": {"language": "de", "value": "bad"},
                       "es": {"value": "  "}, "zh": {"value": 1}})
        for expected in ("zh-hant", "en"):
            self.assertEqual(normalize(row).title, expected)
            del labels[expected]
        self.assertEqual(normalize(row).title, "Original")
        entity["claims"]["P1476"].append(claim("P1476", {"text": "Conflict"}))
        for expected in ("pt-br", "pt", "mul", "de", "fr"):
            m = normalize(row)
            self.assertEqual(m.title, expected)
            self.assertIsNone(m.original_title)
            self.assertIsNone(exports(row, m)[1]["original_title"])
            del labels[expected]
        self.assertEqual(normalize(row).title, "Conflict")
        self.assertIsNone(normalize(row).original_title)
        entity["claims"].pop("P1476")
        self.assertIsNone(normalize(row))

    def test_no_labels_choose_by_original_language_then_code_and_text(self):
        raw = [{"text": "Autre", "language": "fr"}, {"text": "Zulu", "language": "kn"},
               {"text": "Alpha", "language": "kn"}, {"text": "A"}, {"text": "B", "language": "??"}]
        for choices in (raw, list(reversed(raw))):
            row = film(12, P364=["Q6"], P1476=choices)
            row["entity"]["labels"] = {}
            self.assertEqual(normalize(row).title, "Autre")
            for prop in ("P305", "P218", "P424"):
                row["referenced"]["Q6"] = {"claims": {prop: [claim(prop, "kn")]}}
                m = normalize(row)
                self.assertEqual(m.title, "Alpha")
                self.assertIsNone(m.original_title)
            row["entity"]["claims"]["P1476"].append(
                claim("P1476", {"text": "Earlier", "language": "kn"}, "deprecated"))
            self.assertEqual(normalize(row).title, "Alpha")
            row["entity"]["claims"]["P364"].append(claim("P364", "Q7"))
            self.assertEqual(normalize(row).title, "Autre")

    def test_chinese_original_before_english_but_after_chinese_label(self):
        for code in ("zh", "zh-Hant", "zh-cn"):
            row = film(13, P1476=[{"text": "原名", "language": code}])
            entity = row["entity"]
            entity["labels"] = {"en": {"value": "English"}}
            self.assertEqual((normalize(row).title, normalize(row).original_title), ("原名", "原名"))
            entity["claims"]["P1476"].append(claim("P1476", {"text": "Other", "language": "en"}))
            self.assertEqual(normalize(row).title, "原名")
            self.assertIsNone(normalize(row).original_title)
            entity["labels"]["zh-tw"] = {"value": "正名"}
            self.assertEqual(normalize(row).title, "正名")

    def test_wikimedia_label_alias_never_becomes_presentation_language(self):
        row = film(14, P364=["Q6"], P577=[year(2000)])
        claims = row["referenced"]["Q6"] = {"claims": {"P424": [claim("P424", "be-tarask")]}}
        labels = row["entity"]["labels"] = {k: {"value": k} for k in ("mul", "fr", "be-tarask", "be")}
        self.assertEqual(normalize(row).title, "be-tarask")
        self.assertIsNone(exports(row, normalize(row))[1]["original_language"])
        claims["claims"].update(P305=[claim("P305", "be")], P218=[claim("P218", "fr")])
        self.assertEqual(normalize(row).title, "be-tarask")
        self.assertEqual(exports(row, normalize(row))[1]["original_language"], "be")
        del labels["be-tarask"]
        self.assertEqual(normalize(row).title, "be")
        del labels["be"]
        self.assertEqual(normalize(row).title, "fr")
        for invalid in ("mul", "zxx", "und", "fr_", "fr-../", "fr--ca", "fr ", "fr-123456789", 7):
            claims["claims"] = {"P424": [claim("P424", invalid), claim("P424", "fr", "deprecated")]}
            self.assertEqual(normalize(row).title, "mul")

    def test_review_and_nested_provenance_survive_both_outputs(self):
        row = film(15, P1476=[{"text": "One", "language": "de"}, {"text": "Two", "language": "fr"}],
                   P577=[year(2018)])
        row["entity"]["labels"] = {}
        row["entity"]["id"] = "Q999"
        row["provenance"].update(url="https://example.invalid/Q999",
                                 review=["P921 Q7 synthetic topic", "P136 Q6 second flag"],
                                 acquisition={"batch": "A", "notes": [1, 2]})
        original = deepcopy(row)
        catalog, shown = io.StringIO(), io.StringIO()
        stats = ingest(stream([row]), source="wikidata", output=catalog, presentations=shown,
                       errors=io.StringIO(), snapshot=SNAPSHOT)
        self.assertEqual((stats["accepted"], stats["presentations"]), (1, 1))
        for record in (json.loads(catalog.getvalue()), json.loads(shown.getvalue())):
            self.assertEqual(record["item_key"], "movie:wikidata:Q15")
            self.assertIsNone(record["original_title"])
            for k, v in original["provenance"].items():
                self.assertEqual(record["provenance"][k], v)

    def test_language_limits_and_conflicts(self):
        row = film(5, P364=["Q6"], P577=[year(2000)])
        ref = row["referenced"]["Q6"] = {"claims": {"P218": [claim("P218", "en")]}}
        def lang():
            return exports(row, normalize(row))[1]["original_language"]
        self.assertEqual(lang(), "en")
        for code in ("zh-Hant", "es-419", "zh-hans", "en-GB-oxendict", "zxx"):
            ref["claims"]["P305"] = [claim("P305", code)]
            self.assertEqual(lang(), code if code in ("zh-Hant", "es-419") else None)
        ref["claims"]["P305"] = [claim("P305", "zh"), claim("P305", "en")]
        self.assertIsNone(lang())
        del ref["claims"]["P305"]
        row["entity"]["claims"]["P364"].append(claim("P364", "Q7"))
        self.assertIsNone(lang())

    def test_pair_publication_resume_and_no_orphans(self):
        rows = list(samples())
        with tempfile.TemporaryDirectory() as tmp:
            a, b = Path(tmp)/"a", Path(tmp)/"b"
            stats = write_pair(stream(rows + [rows[0], {}]), a, snapshot=SNAPSHOT, errors=io.StringIO())
            self.assertEqual((stats["accepted"], stats["skipped"], stats["malformed"],
                              stats["duplicate"], stats["presentations"]), (6, 1, 1, 1, 3))
            self.assertEqual(stats["unmapped_P136:Q999900"], 2)
            write_pair(stream(rows), b, snapshot=SNAPSHOT, errors=io.StringIO())
            for name in ("catalog.jsonl", "presentations.jsonl"):
                self.assertEqual((a/name).read_bytes(), (b/name).read_bytes())
            with self.assertRaises(ValueError):
                write_pair(stream(rows), b, snapshot=SNAPSHOT, errors=io.StringIO())
            out, shown = io.StringIO(), io.StringIO()
            result = ingest(stream(rows+[rows[0]]), source="wikidata", snapshot=SNAPSHOT,
                            output=out, presentations=shown, errors=io.StringIO(), after=3)
            self.assertEqual((result["accepted"], result["duplicate"], shown.getvalue()), (3, 1, ""))
            self.assertTrue({json.loads(x)["item_key"] for x in
                             (a/"presentations.jsonl").read_bytes().splitlines()} <=
                            {json.loads(x)["item_key"] for x in (a/"catalog.jsonl").read_bytes().splitlines()})

    def test_explicit_vocabulary_scoped_by_property_and_content(self):
        row = film(6, P136=["Q300", "Q900201"], P921=["Q301"], P179=["Q12", "Q12"])
        row["provenance"]["snapshot"] = "fixture-alt"
        row["vocabulary"] = {"P136": {"Q300": "犯罪"}}
        row["referenced"]["Q300"] = {"labels": {"zh": {"value": "喜剧"}}}
        first = WikidataMovieAdapter().normalize(row, snapshot="fixture-alt")
        self.assertFalse(first.genres or first.themes)
        self.assertEqual(first.family_id, "Q12")
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "words.json"
            path.write_text('{"P136":{"Q300":"恋爱"},"P921":{"Q301":"校园"}}', encoding="utf-8")
            mapping = Vocabulary.load(path)
            out, shown = io.StringIO(), io.StringIO()
            row["entity"]["claims"]["P577"] = [claim("P577", year(1995))]
            stats = ingest(stream([row]), source="wikidata", snapshot="fixture-alt",
                           output=out, presentations=shown, errors=io.StringIO(), vocabulary=mapping)
            c, p = json.loads(out.getvalue()), json.loads(shown.getvalue())
            self.assertEqual((c["genres"], c["themes"], c["tags"]), (["恋爱"], ["校园"], []))
            self.assertEqual(stats["unmapped_P136:Q900201"], 1)
            self.assertTrue(mapping.adapter.startswith("wikidata-movie-3+"))
            self.assertEqual(c["provenance"]["adapter"], mapping.adapter)
            self.assertEqual(p["provenance"]["adapter"], mapping.adapter)
            for malformed in ('{"P136":{"Q1":"未知"},"P921":{}}', '{"P136":{},"P136":{},"P921":{}}',
                              '{"P136":{},"P921":{"q7":"校园"}}'):
                path.write_text(malformed, encoding="utf-8")
                with self.assertRaises(ValueError):
                    Vocabulary.load(path)

    def test_invalid_json_and_no_partial_publish(self):
        with tempfile.TemporaryDirectory() as tmp:
            destination = Path(tmp) / "batch"
            with self.assertRaises(ValueError):
                write_pair(stream([film(1)]), destination, snapshot=SNAPSHOT,
                           errors=io.StringIO(), after=2)
            self.assertFalse(destination.exists())
            bad = io.StringIO('\n{"item_id":1,"item_id":2}\nNaN\n')
            stats = write_pair(bad, destination, snapshot=SNAPSHOT, errors=io.StringIO())
            self.assertEqual(stats["malformed"], 3)
            self.assertEqual((destination / "presentations.jsonl").read_bytes(), b"")

    def test_vocabulary_stays_separate_and_filterable(self):
        from backend.domains import recommend_from

        for prop, start, labels in (("P136", 900200, GENRES), ("P921", 900600, THEMES)):
            for i, label in enumerate(labels):
                row = film(i+1, **{prop: [f"Q{start+i}"]})
                m = normalize(row)
                self.assertEqual((m.genres, m.themes), ((label,), ()) if prop == "P136" else ((), (label,)))
                self.assertFalse(m.tags)
                result = recommend_from(catalog=lambda: [m], limit=1, excluded=[],
                                        filters={"domain": "movie", "themes": [label]})
                self.assertEqual(result[0]["evidence"], [label])

    def test_unknown_language_claim_uses_fallback_and_calendar_day(self):
        row = film(7, P364=["Q8"], P577=[{"time": "+1995-01-02T10:20:30Z", "precision": 11}])
        row["referenced"]["Q8"] = {"claims": {
            "P305": [{"rank": "normal", "mainsnak": {"snaktype": "novalue"}}],
            "P218": [claim("P218", "fr")]}}
        media = normalize(row)
        self.assertEqual(media.release_year, 1995)
        self.assertEqual(exports(row, media)[1]["original_language"], "fr")
