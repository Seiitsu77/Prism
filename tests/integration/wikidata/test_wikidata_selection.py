"""Which films are taken. The queries run on a made-up graph, see conftest.py."""
from collections import Counter
from datetime import date

import pytest

from app.wikidata.client import Answer, Stopped
from app.wikidata.pipeline import verify
from app.wikidata.selection import SENSITIVE, VISIBILITY, Selection, is_sensitive
from tests.integration.wikidata.conftest import (
    ANIMATED_SHORT,
    BELOW_UNDECIDED,
    EPISODE,
    HOUR,
    PORNOGRAPHIC,
    PORNOGRAPHY,
    SECOND,
    SHORT,
    SUBGENRE,
    TV_FILM,
    UNDECIDED,
    FakeWikidata,
    claim,
    day,
    decades,
    entry,
    film,
    item,
    length,
    links,
    rows,
    shares,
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
    assert shares(verify(tmp_path / "films.jsonl")) == {"1980-1989": 34, "1990-1999": 33, "2000-2009": 33}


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
    everywhere = links(*(f"{n}wiki" for n in range(100)))
    films = [film(1000 + n, "1995-05-05", sitelinks=everywhere if n < 200 else {}) for n in range(400)]
    chosen = taken(FakeWikidata(*films), tmp_path, 100)
    assert 35 <= sum(int(qid[1:]) < 1200 for qid in chosen) <= 65
    plain = [film(1000 + n, "1995-05-05") for n in range(400)]
    assert taken(FakeWikidata(*plain), tmp_path, 100, name="plain.jsonl") == chosen


def test_pages_go_on_after_the_last_id_whatever_the_page_size(world, tmp_path):
    found = {}
    for size in (1, 5, 13, 5000):  # Twenty-six films, so one of these ends exactly at the end of a page.
        output = tmp_path / f"{size}.jsonl"
        world.run(selection(26, ((1990, 1991),), page_size=size), output)
        found[size] = output.read_bytes()
        assert verify(output)["report"]["candidates"] == 26
    assert len(set(found.values())) == 1


def test_a_film_of_two_years_is_one_candidate(tmp_path):
    twice = [film(100 + n, "1989-06-01", claim("P577", day("1991-01-01"))) for n in range(3)]
    world = FakeWikidata(*twice, *(film(200 + n, "1992-06-01") for n in range(3)))
    world.run(selection(6, ((1980, 1989), (1990, 1999))), tmp_path / "films.jsonl")
    manifest = verify(tmp_path / "films.jsonl")
    assert (manifest["report"]["candidates"], shares(manifest)) == (6, {"1980-1989": 3, "1990-1999": 3})
    assert Counter(world.ids_asked_for()).most_common(1)[0][1] == 1


# Pornographic films stay out, films about a difficult subject do not.


@pytest.mark.parametrize("one, expected", [
    (film(5, "1994-03-02", kind=PORNOGRAPHIC), "not a candidate"),
    (film(5, "1994-03-02", claim("P31", item(SUBGENRE))), "fetched"),
    (film(5, "1994-03-02", claim("P31", item(PORNOGRAPHIC)), claim("P31", item("Q24869"), rank="preferred")), "fetched"),
    *((film(5, "1994-03-02", claim("P136", item("Q70000")), claim("P136", item(genre))), "fetched")
      for genre in (PORNOGRAPHIC, PORNOGRAPHY, SUBGENRE)),
    # Another genre may be preferred. It still is one of its genres, unless somebody found that to be wrong.
    (film(5, "1994-03-02", claim("P136", item("Q70000"), rank="preferred"), claim("P136", item(PORNOGRAPHIC))), "fetched"),
    (film(5, "1994-03-02", claim("P136", item(PORNOGRAPHIC), rank="deprecated")), "taken"),
    # A documentary about it is something else, and so is anything that merely has a difficult subject.
    (film(5, "1994-03-02", claim("P921", item(PORNOGRAPHY))), "taken"),
    (film(5, "1994-03-02", claim("P136", None), claim("P921", item("Q70009"))), "taken"),
])
def test_pornographic_films_stay_out(tmp_path, one, expected):
    assert outcome(FakeWikidata(entry("Q70009", {"en": "pedophilia"})), tmp_path, one) == expected


def test_what_was_left_out_can_be_looked_up(tmp_path):
    """Otherwise nobody would notice if a harmless genre was filed under a wrong class."""
    one = film(5, "1984-03-02", claim("P136", item(PORNOGRAPHY)), claim("P31", item(SUBGENRE)))
    world = FakeWikidata(one, *(film(20 + n, "1996-05-05") for n in range(4)))
    manifest = world.run(selection(4, ((1980, 1989), (1990, 1999))), tmp_path / "films.jsonl")
    assert manifest["report"]["pornographic"] == {"Q5": [f"P31 {SUBGENRE} made-up kind of that kind", f"P136 {PORNOGRAPHY} pornography"]}
    assert manifest["report"]["rejected"] == manifest["report"]["strata"]["1980-1989"]["rejected"] == {"pornographic": 1}
    assert shares(manifest) == {"1980-1989": 0, "1990-1999": 4}


@pytest.mark.parametrize("kind", [*UNDECIDED, BELOW_UNDECIDED])
@pytest.mark.parametrize("property_", ["P31", "P136"])
@pytest.mark.parametrize("moved", [False, True])
def test_a_class_that_nobody_has_decided_about_stays_out_and_is_listed_on_its_own(tmp_path, moved, property_, kind):
    """It may be harmless, so somebody has to be able to find these films again."""
    films = [film(5, "1994-03-02", claim(property_, item(kind))), film(6, "1994-03-02", claim(property_, item(kind)),
                                                                       claim("P136", item(PORNOGRAPHY))), film(7, "1994-03-02")]
    world = FakeWikidata(*films)
    if moved:  # Even if Wikidata files them under something else by then.
        world.entries |= {qid: entry(qid, {"en": f"undecided {n}"}) for n, qid in enumerate(UNDECIDED)}
    with pytest.raises(Stopped, match="only 1 films qualify"):
        world.run(selection(2, ((1990, 1999),)), tmp_path / "all.jsonl")
    seed = next(s for s in map(str, range(99)) if selection(1, seed=s).in_order(["Q5", "Q6", "Q7"])[2] == "Q7")
    report = world.run(selection(1, ((1990, 1999),), seed=seed), tmp_path / "films.jsonl")["report"]
    name = world.entries[kind]["labels"]["en"]["value"]
    assert report["rejected"] == {"pending_classification": 1, "pornographic": 1}
    assert report["pending_classification"] == {"Q5": [f"{property_} {kind} {name}"]}
    assert set(report["pornographic"]) == {"Q6"} and f"{property_} {kind} {name}" in report["pornographic"]["Q6"]


@pytest.mark.parametrize("name, expected", [
    *((name, True) for name in ("pedophilia", "child grooming", "Child sexual abuse", "suicide", "suicidal ideation", "rape",
                                "pornography", "gay pornographic film", "erotic thriller", "history of torture", "incest", "Erotic thriller", "RAPE",
                                "sex abuse scandal", "spouse abuse", "spousal abuse", "domestic abuse", "psychological abuse", "emotional abuse")),
    *((name, False) for name in ("drama film", "homosexuality", "LGBTQ-related film", "sexuality", "coming of age", "war",
                                 "drug addiction", "psychotherapeutic drama", "grape harvest", "homoerotic", "childhood", "",
                                 "substance abuse", "abuse of power", "sex comedy", "prostitution", "splatter film", "genocide")),
])
def test_which_topics_need_a_look(name, expected):
    assert is_sensitive(name, SENSITIVE) is expected


# As few requests as it takes.


def test_only_as_many_films_are_fetched_as_are_missing(world, tmp_path):
    world.run(selection(5, ((1990, 1999),)), tmp_path / "five.jsonl")
    assert [len(batch) for batch in world.batches()] == [5]
    world.asked = []
    world.run(selection(120, ((1990, 1999),)), tmp_path / "many.jsonl")
    assert [len(batch) for batch in world.batches()] == [50, 50, 20]


def test_a_stratum_with_many_unsuitable_films_gets_larger_batches(tmp_path):
    """Going by what was found so far. Three in four are too short here."""
    films = [film(1000 + n, "1995-05-05", *([claim("P2047", length(5))] if n % 4 else [])) for n in range(400)]
    world = FakeWikidata(*films)
    report = world.run(selection(40, ((1990, 1999),)), tmp_path / "films.jsonl")["report"]
    sizes = [len(batch) for batch in world.batches()]
    assert sizes[0] == 40 and sizes[1] == 50 and len(sizes) <= 7
    assert report["fetched"] == sum(sizes) == len(set(world.ids_asked_for()))
    assert report["looked_at"] == 40 + report["rejected"]["too_short"] <= report["fetched"]
    tally = report["strata"]["1990-1999"]
    assert (tally["looked_at"], tally["films"], tally["rejected"]) == (report["looked_at"], 40, report["rejected"])


@pytest.mark.parametrize("options, queries", [
    ({}, [(1980, 1989), (1990, 1999), (2000, 2009)]), ({"years_per_query": 100}, [(1980, 1989), (1990, 1999), (2000, 2009)]),
    ({"years_per_query": 4}, [(d + a, d + b) for d in (1980, 1990, 2000) for a, b in ((0, 3), (4, 7), (8, 9))]),
    ({"years_per_query": 1}, [(year, year) for year in range(1980, 2010)]),
])
def test_how_many_years_a_query_covers_makes_no_difference(world, tmp_path, options, queries):
    world.run(selection(60), tmp_path / "usual.jsonl")
    world.asked = []
    world.run(selection(60, **options), tmp_path / "films.jsonl")
    assert world.queries() == queries
    assert (tmp_path / "films.jsonl").read_bytes() == (tmp_path / "usual.jsonl").read_bytes()


def test_a_query_that_is_too_much_is_divided_and_that_is_remembered(world, tmp_path):
    """The service gives up after a minute. What it cannot do for ten years it may do for five."""
    world.run(selection(60), tmp_path / "usual.jsonl")
    world.asked, world.widest = [], 3
    world.faults = {8: KeyboardInterrupt}
    with pytest.raises(KeyboardInterrupt):
        world.run(selection(60), tmp_path / "films.jsonl")
    manifest = world.run(selection(60), tmp_path / "films.jsonl")
    assert (tmp_path / "films.jsonl").read_bytes() == (tmp_path / "usual.jsonl").read_bytes()
    # Every failure was waited for twice, and not once more after the interruption, which came at 1983-1985.
    assert world.queries() == [(1980, 1989)] * 2 + [(1980, 1984)] * 2 + [(1980, 1982)] + [(1983, 1985)] * 2 + [
        (1986, 1988), (1989, 1989)] + [(d + a, d + b) for d in (1990, 2000) for a, b in ((0, 2), (3, 5), (6, 8), (9, 9))]
    assert manifest["requests"]["failed"] == {"HTTP 500": 4, "KeyboardInterrupt": 1}


def test_a_single_year_that_is_too_much_is_no_reason_to_go_on_without_it(world, tmp_path):
    world.widest = 0
    with pytest.raises(Stopped, match="5 attempts failed, the last one with HTTP 500"):
        world.run(selection(60), tmp_path / "films.jsonl")
    assert Counter(world.queries())[(1980, 1980)] == 5


def test_a_later_page_that_is_too_much_does_not_lose_the_earlier_ones(world, tmp_path):
    world.run(selection(60), tmp_path / "usual.jsonl")
    world.asked, world.faults = [], {n: Answer(504, {}, b"") for n in (4, 5)}  # The second page of the first decade.
    world.run(selection(60, page_size=50), tmp_path / "films.jsonl")
    assert (tmp_path / "films.jsonl").read_bytes() == (tmp_path / "usual.jsonl").read_bytes()
    assert world.queries()[:5] == [(1980, 1989)] * 3 + [(1980, 1984), (1985, 1989)]


@pytest.mark.parametrize("fault", [ConnectionResetError, lambda: Answer(429, {}, b"")])
def test_a_smaller_query_is_no_help_against_other_failures(world, tmp_path, fault):
    world.faults = {n: fault for n in range(3, 8)}
    with pytest.raises(Stopped, match="5 attempts failed"):
        world.run(selection(60), tmp_path / "films.jsonl")
    assert world.queries() == [(1980, 1989)] * 5


@pytest.mark.parametrize("size", [1, 2, 3])
def test_no_candidate_is_lost_between_two_pages(tmp_path, size):
    """These ids follow each other without a gap."""
    world = FakeWikidata(*(film(1000 + n, "1995-05-05") for n in range(7)))
    assert world.run(selection(7, page_size=size), tmp_path / "films.jsonl")["report"]["candidates"] == 7


def test_a_film_does_not_count_for_a_decade_that_the_query_service_got_wrong(tmp_path):
    """Its copy may still have a later date. The film belongs to the eighties, where nobody listed it."""
    world = FakeWikidata(film(5, "1985-05-05"), film(6, "1995-05-05"), film(7, "1985-05-05"))
    world._query = FakeWikidata(film(5, "1995-05-05"), film(6, "1995-05-05"), film(7, "1985-05-05"))._query
    with pytest.raises(Stopped, match="only 2 films qualify, not 3"):
        world.run(selection(3), tmp_path / "films.jsonl")
    assert "Q5" in world.ids_asked_for()


# By visibility.


def seen_by(number, pages, *extra, released="1995-05-05", **changes):
    return film(number, released, *extra, sitelinks=links(*(f"x{n}wiki" for n in range(pages))), **changes)


def test_equal_shares_by_visibility(tmp_path):
    """Nearly all of the films are unknown, as in reality."""
    counts = [0] * 200 + [1] * 60 + [2] * 40 + [3] * 20 + [9] * 20 + [10] * 15 + [29] * 15 + [30] * 10 + [90] * 10
    world = FakeWikidata(*(seen_by(1000 + n, pages, released=f"{1980 + n % 30}-05-05") for n, pages in enumerate(counts)))
    manifest = world.run(selection(50, visibility=VISIBILITY), tmp_path / "films.jsonl")
    assert shares(manifest) == {"0 pages": 10, "1-2 pages": 10, "3-9 pages": 10, "10-29 pages": 10, "30+ pages": 10}
    assert {name: tally["candidates"] for name, tally in manifest["report"]["strata"].items()} == {
        "0 pages": 200, "1-2 pages": 100, "3-9 pages": 40, "10-29 pages": 30, "30+ pages": 20}
    assert manifest["report"]["wikipedias"] == {"0": 10, "1-2": 10, "3-9": 10, "10-29": 10, "30+": 10}
    assert len(manifest["report"]["decades"]) == 3
    assert world.queries() == [(1980, 1989), (1990, 1999), (2000, 2009)]  # The same few queries for all of them.
    # A stratum that has too few films leaves its share to the others.
    assert shares(world.run(selection(150, visibility=VISIBILITY), tmp_path / "more.jsonl"))["30+ pages"] == 20


def test_the_page_count_of_the_entry_decides(tmp_path):
    """The query service may be behind."""
    world = FakeWikidata(*(seen_by(100 + n, 0) for n in range(5)), *(seen_by(200 + n, 5) for n in range(5)))
    behind = FakeWikidata(*world.entries.values(), *(seen_by(200 + n, 0) for n in range(4)))
    world._query = behind._query
    with pytest.raises(Stopped, match="only 6 films qualify, not 8"):
        world.run(selection(8, visibility=((0, 0), (3, 9))), tmp_path / "films.jsonl")


def test_other_projects_are_not_counted_as_wikipedias(tmp_path):
    sites = links("zhwiki", "zh_yuewiki", "commonswiki", "enwikiquote", "wikidatawiki", "specieswiki")
    world = FakeWikidata(film(5, "1995-05-05", sitelinks=sites))
    manifest = world.run(selection(1, visibility=((3, 9),)), tmp_path / "films.jsonl")
    assert (shares(manifest), manifest["report"]["wikipedias"]) == ({"3-9 pages": 1}, {"1-2": 1})


def test_classes_are_named_in_the_manifest_and_have_to_exist(world, tmp_path):
    world.run(selection(3), tmp_path / "films.jsonl")
    assert verify(tmp_path / "films.jsonl")["classes"] == {
        "Q11424": "film", "Q24869": "feature film", "Q29168811": "animated feature film", "Q24862": "short film",
        "Q506240": "television film", "Q21191270": "television series episode",
        "Q185529": "pornographic film", "Q291": "pornography", "Q2292320": "undecided 0", "Q141693752": "undecided 1"}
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
    {"page_size": 0}, {"page_size": 100_001}, {"require_properties": ("Q1",)}, {"languages": ("zh|en",)},
    {"visibility": ((3, 2),)}, {"visibility": ((-1, 2),)}, {"visibility": ((0, 2), (2, 5))}, {"visibility": ((3, None), (5, 6))},
    {"visibility": ((5, 6), (0, 2))}, {"years_per_query": 0}, {"sensitive": ("war", " ")}, {"avoid": ("42",)},
    {"pending": ("film",)}, {"uniform_percent": 101}, {"uniform_percent": -1}, {"uniform_percent": 0.5}, {"cap_percent": 0},
    {"cap_percent": 101}, {"previous": ("Q1", "Q2"), "avoid": ("Q2",)}, {"previous": ("Q1", "Q1")}, {"previous": ("42",)}, {"previous": ("Q1", "Q2"), "count": 1},
])
def test_settings_that_make_no_sense_are_refused(wrong):
    with pytest.raises(ValueError, match=r"^\w+: expected ") as refused:
        selection(**{"count": 10, **wrong})
    assert str(refused.value).partition(":")[0] in wrong
