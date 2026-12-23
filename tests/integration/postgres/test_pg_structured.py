"""The structured ranking in the running application: conditions, hidden films, series, undo and restarts."""
import json
import random
from collections import Counter
from datetime import timedelta

import pytest

from app.catalog.approval import withdraw
from app.personalization.replay import replay, summary
from app.synthetic import films
from backend.domains import MODEL_VERSION
from backend.domains.structured import recommend_movies
from tests.integration.postgres.test_pg_personalization import ANIME, MOVIES, RULES, Clock, film, identity

FILMS = {record["item_key"]: record for record in map(json.loads, films(300))}
SERIES = [film("a1", genres=["科幻"], quality_prior=0.1), film("a2", genres=["喜剧"], quality_prior=0.5),
          film("a3", genres=["科幻"], quality_prior=0.4), film("a4", quality_prior=0.3)]
NAMES = ("structured", "structured_mmr")
VERSIONS = {"structured": f"{MODEL_VERSION}+structured-movie-2", "structured_mmr": f"{MODEL_VERSION}+structured-movie-2+mmr-1"}
COLD = f"{MODEL_VERSION}+cold-start-1"
both = pytest.mark.parametrize("name", NAMES)


def shown(response):
    assert response.status_code == 200, response.text
    return [item["item_key"] for item in response.json()["items"]]


@pytest.fixture
def cinema(shop):
    shop.publish(*FILMS.values(), *SERIES)
    return shop


@pytest.fixture
def visit(cinema, browser):
    """Continues with an earlier session if there is one, in an application that knows nothing but the database."""
    clock = Clock()

    def start(name, earlier=None, later=timedelta(hours=1)):
        clock.now += later
        settings = {} if name == "off" else {"personalization": name}
        return browser(cinema.boot(settings=settings, clock=clock), earlier)
    return start


def like(api, genre, place=0, **options):
    """Looks for a genre, and likes what is in this place."""
    key = shown(api.recommend({"domain": "movie", "themes": [genre]}))[place]
    assert api.feedback("like", key, **options).status_code == 200
    return key


@both
def test_films_are_ranked_by_what_somebody_likes(cinema, visit, name):
    api = visit(name)
    new = shown(api.recommend(MOVIES))
    assert identity(cinema, api) == (COLD, RULES + f"personalization={name}")
    liked = [like(api, "喜剧", place) for place in range(3)]
    personal = shown(api.recommend(MOVIES))
    assert identity(cinema, api) == (VERSIONS[name], RULES + f"personalization={name}")
    fits = [sum("喜剧" in FILMS[key]["genres"] for key in keys) for keys in (new, personal)]
    assert fits[1] >= 7 > 3 > fits[0] and not {*liked} & {*personal}
    assert {frozenset(item) for item in api.state["items"]} <= {
        frozenset({"item_key", "title", "score", "evidence", "minutes"}), frozenset({"item_key", "title", "score", "evidence"})}


@both
def test_the_answer_is_that_of_the_recommendation_module(cinema, visit, name):
    """With all that can come together: likes, hidden films, genres to avoid, a length and a genre to look for."""
    rng, api = random.Random(5), visit(name)
    catalogue = cinema.catalog().candidates("movie").items
    liked, hidden = [like(api, genre) for genre in ("喜剧", "战争", "剧情")], []
    for action in ("skip", "watched"):
        hidden.append(shown(api.recommend(MOVIES))[2])
        api.feedback(action, hidden[-1])
    assert shown(api.chat("不要恐怖片", domain="movie"))
    for _ in range(12):
        filters = {"domain": "movie", "themes": rng.sample(["剧情", "喜剧", "动作"], rng.choice([0, 1, 2]))}
        if rng.random() < 0.5:
            filters["max_minutes"] = rng.randint(90, 160)
        limit = rng.choice([5, 10, 50])
        api.recommend(filters, limit=limit)
        expected = recommend_movies(
            catalog=lambda: catalogue, liked=[media for media in catalogue if media.item_key in liked], filters=filters,
            limit=limit, excluded=[*liked, *hidden], avoided=["恐怖"], seed=json.dumps(filters, sort_keys=True),
            diversify=name == "structured_mmr")
        assert [(i["item_key"], i["score"], i["evidence"]) for i in api.state["items"]] == [
            (i["item_key"], i["score"], list(i["evidence"])) for i in expected]


@both
@pytest.mark.parametrize("likes", [0, 3])
def test_conditions_and_series_hold_with_and_without_likes(cinema, visit, name, likes):
    api = visit(name)
    for place in range(likes):
        like(api, "剧情", place)
    for filters in (MOVIES, {**MOVIES, "themes": ["剧情"]}, {**MOVIES, "max_minutes": 110},
                    {**MOVIES, "themes": ["喜剧", "动作"], "max_minutes": 130}):
        found = [FILMS[key] for key in shown(api.recommend(filters, limit=50))]
        assert found and len({film["item_key"] for film in found}) == len(found)
        assert max(Counter(film["family_id"] for film in found if film["family_id"]).values(), default=1) == 1
        for film in found:
            assert not filters["themes"] or {*film["genres"]} & {*filters["themes"]}
            assert "max_minutes" not in filters or film["minutes"] and film["minutes"] <= filters["max_minutes"]
    api.recommend(MOVIES)
    for key in shown(api.chat("不要剧情片", domain="movie")):
        assert FILMS[key]["genres"] and "剧情" not in FILMS[key]["genres"]
    assert sum(1 for _, count in Counter(film["family_id"] for film in FILMS.values() if film["family_id"]).items()
               if count > 1) >= 3  # So there are series that could have come up twice.


@both
def test_hidden_films_stay_hidden_and_come_back_as_before(cinema, visit, name):
    """A like, a film that was watched, and a skip, which ends after a day. Saving hides nothing."""
    api = visit(name)
    like(api, "科幻", event_id="first")
    before = api.recommend(MOVIES).json()["items"]
    liked, watched, skipped, saved = (before[place]["item_key"] for place in range(4))
    api.feedback("save", saved)
    assert api.state["items"] == before
    for action, key in (("skip", skipped), ("watched", watched), ("like", liked)):
        # Each of them is looked for, as the list changes in between.
        while key not in [item["item_key"] for item in api.state["items"]]:
            api.recommend(MOVIES, limit=50)
        assert api.feedback(action, key, event_id=action).status_code == 200
        assert key not in shown(api.recommend(MOVIES, limit=50))
    api = visit(name, api, later=timedelta(hours=22))
    assert not {liked, watched, skipped} & {*shown(api.recommend(MOVIES, limit=50))}
    api = visit(name, api, later=timedelta(hours=3))
    assert skipped in shown(api.recommend(MOVIES, limit=50)) and not {liked, watched} & {*shown(api.recommend(MOVIES, limit=50))}
    api.undo("watched")
    api.undo("like")
    assert api.recommend(MOVIES).json()["items"] == before


@both
def test_undo_and_restarts_lead_back_to_the_same_lists(cinema, visit, name):
    api, lists = visit(name), []
    lists.append(api.recommend(MOVIES).json()["items"])
    for number, genre in enumerate(("科幻", "喜剧", "战争")):
        like(api, genre, event_id=f"like-{number}")
        lists.append(api.recommend(MOVIES).json()["items"])
    assert len({json.dumps(items) for items in lists}) == 4
    for number in (2, 1, 0):
        api = visit(name, api, later=timedelta(minutes=1))
        assert api.session().json()["items"] == lists[number + 1]
        api.undo(f"like-{number}")
        assert api.recommend(MOVIES).json()["items"] == lists[number]
    assert identity(cinema, api)[0] == COLD


@both
def test_people_are_kept_apart(visit, browser, name):
    app = visit(name).http.app
    one, twin, other, new = (browser(app) for _ in range(4))
    for api, genre in ((one, "科幻"), (twin, "科幻"), (other, "战争")):
        like(api, genre)
    lists = [shown(api.recommend(MOVIES)) for api in (one, twin, other, new)]
    assert lists[0] == lists[1] and len({tuple(keys) for keys in lists}) == 3
    # Everybody numbers their own events, so this one is only known to somebody else.
    like(other, "喜剧", event_id="theirs")
    assert one.undo("theirs").status_code == 404 and shown(one.recommend(MOVIES)) == lists[0]


@both
def test_anime_stays_with_labels(cinema, visit, name):
    api, labels = visit(name), visit("labels")
    for each in (api, labels):
        each.recommend(ANIME)
        each.feedback("like", "anime:synthetic:a1")
        assert shown(each.recommend(ANIME))[0] == "anime:synthetic:a3"  # The other one with this genre.
    assert api.state["items"] == labels.state["items"]
    assert [identity(cinema, each)[0] for each in (api, labels)] == [f"{MODEL_VERSION}+taste-2"] * 2
    # Liking anime says nothing about films, so they are as for somebody new.
    assert shown(api.recommend(MOVIES)) == shown(visit(name).recommend(MOVIES))
    assert identity(cinema, api)[0] == COLD


def test_past_lists_can_be_computed_again_whatever_is_chosen_later(cinema, visit):
    """One session that goes through every setting, while the catalogue changes as well."""
    api = visit("off")
    api.recommend(MOVIES)
    for number, name in enumerate(("labels", "labels_cold_start", *NAMES, "structured", "off", "structured_mmr")):
        api = visit(name, api)
        api.recommend(MOVIES)
        liked = like(api, ("喜剧", "动作", "科幻", "剧情", "战争", "犯罪", "冒险")[number], event_id=f"e{number}")
        api.recommend({"domain": "movie", "themes": ["剧情"], "max_minutes": 140}, limit=20)
        api.recommend(ANIME)
        if number == 3:
            cinema.publish(film("m901", genres=["科幻"], quality_prior=1.0))
            withdraw(cinema.engine, items=[liked], basis="no longer")
        if number == 4:
            api.recommend(MOVIES)
            api.chat("不要恐怖片", domain="movie")
            api.undo("e2")
    found = summary(replay(cinema.engine))
    assert set(found) == {"off", "labels", "labels_cold_start", *NAMES}
    assert all(set(outcomes) == {"same"} for outcomes in found.values()), found
    used = {(row.config_revision.rpartition("=")[2], row.model_version) for row in cinema.sql(
        "SELECT DISTINCT config_revision, model_version FROM recommendation_snapshots WHERE config_revision LIKE '%personal%'")}
    assert {(name, VERSIONS[name]) for name in NAMES} <= used
    # A version names what made the list, so none of these is recorded for another setting.
    assert not {(name, VERSIONS[other]) for name in ("labels", *NAMES) for other in NAMES if name != other} & used


def test_lists_from_before_stay_on_the_screen_and_the_next_one_is_new(cinema, visit):
    api = visit("labels")
    like(api, "科幻")
    before = shown(api.recommend(MOVIES))
    for name in NAMES:
        api = visit(name, api)
        assert shown(api.session()) == before
        before = shown(api.recommend(MOVIES))
        assert identity(cinema, api)[0] == VERSIONS[name]
