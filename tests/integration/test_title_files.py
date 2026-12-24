"""The file with Chinese and English names is checked before any database is asked. All names are invented."""
import json

import pytest

from app.catalog.titles import parse_titles

KEY = "movie:wikidata:Q900001"


def content(*items, **changes):
    return json.dumps({"schema_version": 1, "source": "wikidata", "snapshot": "synthetic-bilingual-1",
                       "items": list(items), **changes}).encode()


def item(key=KEY, zh="回声之城", en="City of Echoes", **changes):
    return {"item_key": key, "title_zh_cn": zh, "title_en": en, **changes}


@pytest.mark.parametrize("zh, en", [
    ("回声之城", None), (None, "City of Echoes"), (None, None), ("雾", "It"), ("界" * 300, "x" * 300),
    ("潮汐4：灯与海", "Élodie & “Co.” – 1/2"), ("片\u3000名", "👩‍🚀"),
])
def test_names_are_kept_as_they_are(zh, en):
    [found] = parse_titles(content(item(zh=zh, en=en))).items
    assert (found.title_zh_cn, found.title_en) == (zh, en)


@pytest.mark.parametrize("name", ["", " ", "\u3000", " x", "x ", "x\u00a0", "x\n", "a\nb", "a\tb", "a\x00b", "a\x85b", "x" * 301, 7,
                                  ["x"], "\ud800"])
@pytest.mark.parametrize("field", ["title_zh_cn", "title_en"])
def test_a_name_that_cannot_be_shown_is_refused_not_repaired(field, name):
    with pytest.raises(ValueError):
        parse_titles(content({**item(), field: name}))


@pytest.mark.parametrize("key", [
    "movie:wikidata:900001", "movie:wikidata:Q0", "movie:wikidata:q1", "movie:wikidata:Q1 ", "movie:wikidata:Q1\n",
    "movie:wikidata:Q" + "1" * 113, "anime:wikidata:Q900001", "movie:tmdb:603", "movie:wikidata:Q１", "", None, 1])
def test_only_films_of_wikidata(key):
    with pytest.raises(ValueError, match=r"^items\.1\.item_key: "):
        parse_titles(content(item(), item(key)))


@pytest.mark.parametrize("changes", [
    {"schema_version": 2}, {"schema_version": "1"}, {"schema_version": True}, {"source": "tmdb"}, {"source": "Wikidata"},
    {"snapshot": ""}, {"snapshot": None}, {"items": []}, {"items": {}}, {"locale": "zh-CN"},
    {"items": [item(f"movie:wikidata:Q{n}") for n in range(1, 5002)]},
])
def test_the_rest_of_the_file_has_to_be_right_too(changes):
    with pytest.raises(ValueError):
        parse_titles(content(**{"items": [item()], **changes}))


@pytest.mark.parametrize("name", ["title_zh_cn", "title_en", "item_key"])
def test_unknown_is_not_the_same_as_none(name):
    """A field that was forgotten would otherwise tell people that the film has no such name."""
    with pytest.raises(ValueError, match=rf"^items\.0\.{name}: Field required$"):
        parse_titles(content({k: v for k, v in item().items() if k != name}))


@pytest.mark.parametrize("extra", ["title", "poster_url", "title_zh_tw", "aliases"])
def test_nothing_else_comes_in_with_the_names(extra):
    with pytest.raises(ValueError, match=rf"^items\.0\.{extra}: "):
        parse_titles(content({**item(), extra: "x"}))


def test_a_film_can_only_be_named_once():
    other = "movie:wikidata:Q900002"
    with pytest.raises(ValueError, match=f"more than once: {KEY}$"):
        parse_titles(content(item(), item(other), item()))


@pytest.mark.parametrize("raw", [b"", b"[]", b"null", b"{", b"\xff\xfe", b'{"schema_version": 1}', b"[" * 10_000,
                                 content(item()) + content(item())])
def test_what_is_no_such_file(raw):
    with pytest.raises(ValueError):
        parse_titles(raw)


def test_a_mark_at_the_start_is_no_problem():
    assert parse_titles(b"\xef\xbb\xbf" + content(item())).snapshot == "synthetic-bilingual-1"


def test_messages_name_the_place_and_not_the_content():
    with pytest.raises(ValueError) as refused:
        parse_titles(content(*[item(f"movie:wikidata:Q{n}", zh=" secret ") for n in range(1, 13)]))
    message = str(refused.value)
    assert "secret" not in message and message.startswith("items.0.title_zh_cn: ") and message.endswith("; and 2 more")
    assert message.count("title_zh_cn") == 10
