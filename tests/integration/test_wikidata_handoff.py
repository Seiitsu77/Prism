"""The formats agreed for Wikidata, checked against the examples in the document the adapter is written from.

There is no adapter here: the recommendation module owns it. No network and no database, and every work is invented.
"""
import io
import json
import re
from inspect import signature
from pathlib import Path

import pytest

from app.agent.genres import MOVIE_GENRES
from app.agent.lexicon import MARKS, THEMES
from app.catalog.converted import LAST_DRAFT
from app.catalog.media import to_media
from app.catalog.presentations import PresentationRecord
from app.catalog.records import MediaRecord, parse, parse_records
from backend.domains.media import Media, Provenance
from ml import ingest
from ml.adapters import Adapter

DOCUMENT = (Path(__file__).parents[2] / "docs/agent/wikidata-adapter-handoff.md").read_text("utf-8")
ENTITY, WORK, SHOWN = map(json.loads, re.findall(r"^```json\n(.*?)^```", DOCUMENT, re.MULTILINE | re.DOTALL))
CONVERTED = to_media({**WORK, "relations": []})  # What an adapter has to make of ENTITY.


def media(**fields):
    return Media(**{"item_key": "movie:wikidata:Q900001", "title": "灯塔里的钟",
                    "provenance": Provenance("wikidata-2027-01-15"), **fields})


def imported(row):
    accepted, rejected = parse_records([json.dumps(row, ensure_ascii=False)])
    return accepted[0].media if accepted else rejected[0]


def shown(row):
    accepted, rejected = parse([json.dumps(row)], PresentationRecord, lambda record: (record.item_key, record.source))
    return accepted[0].media if accepted else rejected[0]


def written(record, source):
    """The two documented lines that the program writing the catalogue file has to add."""
    row = record.to_database_record()
    row["provenance"] = {**source["provenance"], "adapter": "wikidata-movie-1", **row["provenance"]}
    return row


def test_the_documented_work_is_what_the_module_exports_and_the_import_takes():
    assert written(CONVERTED, ENTITY) == WORK
    record = imported(WORK)
    assert isinstance(record, MediaRecord)
    assert record.provenance.retrieved_at.isoformat() == "2027-01-15T03:00:00+00:00"


def test_the_export_and_the_import_have_the_same_fields():
    for record in (media(), CONVERTED):
        assert set(MediaRecord.model_fields) - set(record.to_database_record()) == {"relations", "research_only"}
        assert set(record.to_database_record()) <= set(MediaRecord.model_fields)
        assert isinstance(imported(record.to_database_record()), MediaRecord)


def test_the_converter_command_needs_no_new_interface(monkeypatch):
    class Stub:  # Returns a fixed record. It reads nothing from the entity.
        def normalize(self, row, *, snapshot):
            assert (row, snapshot) == (ENTITY, "wikidata-2027-01-15")
            return CONVERTED

    assert list(signature(Stub.normalize).parameters) == list(signature(Adapter.normalize).parameters)
    monkeypatch.setitem(ingest.ADAPTERS, "wikidata", Stub())
    output, errors = io.StringIO(), io.StringIO()
    stats = ingest.ingest(io.StringIO(json.dumps(ENTITY) + "\n"), source="wikidata", snapshot="wikidata-2027-01-15",
                          output=output, errors=errors, database=True)
    assert (stats["accepted"], errors.getvalue()) == (1, "")
    assert isinstance(imported(json.loads(output.getvalue())), MediaRecord)


def test_the_documented_entity_carries_what_the_outputs_need():
    assert WORK["item_key"] == f"movie:wikidata:{ENTITY['item_id']}"
    claims = ENTITY["entity"]["claims"]
    values = [claim["mainsnak"]["datavalue"]["value"] for name in ("P136", "P57", "P272", "P179", "P364")
              for claim in claims.get(name, []) if claim["mainsnak"]["snaktype"] == "value"]
    assert {value["id"] for value in values} == set(ENTITY["referenced"])


def test_the_documented_presentation_is_accepted_and_agrees_with_the_work():
    assert isinstance(shown(SHOWN), PresentationRecord)
    for name in ("item_key", "source", "original_title", "release_year"):
        assert SHOWN[name] == WORK[name]
    assert SHOWN["provenance"] == {**ENTITY["provenance"], "adapter": WORK["provenance"]["adapter"]}


@pytest.mark.parametrize("change", [
    {"original_title": "x" * 301}, {"original_language": "zh-hans"}, {"original_language": "en-GB-oxendict"},
    {"release_year": 1869}, {"release_year": 9999}, {"description": "自编简介"}, {"poster_url": "https://example.invalid"},
    {"genres": ["悬疑"]}, {"original_title": None, "original_language": None, "release_year": None},
    {"provenance": {"snapshot": "wikidata-2027-01-15"}},
    {"provenance": {"snapshot": "wikidata-2027-01-15", "retrieved_at": "2027-01-15T03:00:00"}},
])
def test_a_presentation_outside_the_documented_limits_is_refused(change):
    assert shown({**SHOWN, **change}).reason == "invalid"


@pytest.mark.parametrize("language", ["en", "zh-Hant", "es-419", None])
def test_documented_languages_are_accepted(language):
    assert shown({**SHOWN, "original_language": language}).original_language == language


@pytest.mark.parametrize("allowed, refused", [
    *(({name: ("x" * 200,)}, {name: ("x" * 201,)})
      for name in ("alternative_titles", "genres", "themes", "tags", "studios", "platforms")),
    ({"family_id": "x" * 200}, {"family_id": "x" * 201}),
    ({"minutes": 2**31 - 1}, {"minutes": 2**31}),
    ({"rating_count": 2**63 - 1}, {"rating_count": 2**63}),
    ({"title": "a b"}, {"title": "a\0b"}),
])
def test_what_the_module_allows_and_the_import_refuses(allowed, refused):
    """Both build a Media. An adapter has to keep to the narrower limits itself, or lose the whole line."""
    assert isinstance(imported(media(**allowed).to_database_record()), MediaRecord)
    assert imported(media(**refused).to_database_record()).reason == "invalid"


@pytest.mark.parametrize("change", [
    {"item_key": "movie:mal:1"}, {"item_key": "movie:movielens:1"}, {"provenance": {"snapshot": "mal-1"}},
    {"provenance": {"snapshot": "s", "dataset": "MovieLens"}},
])
def test_the_import_refuses_research_records_whatever_the_module_does(change):
    """From the raw line: the module may already refuse to build such a Media, which is not relied on."""
    assert imported({"schema_version": 1, "item_key": "movie:wikidata:Q900001", "title": "灯塔里的钟",
                     "provenance": {"snapshot": "s"}, **change}).reason == "research_only"


def test_the_module_builds_nothing_from_movielens():
    with pytest.raises(ValueError):
        media(item_key="movie:movielens:1")


def test_the_document_asks_for_a_vocabulary_that_the_check_accepts():
    assert LAST_DRAFT == 3 and f"第 {LAST_DRAFT} 版 `ml/catalog_5000_vocabulary.json` 是 {len(MOVIE_GENRES)} 个类型的提案" in DOCUMENT
    assert f"逐项签核后另存为第 {LAST_DRAFT + 1} 版" in DOCUMENT and "python -m app.catalog verify-converted" in DOCUMENT
    assert "只用 `ml.catalog_5000 convert`" in DOCUMENT


def test_the_documented_words_are_the_ones_the_assistant_knows():
    themes, only_movies = (tuple(line.split("、")) for line in re.findall(r"^> (.+)$", DOCUMENT, re.MULTILINE))
    assert themes == THEMES and only_movies == tuple(MARKS.values())
    assert f"目前认识这 {len(THEMES)} 个" in DOCUMENT and f"电影另外认识 {len(MARKS)} 个" in DOCUMENT
    assert f"首批的 {len(MOVIE_GENRES)} 个目标类型是：{'、'.join(MOVIE_GENRES)}。" in DOCUMENT
