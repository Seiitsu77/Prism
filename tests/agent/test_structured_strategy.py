"""The structured ranking of the recommendation module, plugged in as `structured` and `structured_mmr`."""
import json
import random
from types import SimpleNamespace

import pytest

from app import telemetry
from app.catalog.serving import Candidates
from app.engine.adapter import EngineAdapter, ServingIdentity
from app.personalization.engine import PersonalizedEngine
from app.personalization.profile import VERSION as TASTE
from app.personalization.strategies import STRATEGIES, Labels, _closest, names_its_reference
from app.schemas import parse_filters
from app.session import Signals
from backend.domains.media import Media, Provenance
from backend.domains import structured
from backend.domains.structured import MMR_VERSION, VERSION, StructuredTaste, recommend_movies
from tests.agent.test_strategies import MOVIES, UNRATED, lines, numbers  # noqa: F401
from tests.integration.evidence import ANSWERS, winner

BOTH = pytest.mark.parametrize("name", ["structured", "structured_mmr"])
RECORDED = {"structured": "prior-1+structured-movie-2", "structured_mmr": "prior-1+structured-movie-2+mmr-1"}


def series(number, *, genres=(), themes=(), **details):
    return Media(item_key=f"anime:synthetic:{number}", title=f"合成动漫 {number}", genres=genres, themes=themes,
                 provenance=Provenance("series"), **details)


ANIME = [series(1, genres=("科幻",), quality_prior=0.2), series(2, genres=("喜剧",), quality_prior=0.9),
         series(3, themes=("时间旅行",), quality_prior=0.3), series(4, quality_prior=0.5)]


def ask(name, *liked, works=(*UNRATED, *ANIME), limit=10, excluded=(), **filters):
    """`liked` are the numbers of films, or the keys of anything else."""
    def candidates(domain, *, themes, maximum, excluded=(), named=(), **_):
        return Candidates(3, [m for m in works if m.domain == domain and m.item_key not in excluded
                              and (not themes or {*themes} & {*m.genres, *m.themes})
                              and (maximum is None or m.minutes and m.minutes <= maximum)],
                          [m for m in works if m.item_key in named])
    adapter = EngineAdapter(PersonalizedEngine(SimpleNamespace(candidates=candidates), strategy=STRATEGIES[name]()),
                            ServingIdentity("domains", "prior-1"), personal=True, over_catalog=True)
    keys = tuple(key if isinstance(key, str) else f"movie:synthetic:{key}" for key in liked)
    return adapter.recommend(parse_filters({**MOVIES, **filters}), limit, [*keys, *excluded], Signals(keys))


def film(number):
    return UNRATED[number - 1]


@BOTH
def test_it_is_the_ranking_of_the_recommendation_module_and_nothing_else(name):
    """recommend_movies() is what that module offers and tests. Its formulas are nowhere in app/."""
    rng, seen = random.Random(25), set()
    for _ in range(60):
        liked = rng.sample(range(1, 301), rng.choice([0, 1, 2, 3, 5]))
        filters = {**MOVIES, "themes": rng.sample(["剧情", "喜剧", "科幻", "战争"], rng.choice([0, 0, 1, 2]))}
        if rng.random() < 0.4:
            filters["max_minutes"] = rng.randint(80, 150)
        limit = rng.choice([1, 10, 50])
        hidden = [m.item_key for m in rng.sample(UNRATED, 5)]
        expected = recommend_movies(
            catalog=lambda: UNRATED, liked=[film(n) for n in liked], filters=filters, limit=limit, excluded=hidden,
            seed=json.dumps(filters, sort_keys=True), diversify=name == "structured_mmr")
        found = ask(name, *liked, limit=limit, excluded=hidden, **filters)
        assert [(i.item_key, i.score, list(i.evidence)) for i in found.items] == [
            (i["item_key"], i["score"], list(i["evidence"])) for i in expected]
        seen.add(found.identity.model_version)
    assert seen == {RECORDED[name], "prior-1+cold-start-1"}


def test_the_lists_stay_the_same_until_they_get_a_new_version():
    """If this fails, the recommendation module changed its ranking. Then its version has to change as well, or
    past lists would seem to be computed again although they are not."""
    assert (VERSION, MMR_VERSION, TASTE) == ("structured-movie-2", "mmr-1", "taste-2")
    assert {name: numbers(ask(name, 3, 40, 111)) for name in RECORDED} == {
        "structured": [167, 236, 228, 54, 78, 139, 257, 80, 289, 13],
        "structured_mmr": [167, 228, 78, 80, 236, 28, 120, 289, 13, 251]}


@BOTH
def test_the_version_says_what_made_the_list(name, lines):  # noqa: F811
    with telemetry.request("test"):
        found = ask(name, 3, 40, 111)
    [line] = lines()
    assert found.identity.model_version == RECORDED[name]
    assert (line["strategy"], line["fallback"]) == (name, None) and "rerank_ms" in line
    genres = {genre for number in (3, 40, 111) for genre in film(number).genres}
    assert any(item.evidence for item in found.items) and all({*item.evidence} <= genres for item in found.items)


@BOTH
@pytest.mark.parametrize("liked, why", [
    ((), "no_likes"), ((99999,), "likes_unavailable"), (("anime:synthetic:4",), "no_shared_themes"),
    (("anime:synthetic:1",), "no_shared_themes"), (("anime:synthetic:3",), "no_match")])
def test_without_a_film_to_go_by_it_is_the_cold_start(name, liked, why, lines):  # noqa: F811
    with telemetry.request("test"):
        found = ask(name, *liked)
    [line] = lines()
    assert (line["strategy"], line["fallback"]) == ("cold_start", why)
    assert found == ask("labels_cold_start") and found.identity.model_version == "prior-1+cold-start-1"


@BOTH
def test_a_film_that_says_nothing_about_itself_is_no_film_to_go_by(name):
    blank = Media(item_key="movie:synthetic:900", title="空白", provenance=Provenance("films"))
    assert ask(name, 900, works=[*UNRATED, blank]) == ask("labels_cold_start")
    # Nor is one that has nothing in common with any other, although something is known about it.
    loner = Media(item_key="movie:synthetic:902", title="独行", creators=("别处没有的导演",), provenance=Provenance("films"))
    assert ask(name, 902, works=[*UNRATED, loner]) == ask("labels_cold_start")
    # Here is what differs from `labels`: the year, the length and the director count as well.
    other = next(n for n, item in enumerate(UNRATED, 1) if not item.genres)
    assert ask("labels", other).identity.model_version == "prior-1"
    assert ask(name, other).identity.model_version == RECORDED[name]


@BOTH
def test_quality_values_do_not_end_the_cold_start(name):
    """Unlike `labels_cold_start`, which leaves a rated catalogue alone. One example left over is enough for that."""
    rated = Media(item_key="movie:synthetic:901", title="有评分", genres=("科幻",), quality_prior=1.0,
                  provenance=Provenance("films"))
    works = [*UNRATED, rated]
    assert ask("labels_cold_start", works=works).identity.model_version == "prior-1"
    assert ask(name, works=works).identity.model_version == "prior-1+cold-start-1"


@BOTH
def test_anime_stays_with_labels(name, lines):  # noqa: F811
    for liked in ((), ("anime:synthetic:1",), ("anime:synthetic:3",), (3, 40), (3, "anime:synthetic:1")):
        with telemetry.request("test"):
            found = ask(name, *liked, domain="anime")
        with telemetry.request("test"):
            assert found == ask("labels", *liked, domain="anime")
        mine, labels = lines()
        assert (mine["strategy"], mine["fallback"]) == (labels["strategy"], labels["fallback"])
    # Not a fallback, although it is not what the strategy is named after.
    more = [*UNRATED, *ANIME, series(5, genres=("科幻",), quality_prior=0.1)]
    with telemetry.request("test"):
        assert ask(name, "anime:synthetic:1", works=more, domain="anime").identity.model_version == "prior-1+taste-2"
    [line] = lines()
    assert (line["strategy"], line["fallback"]) == ("labels", None)


def test_one_film_of_each_series():
    liked = next(item for item in UNRATED if item.family_id and item.genres)
    family = [Media(item_key=f"movie:synthetic:{n}", title=f"续集 {n}", genres=liked.genres, creators=liked.creators,
                    release_year=liked.release_year, minutes=liked.minutes, family_id=liked.family_id,
                    provenance=Provenance("films")) for n in range(950, 955)]
    works, key = [*UNRATED, *family], liked.item_key
    assert {*numbers(ask("labels", key, works=works, limit=50))} >= {950, 951, 952, 953, 954}
    for name in RECORDED:
        assert numbers(ask(name, key, works=works))[0] == 950
        for answer in (ask(name, key, works=works, limit=50), ask(name, works=works, limit=50)):
            of = {item.item_key: item.family_id for item in works}
            shown = [of[item.item_key] for item in answer.items if of[item.item_key]]
            assert len(answer.items) == 50 and len({*shown}) == len(shown)


def test_the_variant_with_mmr_mixes_the_same_people_differently():
    one, mixed = ask("structured", 3, 40, 111), ask("structured_mmr", 3, 40, 111)
    assert one.items[0].item_key == mixed.items[0].item_key and numbers(one) != numbers(mixed)
    taste = StructuredTaste([film(n) for n in (3, 40, 111)])
    assert [item.score for item in one.items] == [taste.score(film(n)).value for n in numbers(one)]
    assert [item.score for item in mixed.items] == [1 / place for place in range(1, 11)]


def test_neither_is_what_somebody_gets_without_asking_for_it():
    from app.config import Settings
    assert Settings().personalization == "off" and Settings.from_env({}).personalization == "off"
    assert isinstance(STRATEGIES["labels"](), Labels)


def test_the_installed_module_is_not_too_new_to_be_understood():
    """If this fails, compare what explain() says now with what _closest makes of it. Then add it to KNOWN_EVIDENCE."""
    assert ANSWERS == hasattr(structured, "EVIDENCE_VERSION") == names_its_reference()


answers = pytest.mark.skipif(not ANSWERS, reason="this recommendation module is so old that it names no reference")


def some_films(rng):
    """With ties, series, repeated genres and films about which hardly anything is known."""
    def some(values, most):
        return tuple(rng.sample(values, rng.randint(0, most)))

    return [Media(item_key=f"movie:synthetic:{n}", title=f"合成电影 {n}", genres=some(["科幻", "悬疑", "喜剧", "爱情"], 3),
                  creators=some(["甲", "乙", "丙"], 2), studios=some(["子", "丑"], 1), provenance=Provenance("some"),
                  release_year=rng.choice([None, 1990, 1993, 1994, 2000]), minutes=rng.choice([None, 90, 100, 101]),
                  family_id=rng.choice([None, None, "s1", "s2"])) for n in range(120)]


@answers
def test_the_module_names_the_film_that_another_way_finds_too():
    rng, checked = random.Random(4), 0
    films = some_films(rng)
    for _ in range(60):
        liked = rng.sample(films, rng.randint(1, 6))
        taste = StructuredTaste(liked)
        for item in rng.sample(films, 20):
            found = taste.explain(item).reference_key
            assert found == winner(taste, liked, item)
            checked += found is not None
    assert checked > 500


@answers
def test_what_is_told_is_what_the_module_would_tell():
    """It has rules of its own for what to show, for others that use it. They must not come to another result."""
    rng, told, kept_back = random.Random(5), 0, 0
    films = some_films(rng)
    for _ in range(60):
        liked = rng.sample(films, rng.randint(1, 6))
        taste, shown = StructuredTaste(liked), rng.sample([media for media in films if media not in liked], 20)
        theirs = taste.explain_shown(shown, filters={"domain": "movie", "themes": []}, version=VERSION)
        for item in shown:
            ours, other = _closest(taste, liked, item), theirs[item.item_key].preference
            assert (ours and ours.liked.item_key) == (other and other.reference_key)
            if not ours:
                kept_back += 1
                continue
            told += 1
            fields = dict(ours.evidence)
            assert fields.get("genres", ()) == other.genres
            assert [name in fields for name in ("creators", "studios", "series")] == [
                bool(other.creators), bool(other.studios), other.same_family]
            for name, gap in (("release_year", other.year_gap), ("minutes", other.minute_gap)):
                assert (abs(fields[name][0] - fields[name][1]) if name in fields else None) == gap
    assert told > 500 and kept_back > 20
