"""Groups by visibility that are divided among the years, and the second file for films that a person has to look at."""
import json
import multiprocessing
import os
import random
from collections import Counter
from datetime import date
from fractions import Fraction
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest

from app.wikidata import pipeline
from app.wikidata.client import Answer, Stopped
from app.wikidata.groups import Eligibility, Group, Plan, allocate, read_plan, weights
from app.wikidata.pipeline import Paths, verify
from app.wikidata.selection import Selection, why_not
from tests.integration.wikidata.conftest import (
    PORNOGRAPHIC,
    UNDECIDED,
    FakeWikidata,
    claim,
    day,
    entry,
    film,
    item,
    length,
    links,
    rows,
)

YEARS = ((1980, 1989), (1990, 1999), (2000, 2009))
RULE = Eligibility(all_of=("P57",), any_of=(("P136", "P921"),), at_least=3, of=("P57", "P136", "P921", "P161", "P2047"))
GROUPS = (Group((30, None), 40), Group((10, 29), 60), Group((3, 9), 20, RULE))
PLAN = Path(pipeline.__file__).with_name("plans") / "catalog-5000.json"
SENSITIVE, PLAIN = "Q71000", "Q71001"


def selection(groups=GROUPS, **options):
    return Selection(**{"snapshot": "wikidata-2027-01-15", "as_of": date(2027, 1, 15), "years": YEARS, "groups": groups,
                        "count": sum(group.films for group in groups), **options})


def seen_by(number, released, pages, *extra):
    return film(number, released, *extra, sitelinks=links(*(f"x{n}wiki" for n in range(pages))))


def names():
    return [entry(SENSITIVE, {"en": "suicide"}), entry(PLAIN, {"en": "seafaring"})]


def number_of(films, per, start=1000):
    """So many films of each kind, `per` being how many there are by (year, pages)."""
    return [seen_by(start + n, f"{year}-05-05", pages) for n, (year, pages) in enumerate(
        kind for kind, amount in per.items() for _ in range(amount))][:films]


@pytest.fixture(scope="module")
def crowd():
    """What is true of 700 films, by id. Few are well known, and all sorts of things rule some of them out."""
    draw, facts = random.Random(5), {}
    for n in range(700):
        facts[f"Q{2000 + 3 * n}"] = {
            "year": draw.choice((1984, 1984, 1995, 1995, 1995, 2003)), "pages": draw.choice((0, 2, 4, 7, 9, 10, 15, 15, 20, 29, 30, 44)),
            "short": draw.random() < .05, "sensitive": draw.random() < .15, "explicit": draw.random() < .04,
            "undecided": draw.random() < .03, "director": draw.random() < .8, "genre": draw.random() < .8, "cast": draw.random() < .5}
    return facts


@pytest.fixture
def busy(crowd):
    films = [seen_by(int(qid[1:]), f"{one['year']}-05-05", one["pages"], *(
        extra for wanted, extra in (
            (one["short"], claim("P2047", length(12))), (one["sensitive"], claim("P921", item(SENSITIVE))),
            (one["explicit"], claim("P136", item(PORNOGRAPHIC))), (one["undecided"], claim("P136", item(UNDECIDED[1]))),
            (one["director"], claim("P57", item(f"Q{90000 + int(qid[1:]) % 150}"))), (one["genre"], claim("P136", item(PLAIN))),
            (one["cast"], claim("P161", item(f"Q{95000 + int(qid[1:]) % 90}")))) if wanted)) for qid, one in crowd.items()]
    return FakeWikidata(*films, *names(), *(entry(f"Q{90000 + n}", {"mul": f"Director {n}"}) for n in range(150)))


@pytest.fixture
def output(tmp_path):
    return tmp_path / "films.jsonl"


def review_of(output):
    return Paths(output).review.output


def taken(output):
    return [row["item_id"] for row in rows(output)]


# How a group is divided.


@pytest.mark.parametrize("films, sizes, expected", [
    (100, (100, 100, 100, 100), (25, 25, 25, 25)),
    # Half of it in equal parts of 12.5, and half by size: 5, 10, 15 and 20. The first of equal fractions are rounded up.
    (100, (100, 200, 300, 400), (18, 23, 27, 32)),
    # The first one can give 8 of its 10, and what is missing is divided like the rest.
    (100, (10, 500, 500), (8, 46, 46)),
    (100, (10, 0, 500, 1000), (8, 0, 36, 56)),
    (30, (10, 10, 10), (8, 8, 8)), (24, (10, 10, 10), (8, 8, 8)), (23, (10, 10, 10), (8, 8, 7)),
    (5, (0, 0), (0, 0)), (0, (10, 10), (0, 0)), (1, (1, 1), (0, 0)), (1, (2, 2), (1, 0)),
])
def test_half_in_equal_parts_and_half_by_size_and_no_more_than_four_in_five(films, sizes, expected):
    assert tuple(allocate(films, weights(sizes, 50), [size * 80 // 100 for size in sizes])) == expected


@pytest.mark.parametrize("percent, expected", [(100, [30, 30]), (0, [6, 54]), (50, [18, 42])])
def test_how_much_is_divided_equally_can_be_changed(percent, expected):
    assert allocate(60, weights((100, 900), percent), (100, 900)) == expected


def test_the_largest_fractions_are_rounded_up():
    assert allocate(10, (1, 2, 4), (99, 99, 99)) == [1, 3, 6]  # Of 1.43, 2.86 and 5.71.


def test_a_division_is_exact_complete_and_keeps_to_the_limits():
    draw = random.Random(3)
    for _ in range(3000):
        sizes = [draw.choice((0, draw.randrange(6), draw.randrange(90), draw.randrange(4000))) for _ in range(draw.randint(1, 9))]
        films, percent = draw.randrange(3000), draw.choice((0, 25, 50, 100))
        limits, shares = [size * 80 // 100 for size in sizes], weights(sizes, percent)
        found = allocate(films, shares, limits)
        assert sum(found) == min(films, sum(limits)) and all(0 <= a <= b for a, b in zip(found, limits))
        # Whoever is below the limit gets the same multiple of its share, give or take the rounding.
        below = [n for n, limit in enumerate(limits) if found[n] < limit and shares[n]]
        ratios = [(Fraction(found[n] - 1, shares[n]), Fraction(found[n] + 1, shares[n])) for n in below]
        if ratios:
            assert max(low for low, _ in ratios) < min(high for _, high in ratios)
            # And whoever is at the limit would have got at least that much.
            least = min(Fraction(found[n] + 1, shares[n]) for n in below)
            assert all(Fraction(limits[n] - 1, shares[n]) <= least for n in range(len(sizes)) if n not in below and shares[n])


# Which films are taken.


def one_by_one(crowd, groups=GROUPS, seed="1"):
    """The same choice, made in the simplest way: look at one film after the other, and decide before the next."""
    chosen, aside, order = [], [], selection(seed=seed).in_order
    for group in groups:
        low, high = group.pages[0], group.pages[1] or 10**9
        cells = [iter(order(q for q, one in crowd.items() if low <= one["pages"] <= high and first <= one["year"] <= last))
                 for first, last in YEARS]
        sizes = [sum(low <= one["pages"] <= high and a <= one["year"] <= b for one in crowd.values()) for a, b in YEARS]
        limits, got, empty = [size * 80 // 100 for size in sizes], [0, 0, 0], [False] * 3
        while any(more := allocate(group.films - sum(got), weights(sizes, 50),
                                   [0 if e else limit - g for e, limit, g in zip(empty, limits, got)])):
            for n, wanted in enumerate(more):
                goal = got[n] + wanted
                while got[n] < goal and not empty[n]:
                    qid = next(cells[n], None)
                    one = crowd.get(qid)
                    if one is None:
                        empty[n] = True
                    elif one["short"] or one["explicit"] or one["undecided"] or group.eligibility and not (
                            one["director"] and (one["genre"] or one["sensitive"])
                            and one["director"] + one["genre"] + one["sensitive"] + one["cast"] + 1 >= 3):
                        pass
                    elif one["sensitive"]:
                        aside.append(qid)
                    else:
                        chosen.append(qid)
                        got[n] += 1
    return chosen, aside


@pytest.mark.parametrize("groups", [GROUPS, (Group((30, None), 85), Group((3, 9), 75, RULE))], ids=["enough", "scarce"])
def test_the_films_are_those_that_deciding_one_by_one_would_give(busy, crowd, output, groups):
    manifest = busy.run(selection(groups), output)
    chosen, aside = one_by_one(crowd, groups)
    assert (sorted(taken(output)), sorted(taken(review_of(output)))) == (sorted(chosen), sorted(aside))
    assert len(aside) >= 10 and manifest["films"] == len(chosen)
    strata = manifest["report"]["strata"]
    if groups is GROUPS:
        assert manifest["films"] == 120 and manifest["report"]["shortages"] == {}
    else:  # Then some years had to step in for others, which are used up.
        assert any(one["films"] > one["quota"] for one in strata.values()) and any(one["films"] < one["quota"] for one in strata.values())
        assert manifest["report"]["shortages"] == {"30+ pages": 160 - len(chosen)}
    for one in strata.values():
        assert one["looked_at"] == one["films"] + one["set_aside"] + sum(one["rejected"].values())
        assert one["films"] <= one["candidates"] * 80 // 100


def test_the_manifest_has_the_plan_and_the_result_of_every_stratum(busy, crowd, output):
    report = busy.run(selection(), output)["report"]
    names = [f"{pages} pages, {years}" for pages in ("30+", "10-29", "3-9") for years in ("1980-1989", "1990-1999", "2000-2009")]
    assert list(report["strata"]) == names
    for (low, high), wanted, some in (((30, 99), 40, names[:3]), ((10, 29), 60, names[3:6]), ((3, 9), 20, names[6:])):
        sizes = [sum(low <= one["pages"] <= high and one["year"] == year for one in crowd.values()) for year in (1984, 1995, 2003)]
        assert [report["strata"][name]["candidates"] for name in some] == sizes
        assert [report["strata"][name]["quota"] for name in some] == [report["strata"][name]["films"] for name in some] == allocate(
            wanted, weights(sizes, 50), sizes)
    kinds = Counter(kind for one in crowd.values() if one["pages"] >= 3 for kind in ("explicit", "undecided") if one[kind])
    assert 0 < report["rejected"]["pornographic"] <= kinds["explicit"] and 0 < report["rejected"]["pending_classification"]
    assert report["rejected"]["not_eligible"] == sum(report["strata"][name]["rejected"].get("not_eligible", 0) for name in names[6:])


def test_what_a_group_lacks_does_not_come_from_another_group(output):
    """There are plenty of films with 10 to 29 pages. The well known ones are too few in every decade."""
    films = number_of(999, {(1985, 40): 10, (1995, 40): 20, (2005, 40): 5, (1985, 15): 60, (1995, 15): 60, (2005, 15): 60})
    report = FakeWikidata(*films).run(selection((Group((30, None), 40), Group((10, 29), 60))), output)["report"]
    assert {name: (one["quota"], one["films"]) for name, one in report["strata"].items()} == {
        "30+ pages, 1980-1989": (8, 8), "30+ pages, 1990-1999": (16, 16), "30+ pages, 2000-2009": (4, 4),
        "10-29 pages, 1980-1989": (20, 20), "10-29 pages, 1990-1999": (20, 20), "10-29 pages, 2000-2009": (20, 20)}
    assert report["shortages"] == {"30+ pages": 12} and report["films"] == len(rows(output)) == 88


def test_other_years_of_the_group_step_in_but_not_beyond_their_limit(output):
    """Half of the films of the eighties turn out to be too short."""
    short = [seen_by(500 + n, "1985-05-05", 40, claim("P2047", length(5))) for n in range(20)]
    world = FakeWikidata(*short, *number_of(999, {(1985, 40): 20, (1995, 40): 40, (2005, 40): 40}))
    report = world.run(selection((Group((30, None), 75),)), output)["report"]
    assert {name: (one["quota"], one["films"]) for name, one in report["strata"].items()} == {
        "30+ pages, 1980-1989": (25, 20), "30+ pages, 1990-1999": (25, 28), "30+ pages, 2000-2009": (25, 27)}
    assert report["shortages"] == {}
    report = world.run(selection((Group((30, None), 96),)), output.with_name("more.jsonl"))["report"]
    assert [(one["quota"], one["films"]) for one in report["strata"].values()] == [(32, 20), (32, 32), (32, 32)]
    assert report["shortages"] == {"30+ pages": 12}


def test_without_any_film_there_is_no_file(output):
    with pytest.raises(Stopped, match="no film qualifies"):
        FakeWikidata(seen_by(5, "1995-05-05", 2)).run(selection((Group((30, None), 5),)), output)
    assert not output.exists() and not review_of(output).exists()


@pytest.mark.parametrize("extra, expected", [
    ((claim("P57", item("Q90001")), claim("P136", item(PLAIN)), claim("P2047", length(90))), True),
    ((claim("P57", item("Q90001")), claim("P921", item(PLAIN)), claim("P161", item("Q3"))), True),
    ((claim("P136", item(PLAIN)), claim("P921", item(PLAIN)), claim("P161", item("Q3"))), False),  # Nobody directed it.
    ((claim("P57", item("Q90001")), claim("P161", item("Q3"))), False),  # Neither a genre nor a subject.
    ((claim("P57", item("Q90001")), claim("P136", item(PLAIN)), claim("P2047", None)), False),  # Two are not three.
    ((claim("P57", item("Q90001")), claim("P136", item(PLAIN)), claim("P2047", None), claim("P161", item("Q3"), rank="deprecated")), False),
    ((claim("P57", item("Q90001")), claim("P136", None), claim("P161", item("Q3"))), False),
])
def test_what_a_little_known_film_needs(output, extra, expected):
    """Only in the group that asks for it. Without a length in `extra`, a film here has one."""
    films = [seen_by(5, "1995-05-05", 4, *extra), *(seen_by(6 + n, "1995-05-05", 40) for n in range(5)),
             *(seen_by(20 + n, "1995-05-05", 5, claim("P57", item("Q90001")), claim("P136", item(PLAIN))) for n in range(4))]
    report = FakeWikidata(*films, *names()).run(selection((Group((30, None), 4), Group((3, 9), 4, RULE)), cap_percent=100,
                                                          seed=next(s for s in map(str, range(999)) if first_is_5(s))), output)["report"]
    assert ("Q5" in taken(output)) is expected and report["films"] == 8
    assert report["rejected"] == ({} if expected else {"not_eligible": 1})


def first_is_5(seed):
    return selection(seed=seed).in_order(["Q5", *(f"Q{20 + n}" for n in range(4))])[0] == "Q5"


def test_a_film_that_a_person_has_to_look_at_takes_nobodys_place(output):
    films = [seen_by(100 + n, "1995-05-05", 40, claim("P921", item(SENSITIVE if n % 2 else PLAIN))) for n in range(60)]
    manifest = FakeWikidata(*films, *names()).run(selection((Group((30, None), 20),)), output)
    main, aside = rows(output), rows(review_of(output))
    assert len(main) == manifest["films"] == 20 and len(aside) >= 10
    assert all(int(row["item_id"][1:]) % 2 == 0 and "review" not in row["provenance"] for row in main)
    assert all(row["provenance"]["review"] == [f"P921 {SENSITIVE} suicide"] for row in aside)
    # Nothing in the first file is waiting for anybody, so the report about it is about these films only.
    assert manifest["report"]["review"] == {} and manifest["report"]["titles"]["english"] == 20
    other = verify(review_of(output))
    assert other["report"] == {"review": {row["item_id"]: row["provenance"]["review"] for row in aside}}
    assert manifest["review_file"] == {name: other[name] for name in ("file", "films", "bytes", "sha256")}
    assert (other["review_of"], other["films"], other["file"]) == ("films.jsonl", len(aside), "films.review.jsonl")
    assert all(other[name] == manifest[name] for name in ("snapshot", "started_at", "finished_at", "selection"))
    [tally] = [one for one in manifest["report"]["strata"].values() if one["films"]]
    assert (tally["films"], tally["set_aside"], tally["looked_at"]) == (20, len(aside), 20 + len(aside))


def test_the_second_file_is_there_even_if_nobody_has_to_look_at_anything(output):
    manifest = FakeWikidata(*number_of(9, {(1995, 40): 9})).run(selection((Group((30, None), 5),)), output)
    assert review_of(output).read_bytes() == b"" and manifest["review_file"]["films"] == 0 == verify(review_of(output))["films"]


def test_the_names_of_the_cast_are_not_asked_for(busy, output):
    busy.run(selection(), output)
    cast = {claim["mainsnak"]["datavalue"]["value"]["id"] for row in rows(output) for claim in row["entity"]["claims"].get("P161", ())}
    asked = "|".join(busy.asked)
    assert len(cast) > 20 and not any(qid in asked for qid in cast)
    ids = [qid for url in busy.asked if url.startswith(pipeline.API) for qid in parse_qs(urlsplit(url).query)["ids"][0].split("|")]
    assert len(ids) == len(set(ids))  # Nothing is asked for twice, not even the genres that were needed early.
    directors = {claim["mainsnak"]["datavalue"]["value"]["id"] for row in rows(output) for claim in row["entity"]["claims"].get("P57", ())}
    assert directors and all(qid in asked for qid in directors)


@pytest.mark.parametrize("options", [{"page_size": 150}, {"years_per_query": 4}])
def test_how_it_is_asked_makes_no_difference(busy, output, options):
    busy.run(selection(), output)
    other = output.with_name("other.jsonl")
    busy.run(selection(**options), other)
    assert [path.read_bytes() for path in (output, review_of(output))] == [path.read_bytes() for path in (other, review_of(other))]
    busy.run(selection(seed="2"), output.with_name("seed.jsonl"))
    assert output.with_name("seed.jsonl").read_bytes() != output.read_bytes()


# Two files, and never one that only looks finished.


@pytest.fixture
def whole(busy, tmp_path):
    path = tmp_path / "whole.jsonl"
    busy.run(selection(), path)
    asked, busy.asked = busy.asked, []
    return [path.read_bytes(), review_of(path).read_bytes()], len(asked)


def test_a_run_can_be_interrupted_at_every_single_request(busy, output, whole):
    content, requests = whole
    for left in range(requests, 0, -1):
        busy.asked, busy.faults = [], {2: KeyboardInterrupt} if left > 1 else {}
        if left > 1:
            with pytest.raises(KeyboardInterrupt):
                busy.run(selection(), output)
            assert not output.exists() and not review_of(output).exists()
    busy.run(selection(), output)
    assert [output.read_bytes(), review_of(output).read_bytes()] == content


@pytest.mark.parametrize("names", [1, 2])
def test_a_process_that_is_killed_between_the_two_files_can_be_repeated(busy, output, whole, names):
    """The second file gets its name first. Without the first one, nothing is finished."""
    process = multiprocessing.get_context("spawn").Process(target=_die, args=(output, names, busy.entries))
    process.start()
    process.join(60)
    assert process.exitcode == 9 and not output.exists() and review_of(output).exists() == (names == 2)
    busy.asked = []
    busy.run(selection(), output)
    assert busy.asked == [] and [output.read_bytes(), review_of(output).read_bytes()] == whole[0]
    assert verify(output)["review_file"]["sha256"] == verify(review_of(output))["sha256"]
    assert sorted(path.name for path in output.parent.glob("films*")) == [
        "films.jsonl", "films.jsonl.manifest.json", "films.review.jsonl", "films.review.jsonl.manifest.json"]


def _die(output, names, entries):
    """In a process of its own, just before the file with this number gets its name."""
    real, given = pipeline.publish, []

    def publish(*paths):
        given.append(paths)
        if len(given) == names:
            os._exit(9)
        real(*paths)
    pipeline.publish = publish
    world = FakeWikidata()
    world.entries = entries
    world.run(selection(), output)


@pytest.mark.parametrize("name", ["films.review.jsonl", "films.review.jsonl.manifest.json", "films.review.jsonl.partial"])
def test_nothing_that_exists_is_replaced(busy, output, name):
    output.with_name(name).write_bytes(b"somebody's")
    with pytest.raises(FileExistsError, match="exists already"):
        busy.run(selection(), output)
    assert (busy.asked, output.with_name(name).read_bytes()) == ([], b"somebody's")


def test_somebody_elses_file_that_appears_in_the_meantime_is_not_replaced(busy, output):
    busy.faults = {6: KeyboardInterrupt}
    with pytest.raises(KeyboardInterrupt):
        busy.run(selection(), output)
    theirs = [review_of(output), Paths(output).review.manifest]
    for path in theirs:
        path.write_bytes(b"somebody's")
    with pytest.raises(FileExistsError, match="not from this run"):
        busy.run(selection(), output)
    assert [path.read_bytes() for path in theirs] == [b"somebody's"] * 2 and not output.exists()


def test_not_even_one_that_appears_in_the_very_last_moment(busy, output, monkeypatch):
    monkeypatch.setattr(pipeline._Output, "check", lambda self: review_of(output).write_bytes(b"somebody's"))
    with pytest.raises(FileExistsError):
        busy.run(selection(), output)
    assert review_of(output).read_bytes() == b"somebody's" and not output.exists()


@pytest.mark.parametrize("change", [
    {"groups": (*GROUPS[:2], Group((3, 9), 20))}, {"groups": (*GROUPS[:2], Group((3, 8), 20, RULE))}, {"cap_percent": 70}, {"uniform_percent": 40}])
def test_a_run_cannot_be_resumed_with_another_plan(busy, output, change):
    busy.faults = {6: KeyboardInterrupt}
    with pytest.raises(KeyboardInterrupt):
        busy.run(selection(), output)
    with pytest.raises(Stopped, match=f"different settings .{next(iter(change))}."):
        busy.run(selection(**change), output)
    assert busy.run(selection(), output)["films"] == 120


# The plan.


def test_the_plan_for_the_first_catalogue():
    plan = read_plan(PLAN)
    rule = Eligibility(all_of=("P577",), any_of=(("P136", "P921"),), at_least=5,
                       of=("P136", "P921", "P57", "P272", "P161", "P179", "P577", "P2047", "P364"))
    assert plan == Plan((Group((30, None), 2000), Group((10, 29), 2500), Group((3, 9), 500, rule)), 50, 80, undecided=())


NINE = {"P136": item("Q71001"), "P921": item("Q71001"), "P57": item("Q3"), "P272": item("Q3"), "P161": item("Q3"),
        "P179": item("Q3"), "P577": day("1995-05-05"), "P2047": length(90), "P364": item("Q3")}


def is_eligible(claims, rule=read_plan(PLAN).groups[2].eligibility):
    """In the group of 3 to 9 pages, as decided."""
    chosen = selection((Group((3, 9), 1, rule),))
    one = entry("Q5", {"en": "x"}, [claim("P31", item("Q11424")), *claims], sitelinks=links("awiki", "bwiki", "cwiki"))
    problem = why_not(one, chosen, chosen.strata()[1], (), (), ())
    assert problem in (None, "not_eligible", "not_known_to_be_released")
    return problem is None


def test_what_was_decided_about_every_combination_of_the_nine_statements():
    for number in range(1 << len(NINE)):
        has = {name for n, name in enumerate(NINE) if number >> n & 1}
        assert is_eligible([claim(name, NINE[name]) for name in has]) == ("P577" in has and bool(has & {"P136", "P921"}) and len(has) >= 5)


@pytest.mark.parametrize("name", list(NINE))
@pytest.mark.parametrize("useless", [
    lambda name: [], lambda name: [claim(name, None)], lambda name: [claim(name, NINE[name], rank="deprecated")],
    lambda name: [claim(name, NINE[name]), claim(name, None, rank="preferred")]], ids=["none", "unknown", "wrong", "unknown is preferred"])
def test_only_a_known_value_counts(name, useless):
    """With a genre and four others, each of the five is needed."""
    five = list(dict.fromkeys(["P577", "P136", name, "P57", "P272", "P2047"]))[:5]
    assert is_eligible([claim(other, NINE[other]) for other in five])
    assert not is_eligible([one for other in five for one in (useless(name) if other == name else [claim(other, NINE[other])])])


@pytest.mark.parametrize("value", [{"entity-type": "item", "id": "71001"}, {"entity-type": "item", "id": "Q0"}, {"entity-type": "item"},
                                   {"entity-type": "item", "id": None}, {"entity-type": "property", "id": "P31"}, {"id": "Q71001\n"}])
def test_an_id_that_is_none_does_not_count(value):
    others = [claim(name, NINE[name]) for name in ("P577", "P57", "P272", "P161", "P2047")]
    assert is_eligible([*others, claim("P136", NINE["P136"])])
    assert not is_eligible([*others, claim("P136", ("wikibase-item", {"type": "wikibase-entityid", "value": value}))])


@pytest.mark.parametrize("released, precision, expected", [
    ("2027-01-15", 11, True), ("2027-01-16", 11, False), ("2026-12-00", 10, True), ("2027-01-00", 10, False), ("2026-00-00", 9, True),
    ("2027-00-00", 9, False), ("1990-00-00", 8, False)])
def test_a_date_counts_only_if_the_film_is_certainly_released(released, precision, expected):
    """The run is of 2027-01-15."""
    chosen = selection((Group((3, 9), 1, read_plan(PLAN).groups[2].eligibility),), years=((1980, 2027),))
    one = entry("Q5", {"en": "x"}, [claim("P31", item("Q11424")), *(claim(name, day(released, precision) if name == "P577" else NINE[name])
                                                                  for name in NINE)], sitelinks=links("awiki", "bwiki", "cwiki"))
    assert (why_not(one, chosen, chosen.strata()[0], (), (), ()) is None) is expected


@pytest.mark.parametrize("decided, undecided", [(True, ()), (False, ((3, 9),)), (None, ((3, 9),)), ("true", ((3, 9),)), (1, ((3, 9),))])
def test_only_a_plain_yes_makes_a_rule_a_decision(tmp_path, decided, undecided):
    path = written(tmp_path, lambda plan: plan["groups"][2].update(eligibility={"decided": decided, "all_of": ["P57"]}))
    assert read_plan(path).undecided == undecided and read_plan(path).groups[2].eligibility == Eligibility(all_of=("P57",))


def written(tmp_path, change):
    plan = json.loads(PLAN.read_bytes())
    change(plan)
    path = tmp_path / "plan.json"
    path.write_text(json.dumps(plan), "utf-8")
    return path


@pytest.mark.parametrize("change, problem", [
    (lambda plan: plan.pop("cap_percent"), "expected an object with groups, uniform_percent, cap_percent"),
    (lambda plan: plan.update(cap=80), "expected an object with groups"),
    (lambda plan: plan["groups"][0].update(eligible={}), "expected an object with pages, films"),
    (lambda plan: plan["groups"][0].pop("films"), "expected an object with pages, films"),
    (lambda plan: plan["groups"].append("30-"), "expected an object with pages, films"),
    (lambda plan: plan["groups"][0].update(films="2000"), "at least 1 film"), (lambda plan: plan["groups"][0].update(films=0), "at least 1 film"),
    (lambda plan: plan["groups"][0].update(films=True), "at least 1 film"),
    (lambda plan: plan["groups"][0].update(pages="many"), "a range like"), (lambda plan: plan["groups"][0].update(pages=30), "not a usable plan"),
    (lambda plan: plan["groups"][0].update(pages="9-3"), "ranges like"),
    (lambda plan: plan["groups"][2]["eligibility"].pop("decided"), "expected an object with decided"),
    (lambda plan: plan["groups"][2]["eligibility"].update(al_of=["P57"]), "expected an object with decided"),
    (lambda plan: plan["groups"][2]["eligibility"].update(all_of="P57"), "lists of properties"),
    (lambda plan: plan["groups"][2]["eligibility"].update(all_of=["Q57"]), "ids like P136"), (lambda plan: plan["groups"][2]["eligibility"].update(all_of=[57]), "ids like P136"),
    (lambda plan: plan["groups"][2]["eligibility"].update(any_of=["P57"]), "lists of properties"), (lambda plan: plan["groups"][2]["eligibility"].update(any_of=[[]]), "no empty list"),
    (lambda plan: plan["groups"][2]["eligibility"].update(at_least=10), "no more than there are"), (lambda plan: plan["groups"][2]["eligibility"].update(at_least=0), "no more than there are"),
    (lambda plan: plan["groups"][2]["eligibility"].update(at_least="5"), "no more than there are"), (lambda plan: plan["groups"][2]["eligibility"].update(of=["P57", "P57"], at_least=1), "no property twice"),
    (lambda plan: plan["groups"][2].update(eligibility={"decided": True}), "at least one property"),
])
def test_a_plan_with_a_mistake_is_refused(tmp_path, change, problem):
    path = written(tmp_path, change)
    with pytest.raises(ValueError, match=problem) as refused:
        read_plan(path)
    assert str(refused.value).startswith(f"{path} is not a usable plan")


@pytest.mark.parametrize("options, rule", [
    ({"groups": (Group((3, 9), 5), Group((9, 20), 5))}, "groups"), ({"groups": (Group((3, None), 5), Group((9, 20), 5))}, "groups"),
    ({"visibility": ((0, 5),)}, "groups"), ({"previous": ("Q1",)}, "groups"), ({"count": 119}, "count")])
def test_groups_that_make_no_sense_are_refused(options, rule):
    with pytest.raises(ValueError, match=f"^{rule}: expected "):
        selection(**options)


def test_a_failure_does_not_lose_what_was_answered(busy, output, whole):
    content, requests = whole
    for number in range(1, requests + 1, 3):
        path = output.with_name(f"{number}.jsonl")
        busy.asked, busy.faults = [], {number: Answer(403, {}, b"")}
        with pytest.raises(Stopped, match="HTTP 403"):
            busy.run(selection(), path)
        busy.run(selection(), path)
        assert [path.read_bytes(), review_of(path).read_bytes()] == content and len(busy.asked) == requests + 1


def test_everything_is_on_the_disk_before_the_first_file_gets_its_name(busy, output, monkeypatch):
    done, to_disk, publish = [], pipeline._to_disk, pipeline.publish
    monkeypatch.setattr(pipeline, "_to_disk", lambda file: (done.append(Path(file.name).name), to_disk(file)))
    monkeypatch.setattr(pipeline, "publish", lambda *paths: (done.append(f"= {paths[1].name}"), publish(*paths)))
    busy.run(selection(), output)
    assert sorted(done[:2]) == ["films.jsonl.partial", "films.review.jsonl.partial"]
    assert done[2:] == ["films.review.jsonl.manifest.json", "films.jsonl.manifest.json", "= films.review.jsonl", "= films.jsonl"]
