"""Which films are taken. The queries run on a made-up graph, see conftest.py."""
from collections import Counter
from datetime import date

import pytest

from app.wikidata.client import Stopped
from app.wikidata.pipeline import verify
from app.wikidata.selection import Selection
from tests.integration.wikidata.conftest import (
    ANIMATED_SHORT,
    EPISODE,
    HOUR,
    SECOND,
    SHORT,
    TV_FILM,
    FakeWikidata,
    claim,
    day,
    decades,
    film,
    item,
    length,
    rows,
)

DECADES = ((1980, 1989), (1990, 1999), (2000, 2009))


def selection(count, years=DECADES, **options):
    return Selection(**{"snapshot": "wikidata-2027-01-15", "as_of": date(2027, 1, 15), "count": count, "years": years,
                        **options})


def taken(world, tmp_path, count, years=((1990, 1999),), name="films.jsonl", **options):
    world.run(selection(count, years, **options), tmp_path / name)
    return [row["item_id"] for row in rows(tmp_path / name)]


def outcome(world, tmp_path, one, years=((1990, 1999),), **options):
    """Whether this film is taken out of two, and why not. The other one always qualifies."""
    world = FakeWikidata(one, film(11, "1995-05-05", labels={"zh": "陪衬"}), *world.entries.values())
    both = 2
    try:
        world.run(selection(both, years, **options), tmp_path / "two.jsonl")
        return "taken"
    except Stopped as stopped:
        assert "only 1 films qualify" in str(stopped)
        fetched = one["id"] in world.ids_asked_for()
        return "fetched" if fetched else "not a candidate"


@pytest.fixture
def empty():
    return FakeWikidata()


@pytest.mark.parametrize("one, expected", [
    (film(5, "1994-03-02"), "taken"),
    (film(5, "1994-03-02", kind="Q24869"), "taken"), (film(5, "1994-03-02", kind="Q29168811"), "taken"),
    (film(5, "1994-03-02", kind=SHORT), "not a candidate"), (film(5, "1994-03-02", kind=TV_FILM), "not a candidate"),
    (film(5, "1994-03-02", kind=EPISODE), "not a candidate"), (film(5, "1994-03-02", kind="Q5"), "not a candidate"),
    # Classified twice. The second one is only known to be a kind of short film from the classes.
    (film(5, "1994-03-02", claim("P31", item(SHORT))), "not a candidate"),
    (film(5, "1994-03-02", claim("P31", item(ANIMATED_SHORT))), "fetched"),
    (film(5, "1994-03-02", claim("P31", item(TV_FILM), rank="deprecated")), "taken"),
    (film(5, "1994-03-02", claim("P31", item(TV_FILM), rank="preferred")), "not a candidate"),
    # When it came out.
    (film(5, None), "not a candidate"), (film(5, "1989-12-31"), "not a candidate"), (film(5, "2000-01-01"), "not a candidate"),
    (film(5, "1990-01-01"), "taken"), (film(5, "1999-12-31"), "taken"),
    (film(5, "1994-00-00", precision=9), "taken"), (film(5, "1994-03-00", precision=10), "taken"),
    (film(5, "1990-00-00", precision=8), "fetched"), (film(5, "1990-00-00", precision=7), "fetched"),
    (film(5, "1994-03-02", claim("P577", day("1979-01-01"))), "fetched"),
    (film(5, "1994-03-02", claim("P577", day("2005-01-01"))), "taken"),
    (film(5, "1994-03-02", claim("P577", day("1979-01-01"), rank="deprecated")), "taken"),
    (film(5, "1979-03-02", claim("P577", day("1994-01-01"), rank="preferred")), "taken"),
    (film(5, "1994-03-02", claim("P577", None)), "taken"),
    # How long it is.
    (film(5, "1994-03-02", claim("P2047", length(39))), "fetched"), (film(5, "1994-03-02", claim("P2047", length(40))), "taken"),
    (film(5, "1994-03-02", claim("P2047", length(2399, SECOND))), "fetched"),
    (film(5, "1994-03-02", claim("P2047", length(2400, SECOND))), "taken"),
    (film(5, "1994-03-02", claim("P2047", length("1.5", HOUR))), "taken"),
    (film(5, "1994-03-02", claim("P2047", length(10)), claim("P2047", length(95))), "taken"),
    (film(5, "1994-03-02", claim("P2047", length(3, "Q573"))), "taken"), (film(5, "1994-03-02", claim("P2047", None)), "taken"),
    # A value of the wrong form must not stop everything else.
    (film(5, "1994-03-02", claim("P2047", item("Q1"))), "fetched"),
])
def test_what_counts_as_a_released_feature_film(empty, tmp_path, one, expected):
    assert outcome(empty, tmp_path, one) == expected


@pytest.mark.parametrize("released, precision, expected", [
    ("2027-01-15", 11, "taken"), ("2027-01-16", 11, "not a candidate"), ("2027-01-00", 10, "fetched"),
    ("2027-00-00", 9, "fetched"), ("2026-12-00", 10, "taken"), ("2026-00-00", 9, "taken"), ("2028-01-01", 11, "not a candidate"),
])
def test_a_film_that_may_not_be_out_yet_does_not_count(empty, tmp_path, released, precision, expected):
    """The run is on 2027-01-15. "2027" may mean any day of that year."""
    assert outcome(empty, tmp_path, film(5, released, precision=precision), ((1995, 1995), (2026, 2027))) == expected


@pytest.mark.parametrize("options, one, expected", [
    ({"min_minutes": 0}, film(5, "1994-03-02", claim("P2047", length(3))), "taken"),
    ({"exclude": (SHORT,)}, film(5, "1994-03-02", claim("P31", item(TV_FILM))), "taken"),
    ({"exclude": ()}, film(5, "1994-03-02", claim("P31", item(SHORT))), "taken"),
    ({"include": ("Q24869",), "years": ((1990, 1995),)}, film(5, "1994-03-02"), "not a candidate"),
    ({"require_chinese": True}, film(5, "1994-03-02", labels={"en": "a", "ja": "b"}), "fetched"),
    ({"require_chinese": True}, film(5, "1994-03-02", labels={"zh-tw": "片"}), "taken"),
    ({"require_properties": ("P136", "P57")}, film(5, "1994-03-02", claim("P136", item("Q1"))), "fetched"),
    ({"require_properties": ("P136",)}, film(5, "1994-03-02", claim("P136", None)), "fetched"),
])
def test_the_choice_can_be_changed(tmp_path, options, one, expected):
    companion = film(11, "1995-05-05", claim("P136", item("Q1")), claim("P57", item("Q2")), kind="Q24869",
                     labels={"zh": "陪衬"})
    world = FakeWikidata(one, companion)
    try:
        world.run(selection(2, **{"years": ((1990, 1999),), **options}), tmp_path / "two.jsonl")
        assert expected == "taken"
    except Stopped:
        assert expected == ("fetched" if one["id"] in world.ids_asked_for() else "not a candidate")


def test_every_range_gets_an_equal_share_and_the_rest_goes_to_the_first(world, tmp_path):
    world.run(selection(100), tmp_path / "films.jsonl")
    assert decades(tmp_path / "films.jsonl") == {1980: 34, 1990: 33, 2000: 33}
    assert verify(tmp_path / "films.jsonl")["report"]["per_range"] == {"1980-1989": 34, "1990-1999": 33, "2000-2009": 33}


def test_what_one_range_lacks_comes_from_the_others(world, tmp_path):
    world.run(selection(250), tmp_path / "films.jsonl")
    assert decades(tmp_path / "films.jsonl") == {1980: 70, 1990: 90, 2000: 90}
    assert len({row["item_id"] for row in rows(tmp_path / "films.jsonl")}) == 250


def test_with_too_few_films_there_is_no_file(world, tmp_path):
    with pytest.raises(Stopped, match="only 290 films qualify, not 291"):
        world.run(selection(291), tmp_path / "films.jsonl")
    assert [path.name for path in tmp_path.iterdir()] == ["films.jsonl.checkpoint"]


def test_the_same_selection_always_gives_the_same_films(world, tmp_path):
    first = taken(world, tmp_path, 60, DECADES)
    # Neither the size of the pages nor the order in which the entries come makes a difference.
    turned = FakeWikidata(*reversed(world.entries.values()))
    assert taken(turned, tmp_path, 60, DECADES, "again.jsonl", page_size=9) == first
    assert len(turned.asked) > len(world.asked)
    other = taken(world, tmp_path, 60, DECADES, "other.jsonl", seed="2")
    assert len(set(first) & set(other)) < 40


def test_a_larger_sample_contains_the_smaller_one(world, tmp_path):
    assert set(taken(world, tmp_path, 30, DECADES)) < set(taken(world, tmp_path, 90, DECADES, "more.jsonl"))


def test_popular_and_long_known_films_are_not_preferred(tmp_path):
    """Half of the films are on a hundred Wikipedias, and these have the lowest ids too."""
    links = {f"{n}wiki": {"site": f"{n}wiki", "title": "x", "badges": []} for n in range(100)}
    films = [film(1000 + n, "1995-05-05", sitelinks=links if n < 200 else {}) for n in range(400)]
    chosen = taken(FakeWikidata(*films), tmp_path, 100)
    assert 35 <= sum(int(qid[1:]) < 1200 for qid in chosen) <= 65
    plain = [film(1000 + n, "1995-05-05") for n in range(400)]
    assert taken(FakeWikidata(*plain), tmp_path, 100, name="plain.jsonl") == chosen


def test_pages_go_on_after_the_last_id_whatever_the_page_size(world, tmp_path):
    found = {}
    for size in (1, 5, 13, 5000):  # Thirteen films a year, so one of these ends exactly at the end of a page.
        output = tmp_path / f"{size}.jsonl"
        world.run(selection(26, ((1990, 1991),), page_size=size), output)
        found[size] = output.read_bytes()
        assert verify(output)["report"]["candidates"] == 26
    assert len(set(found.values())) == 1


def test_a_film_of_two_years_is_one_candidate(tmp_path):
    twice = [film(100 + n, "1989-06-01", claim("P577", day("1991-01-01"))) for n in range(3)]
    world = FakeWikidata(*twice, *(film(200 + n, "1992-06-01") for n in range(3)))
    world.run(selection(6, ((1980, 1989), (1990, 1999))), tmp_path / "films.jsonl")
    report = verify(tmp_path / "films.jsonl")["report"]
    assert (report["candidates"], report["per_range"]) == (6, {"1980-1989": 3, "1990-1999": 3})
    assert Counter(world.ids_asked_for()).most_common(1)[0][1] == 1


def test_classes_are_named_in_the_manifest_and_have_to_exist(world, tmp_path):
    world.run(selection(3), tmp_path / "films.jsonl")
    assert verify(tmp_path / "films.jsonl")["classes"] == {
        "Q11424": "film", "Q24869": "feature film", "Q29168811": "animated feature film", "Q24862": "short film",
        "Q506240": "television film", "Q21191270": "television series episode"}
    for problem, options in (("there is no class Q404", {"exclude": ("Q404",)}),
                             ("Q24862 is included, and below an excluded class", {"include": (SHORT,), "exclude": ("Q11424",)})):
        with pytest.raises(Stopped, match=problem):
            world.run(selection(3, **options), tmp_path / f"{len(problem)}.jsonl")
    world.merge(EPISODE, "Q11424")
    with pytest.raises(Stopped, match="class Q21191270 is now Q11424"):
        world.run(selection(3), tmp_path / "merged.jsonl")


@pytest.mark.parametrize("wrong", [
    {"snapshot": "mal-1"}, {"snapshot": "wikidata-"}, {"snapshot": "wikidata-1\n"}, {"count": 0}, {"count": -1},
    {"years": ()}, {"years": ((1999, 1990),)}, {"years": ((1990, 1999), (1999, 2005))}, {"years": ((2000, 2009), (1990, 1999))},
    {"years": ((1869, 1900),)}, {"years": ((2020, 2028),)}, {"include": ()}, {"include": ("Q0",)}, {"include": ("Q1 }",)},
    {"exclude": ("film",)}, {"include": ("Q24862",)}, {"exclude": tuple(f"Q{n}" for n in range(1, 50))}, {"min_minutes": -1},
    {"page_size": 0}, {"page_size": 10001}, {"require_properties": ("Q1",)}, {"languages": ("zh|en",)},
    {"previous": ("Q1", "Q1")}, {"previous": ("42",)}, {"previous": ("Q1", "Q2"), "count": 1},
])
def test_settings_that_make_no_sense_are_refused(wrong):
    with pytest.raises(ValueError, match=r"^\w+: expected ") as refused:
        selection(**{"count": 10, **wrong})
    assert str(refused.value).partition(":")[0] in wrong
