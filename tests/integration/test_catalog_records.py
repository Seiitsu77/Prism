"""The import format. Needs no database. Every record here is invented."""
import json
import re

import pytest

from app.catalog.records import parse_records

MINIMAL = {"schema_version": 1, "item_key": "anime:synthetic:1", "title": "光之匣",
           "provenance": {"snapshot": "fixture-1"}}
OMIT = object()


def parse_one(**changes):
    record = {k: v for k, v in {**MINIMAL, **changes}.items() if v is not OMIT}
    accepted, rejected = parse_records([json.dumps(record)])
    assert len(accepted) + len(rejected) == 1
    return (accepted or rejected)[0]


def test_a_minimal_record_leaves_everything_else_unknown():
    media = parse_one().media
    assert (media.domain, media.source, media.external_id) == ("anime", "synthetic", "1")
    unknown = media.model_dump(exclude={*MINIMAL, "domain", "source", "external_id", "research_only"})
    assert set(map(repr, unknown.values())) == {"None", "[]", "{}"}


@pytest.mark.parametrize("changes", [
    {"episodes": 1, "minutes": 2**31 - 1}, {"episodes": None, "minutes": None},
    {"creators": ["甲", {"name": "乙", "role": "导演"}, None]}, {"metadata_json": {"a": {"b": [1, None, "c"]}}},
    {"quality_prior": 0, "popularity": 1e300, "rating_count": 2**63 - 1, "release_year": 9999},
    {"provenance": {"snapshot": "s", "retrieved_at": "2026-03-01T08:00:00+08:00", "anything": {"else": [1]}}},
    {"domain": "anime", "source": "synthetic", "external_id": "1"}, {"research_only": False},
    {"item_key": "game:synthetic:a-b.c"}, {"item_key": "tv:synthetic:" + "x" * 115},
])
def test_valid_values(changes):
    assert hasattr(parse_one(**changes), "media")


@pytest.mark.parametrize("field, value", [
    *(("schema_version", v) for v in (OMIT, 0, 2, "1", True, 1.0)),
    *(("item_key", v) for v in (OMIT, None, 1, "anime:1", "anime::1", "anime:synthetic:", "book:synthetic:1",
                                "anime:Synthetic:1", "anime:synthetic:a b", "anime:synthetic:1\n",
                                "anime:synthetic:" + "x" * 113, "anime:synthetic:a:b")),
    *(("title", v) for v in (OMIT, None, "", " \t")),
    *((f, v) for f in ("episodes", "minutes") for v in (0, -1, 1.5, 12.0, "12", True, 2**31)),
    *(("creators", v) for v in (None, "甲", {"name": "甲"})),
    *(("metadata_json", v) for v in (None, "{}", [], {"a": float("nan")}, {"a": {"b\x00": 1}})),
    *(("provenance", v) for v in (
        OMIT, None, "fixture-1", {}, {"snapshot": None}, {"snapshot": " "}, {"dataset": "synthetic"},
        *({"snapshot": "s", "retrieved_at": t} for t in (1700000000, "2026-03-01", "2026-03-01T08:00:00", "soon")))),
    *(("relations", v) for v in (None, [1], [""], [{"relation": "sequel_of"}], [{"item_key": "anime:synthetic:2"}])),
    *(("genres", v) for v in (None, "悬疑", [""], [1], ["x" * 201])),
    ("quality_prior", 8.5), ("quality_prior", -0.1), ("popularity", float("inf")), ("rating_count", -1),
    ("rating_count", 2**63), ("release_year", 0), ("release_year", "2026"),
    ("domain", "movie"), ("source", "demo"), ("external_id", 1), ("semantic_text", None), ("title\x00", "x"),
])
def test_invalid_values_name_the_field(field, value):
    result = parse_one(**{field: value})
    assert result.reason == "invalid" and result.problems
    if "\x00" not in field and "finite" not in result.problems[0] and "NUL" not in result.problems[0]:
        assert field in result.problems[0]


def test_every_problem_is_listed_without_repeating_the_data():
    result = parse_one(episodes=0, minutes="secret-value", unexpected="secret-value")
    assert [p.split(":")[0] for p in result.problems] == ["episodes", "minutes", "unexpected"]
    assert "secret-value" not in str(result)


@pytest.mark.parametrize("changes", [
    {"research_only": True}, {"research_only": "yes"}, {"research_only": None},
    {"provenance": {"snapshot": "s", "research_only": True}},
    {"item_key": "movie:movielens:1"}, {"item_key": "movie:MovieLens-32m:1"}, {"source": "movielens"},
    {"item_key": "anime:mal:1"}, {"item_key": "anime:mal-2020:1"}, {"item_key": "anime:myanimelist:1"},
    {"provenance": {"snapshot": "MAL"}}, {"provenance": {"snapshot": "s", "dataset": "Anime Compass"}},
    {"provenance": {"snapshot": "s", "dataset": "MovieLens 32M"}}, {"provenance": {"snapshot": "movielens-32m"}},
    # Named as research data even if the rest does not fit the format either.
    {"research_only": True, "schema_version": OMIT, "item_key": "movie:movielens:1", "genres": None},
])
def test_research_records_are_refused_as_such(changes):
    assert parse_one(**changes).reason == "research_only"


def test_names_that_only_begin_alike_are_not_research_data():
    assert parse_one(item_key="movie:malmo:1", provenance={"snapshot": "Malta 2026"}).media.source == "malmo"


PICTURE, PAGE = "https://pictures.example.invalid/a.jpg", "https://www.wikidata.org/wiki/Q1"


@pytest.mark.parametrize("changes, where", [
    *(({"provenance": {"snapshot": "s", **more}}, "provenance") for more in (
        {"page": PAGE}, {"url": PICTURE}, {"url": PICTURE + "?w=1"}, {"url": f"{PAGE}?of=cover.png&w=5"},
        {"url": f"{PAGE} {PAGE}"}, {"url": "//www.wikidata.org/wiki/Q1"}, {"url": "ftp://example.invalid/a"},
        {"url": "https://www.themoviedb.org/movie/1"}, {"license": "https://www.themoviedb.org/terms"},
        {"url": "https://example.invalid/?to=https%3A%2F%2Fimage.tmdb.org%2Fa"}, {"license": "TMDB"},
        {"more": {"url": PAGE}}, {"more": [[{"a": {"b": PICTURE}}]]}, {"more": {"posterUrl": None}},
        {"more": {"Image": "a"}}, {"more": {"tmdb": 1}}, {"more": "The Movie DB"}, {"more": "from MAL"},
        {"more": "covers/a.WEBP"}, {"more": "data:image/png;base64,AAAA"}, {"more": "https:\\/\\/example.invalid"},
        {"untyped_relations": ["movie:tmdb:1"]},
        # What looks like one harmless link, and is something else as well.
        {"url": "https://example.invalid/%74mdb/1"}, {"url": "https://example.invalid/%2574mdb/1"},
        {"url": "https://example.invalid/a%2Ejpg"}, {"url": "https://example.invalid/a.jpg/x"},
        {"url": f"https://example.invalid/?of={PAGE}"}, {"url": "https://somebody@example.invalid/"},
        {"url": "https://example.invalid\\a"}, {"url": "https:///a"}, {"url": "https://[a"},
        {PAGE: 1}, {"more": {"//example.invalid/a": 1}}, {"more": [{"data:image/png;base64,AAAA": None}]},
        {"covers/a.jpg": 1})),
    *(({"metadata_json": more}, "metadata_json") for more in (
        {"a": PAGE}, {"url": PAGE}, {PAGE: {}}, {"thumbnail": "x"}, {"backdrop_path": "/x"}, {"a": [{"source": "anime-compass"}]}, {"a": "b.jpg"})),
    *(({name: text}, name) for name in ("title", "original_title", "description")
      for text in (PICTURE, f"见 {PAGE}", "//example.invalid/a", "来自 TMDB", "看 //example.invalid", "A // B",
                   "www.example.invalid/a", "/covers/a.jpg")),
    *(({name: ["好", PICTURE]}, name)
      for name in ("alternative_titles", "genres", "themes", "tags", "studios", "platforms", "creators")),
    ({"creators": [{"name": "乙", "photo": "a"}]}, "creators"), ({"family_id": "tmdb-1"}, "family_id"),
    ({"item_key": "anime:tmdb:1"}, "item_key"), ({"item_key": "anime:themoviedb:1"}, "item_key"),
    ({"relations": ["movie:tmdb:1"]}, "relations"), ({"relations": [{"relation": "x", "item_key": "movie:mal:1"}]},
                                                     "relations"),
])
def test_what_nobody_has_cleared_is_refused_wherever_it_is(changes, where):
    result = parse_one(**changes)
    assert result.reason == "not_cleared"
    [problem] = result.problems
    assert problem.startswith(f"{where}: ") and not re.search("example|wikidata|tmdb|jpg|//", problem)


@pytest.mark.parametrize("changes", [
    *({"title": title, "original_title": title, "description": title} for title in (
        "Mal", "Le Mal de pierres", "MAL：起源", ".hack//SIGN", "Fate//Zero", "WWW: What a Wonderful World",
        "Image", "Data: 1", "9:30", "海报 Poster", "Malcolm X", "The Movie", "a.k.a. jpg", "S.W.A.T.", "x.com")),
    {"creators": ["Mal Young", {"name": "Mal", "role": "导演"}]}, {"genres": ["image"], "studios": ["Mal"]},
    {"provenance": {"snapshot": "wikidata-1", "retrieved_at": "2027-01-15T03:00:00Z", "url": PAGE, "revision": "12",
                    "license": "CC0-1.0", "adapter": "wikidata-movie-3+v4+0a1b", "dataset": "wikidata",
                    "semantic_fields": [], "source_revision": "wikidata-1", "review": ["P921 Q900601 suicide"],
                    "untyped_relations": []}},
    {"provenance": {"snapshot": "s", "license": "https://creativecommons.org/publicdomain/zero/1.0/"}},
    {"provenance": {"snapshot": "s", "url": "https://www.wikidata.org/wiki/%E7%81%AF%E5%A1%94_(film)?a=b&c=d//e"}},
    {"provenance": {"snapshot": "s", "url": "http://www.wikidata.org/wiki/Q1?a=b#c", "more": {"else": [1, None, True]}}},
    {"metadata_json": {"animal": "minimal", "normal": 1.5}}, {"item_key": "anime:malta:1"},
])
def test_what_only_looks_alike_is_kept(changes):
    assert hasattr(parse_one(**changes), "media"), parse_one(**changes)


def test_unreadable_lines_do_not_stop_the_others():
    good = json.dumps(MINIMAL, ensure_ascii=False).encode()
    lines = [b"\xef\xbb\xbf" + good + b"\r\n", b"{", b"", b"\xff", b"[]", b"[" * 100_000, b"9" * 5000,
             good.replace(b":1\"", b":2\"")]
    accepted, rejected = parse_records(lines)
    assert [(a.number, a.media.item_key) for a in accepted] == [(1, "anime:synthetic:1"), (8, "anime:synthetic:2")]
    assert [r.number for r in rejected] == [2, 3, 4, 5, 6, 7]
    assert {r.reason for r in rejected} == {"invalid_json", "invalid"}


def test_the_first_valid_record_with_a_key_counts():
    lines = [json.dumps({**MINIMAL, **change}) for change in ({"episodes": 0}, {"title": "甲"}, {"title": "乙"})]
    accepted, rejected = parse_records(lines)
    assert [a.media.title for a in accepted] == ["甲"]
    assert [(r.number, r.reason) for r in rejected] == [(1, "invalid"), (3, "duplicate")]
    assert rejected[1].problems == ("same key as record 2",)
