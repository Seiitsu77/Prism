"""Personalised recommendations over HTTP, from the approved catalogue in PostgreSQL. All works are invented."""
import json
import logging
import math
from collections import Counter
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import event

from app import synthetic
from app.catalog.approval import approve, withdraw
from app.catalog import rights
from app.catalog.semantic import MAX_INTERESTS, Approximate, SemanticRetrieval
from app.db.embeddings import EmbeddingSpace
from app.personalization.engine import NEIGHBOURS, PersonalizedEngine
from app.personalization.profile import TasteProfile
from app.session import Exclusions, Signals
from backend.domains import MODEL_VERSION
from tests.integration.postgres.conftest import Shop

SPACE = EmbeddingSpace("synthetic", "1", 64)
MOVIES, ANIME = {"domain": "movie", "themes": []}, {"domain": "anime", "themes": []}
LABELS = {"personalization": "labels"}


def semantic(space):
    return {"personalization": "semantic", "embedding_model": space.model, "embedding_version": space.version,
            "embedding_dimension": space.dimension}


SEMANTIC = semantic(SPACE)
BY_LABELS, BY_MEANING = MODEL_VERSION + "+taste-2", MODEL_VERSION + "+taste-2+semantic"
RULES = "skip_ttl_seconds=86400;liked=hidden;"


class Clock:
    def __init__(self):
        self.now = datetime(2026, 1, 1, tzinfo=timezone.utc)

    def __call__(self):
        return self.now


# The 300 works that the demonstration uses


class Cinema(Shop):
    def __init__(self, url):
        super().__init__(url)
        lines = list(synthetic.demonstration())
        synthetic.permit(self.engine, "taste")
        self.works = {work["item_key"]: work for work in map(json.loads, lines)}
        self.load(*self.works.values())
        report = approve(self.engine, source="taste", basis="invented", semantic_fields=synthetic.SEMANTIC_FIELDS)
        assert report.refused == ()
        from app.catalog.embeddings import import_embeddings
        assert import_embeddings(self.engine, synthetic.embeddings(SPACE, lines), SPACE).rejected == []

    def genres(self, response):
        return [self.works[item["item_key"]]["genres"][0] for item in response.json()["items"]]

    def labels(self, key):
        return {label for kind in ("themes", "genres", "tags") for label in self.works[key][kind]}

    def rank(self, *liked, domain="movie", personal=None):
        """Every other work of the domain, in the order for somebody who likes these."""
        engine = personal or PersonalizedEngine(self.catalog())
        shown, items = [], None
        while items is None or items:  # At most 50 at a time.
            items = engine(filters={"domain": domain, "themes": []}, limit=50, excluded=[*liked, *shown],
                           signals=Signals(liked)).items
            assert {*liked, *shown}.isdisjoint(item["item_key"] for item in items)
            shown += [item["item_key"] for item in items]
        return shown


@pytest.fixture(scope="module")
def shared_cinema(server):
    from app.db.testing import temporary_database
    with temporary_database(server) as url:
        cinema = Cinema(url)
        yield cinema
        cinema.engine.dispose()


@pytest.fixture
def cinema(shared_cinema):
    """Every test has sessions of its own, and none changes the catalogue."""
    yield shared_cinema
    while shared_cinema.apps:  # Each of them holds connections.
        shared_cinema.apps.pop().state.database.dispose()


@pytest.fixture
def visit(cinema, browser):
    """Somebody new, with an application of their own unless one is given."""
    def start(settings=LABELS, app=None, **options):
        return browser(app or cinema.boot(settings=settings, **options))
    return start


def like(api, genre, domain="movie", **options):
    """Looks for a genre and likes the first result."""
    [item] = api.recommend({"domain": domain, "themes": [genre]}, limit=1).json()["items"]
    assert api.feedback("like", item["item_key"], **options).status_code == 200
    return item["item_key"]


def on_screen(api):
    return [item["item_key"] for item in api.state["items"]]


def keys(response):
    assert response.status_code == 200, response.text
    return [item["item_key"] for item in response.json()["items"]]


def identity(shop, api):
    [row] = shop.sql("SELECT model_version, config_revision FROM recommendation_snapshots WHERE snapshot_id = :s",
                     s=api.state["snapshot_id"])
    return tuple(row)


@pytest.fixture
def lines(caplog):
    caplog.set_level(logging.INFO, "prism.metrics")

    def read():
        found = [json.loads(r.getMessage()) for r in caplog.records if r.name == "prism.metrics"]
        caplog.clear()
        return found
    return read


@pytest.mark.parametrize("settings", [LABELS, SEMANTIC], ids=["labels", "semantic"])
def test_somebody_new_gets_the_same_as_without_personalisation(cinema, visit, lines, settings):
    usual, new = visit({}), visit(settings)
    for filters in (MOVIES, ANIME, {"domain": "movie", "themes": ["科幻"], "max_minutes": 120}):
        plain, personal = usual.recommend(filters), new.recommend(filters)
        assert plain.json()["items"] == personal.json()["items"] != []
        assert identity(cinema, new)[0] == identity(cinema, usual)[0] == MODEL_VERSION
        before, now = lines()
        assert "strategy" not in before and (now["strategy"], now["fallback"]) == ("prior", "no_likes")
    # But the settings are recorded, since the next list may well depend on them.
    assert identity(cinema, usual)[1] == "skip_ttl_seconds=86400"
    assert identity(cinema, new)[1].startswith(RULES + "personalization=" + settings["personalization"])


@pytest.mark.parametrize("settings", [LABELS, SEMANTIC], ids=["labels", "semantic"])
def test_liking_science_fiction_brings_more_of_it(cinema, visit, settings):
    api = visit(settings)
    before = Counter(cinema.genres(api.recommend(MOVIES)))
    liked = like(api, "科幻")
    after = api.recommend(MOVIES)
    assert before["科幻"] <= 2 and Counter(cinema.genres(after))["科幻"] >= 6
    # Every reason is a label of the liked film that the other one really has, and none is left out.
    for item in after.json()["items"]:
        assert item["evidence"] == sorted(cinema.labels(liked) & cinema.labels(item["item_key"]))


@pytest.mark.parametrize("settings", [LABELS, SEMANTIC], ids=["labels", "semantic"])
def test_what_is_ruled_out_stays_out_however_well_it_fits(cinema, visit, settings):
    api = visit(settings)
    like(api, "恐怖")
    like(api, "科幻")
    assert "恐怖" in cinema.genres(api.recommend(MOVIES))
    ruled_out = api.chat("不要恐怖片")
    assert ruled_out.json()["reply"].startswith("恐怖已经避开了。") and len(cinema.genres(ruled_out)) == 10
    assert "恐怖" not in cinema.genres(ruled_out) and "科幻" in cinema.genres(ruled_out)
    # Another like asks for a new list, and that one knows it too.
    assert "恐怖" not in cinema.genres(api.feedback("like", ruled_out.json()["items"][0]["item_key"]))


def test_every_unseen_work_of_the_genre_moves_up_together(cinema):
    of_genre = [key for key, work in cinema.works.items() if key.startswith("movie") and work["genres"] == ["科幻"]]
    cold, warm = cinema.rank(), cinema.rank(of_genre[0])
    assert sorted(cold) == sorted([*warm, of_genre[0]]) and len(cold) == 240  # Nothing else is lost or invented.
    unseen = of_genre[1:]
    gains = [cold.index(key) - warm.index(key) for key in unseen]
    assert sum(gains) / len(gains) > 40 and sum(gain >= 0 for gain in gains) == len(gains)


def test_several_interests_stay_side_by_side(cinema, visit):
    api = visit()
    genres = ("科幻", "喜剧", "恐怖")
    for genre in genres:
        like(api, genre)
    shown = Counter(cinema.genres(api.recommend(MOVIES, limit=20)))
    assert all(shown[genre] >= 3 for genre in genres) and sum(shown[genre] for genre in genres) >= 15


@pytest.mark.parametrize("settings", [LABELS, SEMANTIC], ids=["labels", "semantic"])
def test_undo_brings_back_the_profile_and_the_list(cinema, visit, settings):
    api = visit(settings, clock=Clock())
    like(api, "喜剧")
    steps = [api.recommend(MOVIES, limit=20).json()["items"]]
    like(api, "科幻", event_id="second")
    api.recommend(MOVIES, limit=20)
    ranked_by = identity(cinema, api)
    changed = api.state["items"]
    steps.append(api.undo("second").json()["items"])
    assert steps[0] == steps[1] != changed
    assert identity(cinema, api) == ranked_by


def test_undoing_the_only_like_leaves_nothing_personal(cinema, visit):
    api = visit(clock=Clock())
    cold = api.recommend(MOVIES).json()["items"]
    like(api, "科幻", event_id="only")
    assert api.recommend(MOVIES).json()["items"] != cold and identity(cinema, api)[0] == BY_LABELS
    assert api.undo("only").json()["items"] == cold and identity(cinema, api)[0] == MODEL_VERSION


def test_saving_watching_and_skipping_are_not_liking(cinema, visit):
    clock = Clock()
    api = visit(clock=clock)
    cold = [i["item_key"] for i in api.recommend(MOVIES, limit=20).json()["items"]]
    assert [i["item_key"] for i in api.feedback("save", cold[0]).json()["items"]] == cold
    without = [i["item_key"] for i in api.feedback("watched", cold[1]).json()["items"]]
    assert without[:18] == [cold[0], *cold[2:19]]
    skipped = [i["item_key"] for i in api.feedback("skip", cold[2]).json()["items"]]
    assert skipped[:17] == [cold[0], *cold[3:19]]
    assert identity(cinema, api)[0] == MODEL_VERSION
    assert all(item["evidence"] == [] for item in api.state["items"])
    clock.now += timedelta(hours=24)
    assert [i["item_key"] for i in api.recommend(MOVIES, limit=20).json()["items"]] == without


def test_watched_and_skipped_items_stay_hidden_whatever_somebody_likes(cinema, visit):
    clock = Clock()
    api = visit(clock=clock)
    like(api, "科幻")
    first, second = [i["item_key"] for i in api.recommend(MOVIES).json()["items"]][:2]
    api.feedback("watched", first)
    api.feedback("skip", second)
    assert {first, second}.isdisjoint(i["item_key"] for i in api.recommend(MOVIES, limit=50).json()["items"])
    clock.now += timedelta(hours=24)
    shown = [i["item_key"] for i in api.recommend(MOVIES, limit=50).json()["items"]]
    assert second in shown[:3] and first not in shown


def test_repeating_a_like_does_not_make_it_stronger(cinema, visit):
    api = visit(clock=Clock())
    api.recommend(MOVIES, limit=50)
    liked, seen = on_screen(api)[0], api.state["snapshot_id"]
    once = api.feedback("like", liked, event_id="a").json()["items"]
    body = {"event_id": "b", "state_version": api.state["state_version"], "action": "like", "item_key": liked,
            "snapshot_id": seen}
    second = api.post("feedback", body)
    assert second.json()["items"] == once
    # The same event sent again is answered from the record.
    assert api.http.post("/api/v2/feedback", json=body).content == second.content
    assert api.recommend(MOVIES, limit=50).json()["items"] == once
    # One of two likes remains after one undo. It counts as before and still hides the item.
    assert api.undo("b").json()["items"] == once and liked not in on_screen(api)
    assert api.undo("a").json()["items"] != once and liked in on_screen(api)


# Liked items are not recommended again


@pytest.mark.parametrize("settings", [LABELS, SEMANTIC], ids=["labels", "semantic"])
def test_a_liked_item_leaves_the_list_and_another_one_fills_the_place(cinema, visit, lines, settings):
    api = visit(settings)
    liked = []
    for turn in range(12):  # More than fit on one list, so whatever they push out has to be replaced.
        api.recommend(MOVIES)
        liked.append(on_screen(api)[0])
        assert api.feedback("like", liked[-1]).status_code == 200
        assert len(on_screen(api)) == 10 and set(liked).isdisjoint(on_screen(api))
    assert api.chat("不限主题").status_code == 200 and set(liked).isdisjoint(on_screen(api))
    # They still say what the user likes: by their labels, as queries for the vectors, and in the library.
    line = lines()[-1]
    assert (line["strategy"], line["fallback"], line["candidates"]) == (settings["personalization"], None, 240 - 12)
    assert all(item["evidence"] for item in api.state["items"])
    feedback = api.http.get("/api/v2/session?include=feedback").json()["feedback"]
    assert feedback["liked_item_keys"] == [e["item_key"] for e in feedback["active_events"]] == liked


def test_without_personalisation_a_liked_item_stays(cinema, visit):
    api = visit({})
    before = api.recommend(MOVIES).json()["items"]
    assert api.feedback("like", before[0]["item_key"]).json()["items"] == before
    assert identity(cinema, api) == (MODEL_VERSION, "skip_ttl_seconds=86400")


def test_a_saved_item_stays_until_it_is_liked_too(cinema, visit):
    api = visit()
    first, seen = keys(api.recommend(MOVIES))[0], api.state["snapshot_id"]
    assert first in keys(api.feedback("save", first)) and identity(cinema, api)[0] == MODEL_VERSION
    assert first not in keys(api.feedback("like", first, event_id="l", snapshot_id=seen))
    assert first in keys(api.undo("l")) and identity(cinema, api)[0] == MODEL_VERSION


@pytest.mark.parametrize("other, comes_back", [("watched", False), ("skip", True)])
def test_an_undo_shows_the_item_only_if_nothing_else_hides_it(cinema, visit, other, comes_back):
    clock = Clock()
    api = visit(clock=clock)
    first, seen = keys(api.recommend(MOVIES))[0], api.state["snapshot_id"]
    api.feedback("like", first, event_id="l")
    api.feedback(other, first, event_id="o", snapshot_id=seen)
    clock.now += timedelta(hours=23)
    assert first not in keys(api.undo("l"))
    # After a day, only the like would still hide it if it had been skipped.
    api.feedback("like", first, event_id="again", snapshot_id=seen)
    clock.now += timedelta(hours=1)
    assert first not in keys(api.recommend(MOVIES))
    assert (first in keys(api.undo("again"))) is comes_back
    assert first in keys(api.undo("o"))


def test_an_empty_list_stays_empty(shop, browser, lines):
    """Nothing that somebody liked comes back just to have something to show."""
    api = open_(shop, browser, film("m1", genres=["科幻"]), film("m2", genres=["科幻"]), film("a1", genres=["科幻"]))
    api.recommend(MOVIES)
    assert names(api.feedback("like", "movie:synthetic:m1")) == ["m2"] and identity(shop, api)[0] == BY_LABELS
    said = api.chat("喜欢第一个")
    assert names(said) == [] and said.json()["reply"].endswith(
        "能推荐的电影，你都看过、跳过或标过喜欢了。说“撤销”可以拿回最近的一部，也可以说“换成动漫”。")
    assert names(api.recommend(MOVIES)) == [] == names(api.session())
    assert identity(shop, api)[0] == MODEL_VERSION and lines()[-1]["fallback"] == "no_match"
    assert names(api.chat("换成动漫")) == ["a1"]
    assert names(api.chat("撤销")) == ["a1"] and names(api.recommend(MOVIES)) == ["m2"]


def test_turning_it_on_or_off_leaves_past_lists_alone(cinema, visit, browser):
    clock = Clock()
    before = visit({}, clock=clock)
    first = keys(before.recommend(MOVIES))
    shown = before.feedback("like", first[0]).json()["items"]
    assert shown[0]["item_key"] == first[0]
    # The session was made without personalisation, and goes on with it.
    on = browser(cinema.boot(settings=LABELS, clock=clock), before)
    assert on.session().json()["items"] == shown
    assert on.chat("收藏第一个").status_code == 200  # Refers to the list on screen, where it still is.
    saved = on.http.get("/api/v2/session?include=feedback").json()["feedback"]["saved_item_keys"]
    assert saved == [first[0]] and first[0] not in on_screen(on)
    off = browser(cinema.boot(clock=clock), on)
    assert first[0] not in [i["item_key"] for i in off.session().json()["items"]]
    assert keys(off.recommend(MOVIES)) == first


def test_two_people_with_different_likes_get_different_lists(cinema, visit):
    app = cinema.boot(settings=LABELS)
    one, other, third = (visit(app=app) for _ in range(3))
    like(one, "科幻")
    like(other, "历史")
    lists = [Counter(cinema.genres(api.recommend(MOVIES))) for api in (one, other, third)]
    assert [found.most_common(1)[0][0] for found in lists[:2]] == ["科幻", "历史"]
    assert lists[0]["科幻"] > lists[2]["科幻"] and lists[1]["历史"] > lists[2]["历史"]
    assert third.state["items"] == visit({}).recommend(MOVIES).json()["items"]  # Nobody else is affected.


@pytest.mark.parametrize("settings", [LABELS, SEMANTIC], ids=["labels", "semantic"])
def test_a_restart_forgets_nothing(cinema, visit, browser, settings):
    clock = Clock()
    api = visit(settings, clock=clock)
    for genre in ("科幻", "音乐"):
        like(api, genre)
    before = api.recommend(MOVIES, limit=20).json()["items"]
    row = identity(cinema, api)
    later = browser(cinema.boot(settings=settings, clock=clock), api)
    assert later.session().json()["items"] == before
    assert later.recommend(MOVIES, limit=20).json()["items"] == before and identity(cinema, later) == row


def test_a_chat_and_the_buttons_mean_the_same(cinema, visit):
    app = cinema.boot(settings=LABELS, clock=Clock())
    talking, clicking = visit(app=app), visit(app=app)
    for api in (talking, clicking):
        assert api.chat("想看科幻类电影").json()["items"]
    second = clicking.state["items"][1]["item_key"]
    said = talking.chat("喜欢第二个").json()
    assert clicking.feedback("like", second).json()["items"] == said["items"]
    assert identity(cinema, talking) == identity(cinema, clicking) == (
        BY_LABELS, RULES + "personalization=labels")
    assert talking.chat("不限主题").json()["items"] == clicking.recommend(MOVIES).json()["items"]
    # Undo as well, by either way.
    assert talking.chat("撤销").json()["items"] == clicking.undo(
        clicking.http.get("/api/v2/session?include=feedback").json()["feedback"]["active_events"][-1]["event_id"]
    ).json()["items"]
    assert identity(cinema, talking)[0] == identity(cinema, clicking)[0] == MODEL_VERSION


def test_past_answers_stay_as_they_were(cinema, visit):
    api = visit()
    body = {"request_id": "first", "state_version": 0, "filters": MOVIES, "limit": 10}
    first = api.post("recommend", body)
    like(api, "科幻")
    recorded = cinema.sql("SELECT * FROM snapshot_items ORDER BY session_id, snapshot_id, position")
    assert api.http.post("/api/v2/recommend", json=body).content == first.content
    current = api.session().json()
    assert api.session().json() == current
    assert cinema.sql("SELECT * FROM snapshot_items ORDER BY session_id, snapshot_id, position") == recorded


def test_the_filters_apply_as_before(cinema, visit):
    api = visit()
    like(api, "科幻")
    items = api.recommend({"domain": "movie", "themes": ["喜剧"], "max_minutes": 110}, limit=50).json()["items"]
    assert items and all(i["minutes"] <= 110 and i["evidence"] == ["喜剧"] for i in items)


# When vectors cannot help


@pytest.mark.parametrize("space", [
    EmbeddingSpace("synthetic", "2", 64), EmbeddingSpace("another", "1", 64)], ids=["version", "model"])
def test_without_vectors_the_labels_decide(cinema, visit, lines, caplog, space):
    api, plain = visit(semantic(space)), visit(LABELS)
    for person in (api, plain):
        like(person, "科幻")
        person.recommend(MOVIES)
    assert api.state["items"] == plain.state["items"]
    assert identity(cinema, api) == (BY_LABELS, RULES + "personalization=semantic;embedding="
                                     + json.dumps([space.model, space.version, 64]))
    ours = [line for line in lines() if "semantic" in line["config_revision"]]
    assert (ours[-1]["strategy"], ours[-1]["fallback"]) == ("labels", "no_vectors")


def test_a_space_without_vectors_is_reported_at_the_start(cinema, visit, caplog):
    with visit(semantic(EmbeddingSpace("synthetic", "2", 64))).http:
        assert "No vectors for synthetic 2 yet" in caplog.text
    caplog.clear()
    with visit(SEMANTIC).http, visit(LABELS).http, visit({}).http:
        assert "No vectors" not in caplog.text


def test_a_wrong_dimension_stops_the_start(cinema, visit):
    with pytest.raises(ValueError, match="synthetic 1 has 64 dimensions, not 32"):
        with visit(semantic(EmbeddingSpace("synthetic", "1", 32))).http:
            pass


# Controlled catalogues


def open_(shop, browser, *records, settings=LABELS, **options):
    if records:
        shop.publish(*records)
    return browser(shop.boot(settings=settings, **options))


def film(name, **labels):
    domain, length = {"m": ("movie", {"minutes": 90}), "a": ("anime", {"episodes": 12})}[name[0]]
    return {"schema_version": 1, "item_key": f"{domain}:synthetic:{name}", "title": name, "quality_prior": 0.5,
            "provenance": {"snapshot": "fixture-1"}, **length, **labels}


def names(response):
    assert response.status_code == 200, response.text
    return [item["title"] for item in response.json()["items"]]


def test_themes_follow_into_another_domain_and_nothing_else_does(shop, browser, lines):
    api = open_(shop, browser,
                film("m1", themes=["时间旅行"], genres=["科幻"], tags=["海边"]),
                film("a1"), film("a2", genres=["科幻"], tags=["海边"]), film("a3", themes=["时间旅行"], episodes=60),
                film("a4", themes=["校园"]))
    api.recommend({"domain": "movie", "themes": ["时间旅行"], "max_minutes": 100})
    api.feedback("like", "movie:synthetic:m1")
    switched = api.chat("换成动漫", domain="movie")
    # The search terms move as they always did, and the limit on minutes stays behind.
    assert switched.json()["filters"] == {"domain": "anime", "themes": ["时间旅行"]} and names(switched) == ["a3"]
    everything = api.chat("不限主题")
    assert names(everything) == ["a3", "a1", "a2", "a4"]  # a2 shares the genre and the tag, and gains nothing.
    assert everything.json()["items"][1]["score"] == everything.json()["items"][2]["score"]
    assert [i["evidence"] for i in everything.json()["items"]] == [["时间旅行"], [], [], []]
    assert identity(shop, api)[0] == BY_LABELS
    # Back to films, where all of it counts again.
    shop.publish(film("m2", genres=["科幻"]), film("m3", tags=["雨夜"], quality_prior=0.6))
    assert names(api.recommend(MOVIES))[0] == "m2"


def test_likes_from_another_domain_are_a_gentle_nudge(cinema):
    """Themes count from there as well, but less than likes from the domain itself."""
    anime = [key for key, work in cinema.works.items() if key.startswith("anime") and work["genres"] == ["科幻"]][:3]
    themes = {theme for key in anime for theme in cinema.works[key]["themes"]}
    films = [key for key, work in cinema.works.items() if key.startswith("movie") and themes & set(work["themes"])]
    cold, nudged = cinema.rank(), cinema.rank(*anime)
    gain = sum(cold.index(key) - nudged.index(key) for key in films) / len(films)
    own = [key for key in films if cinema.works[key]["genres"] == ["科幻"]][:3]
    direct = cinema.rank(*own)
    rest = [key for key in films if key not in own]
    assert gain > 3 and sum(nudged.index(key) for key in rest) > sum(direct.index(key) for key in rest)


def test_a_like_without_themes_stays_in_its_domain(shop, browser, lines):
    api = open_(shop, browser, film("m1", genres=["科幻"]), film("a1", genres=["科幻"]), film("a2", quality_prior=0.6))
    api.recommend(MOVIES)
    api.feedback("like", "movie:synthetic:m1")
    lines()
    assert names(api.recommend(ANIME)) == ["a2", "a1"] and identity(shop, api)[0] == MODEL_VERSION
    assert lines()[0]["fallback"] == "no_shared_themes"


def test_nothing_is_called_personal_if_no_result_has_to_do_with_the_likes(shop, browser, lines):
    api = open_(shop, browser, film("m1", genres=["科幻"]), film("m2", genres=["喜剧"], quality_prior=0.7), film("m3"))
    api.recommend(MOVIES)
    api.feedback("like", "movie:synthetic:m1")
    assert identity(shop, api)[0] == MODEL_VERSION
    assert [(i["title"], i["score"], i["evidence"]) for i in api.state["items"]] == [
        ("m2", 0.7, []), ("m3", 0.5, [])]
    assert lines()[-1]["fallback"] == "no_match"


def test_related_works_that_are_not_shown_do_not_make_a_list_personal(shop, browser, lines):
    api = open_(shop, browser, film("m1", genres=["科幻"]), film("m2", genres=["科幻"], quality_prior=0.1),
                film("m3", quality_prior=1))
    api.recommend(MOVIES)
    api.feedback("like", "movie:synthetic:m1")
    assert names(api.recommend(MOVIES, limit=1)) == ["m3"] and api.state["items"][0]["score"] == 1
    assert identity(shop, api)[0] == MODEL_VERSION and lines()[-1]["fallback"] == "no_match"
    api.recommend(MOVIES, limit=3)
    assert identity(shop, api)[0] == BY_LABELS


def test_a_liked_item_that_is_withdrawn_no_longer_counts(shop, browser, lines):
    records = film("m1", genres=["科幻"]), film("m2", genres=["科幻"]), film("m3", genres=["喜剧"], quality_prior=0.6)
    api = open_(shop, browser, *records)
    api.recommend(MOVIES)
    assert names(api.feedback("like", "movie:synthetic:m1")) == ["m2", "m3"]
    withdraw(shop.engine, items=["movie:synthetic:m1"], basis="test")
    assert names(api.recommend(MOVIES)) == ["m3", "m2"]
    assert identity(shop, api)[0] == MODEL_VERSION and lines()[-1]["fallback"] == "likes_unavailable"
    # The event is still there, so the like counts again if the item returns.
    feedback = api.http.get("/api/v2/session?include=feedback").json()["feedback"]
    assert [e["item_key"] for e in feedback["active_events"]] == ["movie:synthetic:m1"]
    approve(shop.engine, items=["movie:synthetic:m1"], basis="test")
    assert names(api.recommend(MOVIES)) == ["m2", "m3"]


def test_corrected_labels_count_from_the_next_list(shop, browser):
    api = open_(shop, browser, film("m1", genres=["科幻"]), film("m2", genres=["科幻"]), film("m3", genres=["喜剧"]))
    api.recommend(MOVIES)
    assert names(api.feedback("like", "movie:synthetic:m1")) == ["m2", "m3"]
    shop.publish(film("m1", genres=["喜剧"]))
    assert names(api.recommend(MOVIES)) == ["m3", "m2"]


def test_the_labels_of_works_that_were_never_approved_say_nothing(shop, browser):
    api = open_(shop, browser, film("m1", genres=["科幻"]), film("m2", genres=["喜剧"]), film("m3", genres=["科幻"]))
    shop.load(film("m1", genres=["喜剧"]))  # Imported again, but not approved.
    api.recommend(MOVIES)
    assert names(api.feedback("like", "movie:synthetic:m1")) == ["m3", "m2"]


def test_what_is_recorded_is_enough_to_compute_personal_lists_again(shop, browser):
    from app.storage.postgres import active_feedback
    clock = Clock()
    api = open_(shop, browser, film("m1", genres=["科幻"], themes=["时间旅行"]), film("m2", genres=["喜剧"]),
                film("m3", genres=["科幻"]), film("a1"), film("a2", themes=["时间旅行"]), clock=clock)
    for step in [
        lambda: api.recommend(MOVIES), lambda: api.feedback("like", "movie:synthetic:m1", event_id="l"),
        lambda: api.feedback("skip", "movie:synthetic:m3"), lambda: api.recommend(ANIME),
        lambda: shop.publish(film("m1", genres=["喜剧"], themes=["时间旅行"]), film("m4", genres=["科幻"])),
        lambda: api.recommend(MOVIES), lambda: api.recommend(MOVIES),
        lambda: withdraw(shop.engine, items=["movie:synthetic:m1"], basis="b"), lambda: api.recommend(MOVIES),
        lambda: approve(shop.engine, items=["movie:synthetic:m1"], basis="b"), lambda: api.recommend(MOVIES),
        lambda: api.undo("l"),
    ]:
        clock.now += timedelta(hours=7)
        step()
    shop.publish(*(film(f"m{n}", genres=["喜剧"], quality_prior=1) for n in range(1, 8)))
    rows = shop.sql("""
        SELECT r.*, ARRAY(SELECT jsonb_build_object('item_key', item_key, 'title', title, 'score', score,
                                                    'evidence', evidence) || details
                            FROM snapshot_items i WHERE (i.session_id, i.snapshot_id) = (r.session_id, r.snapshot_id)
                           ORDER BY position) AS items
          FROM recommendation_snapshots r ORDER BY state_version""")
    engine = PersonalizedEngine(shop.catalog())
    for row in rows:
        with shop.engine.begin() as db:
            active = active_feedback(db, row.session_id, row.state_version)
        again = engine(filters=row.filters, limit=row.item_limit, signals=Signals.of(active),
                       excluded=Exclusions(liked=True).keys(row.filters["domain"], active, row.ranked_at),
                       revision=row.catalog_revision)
        assert (again.items, again.catalog_revision) == (row.items, row.catalog_revision)
        assert row.model_version == MODEL_VERSION + again.variant
    assert [r.model_version == BY_LABELS for r in rows] == [False, True, False, True, True, True, False, True, False]


# Vectors made up by hand


def service(library, **options):
    catalog = library.shop.catalog()
    return PersonalizedEngine(catalog, SemanticRetrieval(library.engine, catalog), options.get("space", library.space))


def order(engine, *liked, filters=MOVIES, excluded=()):
    liked = tuple(f"{'movie' if n[0] == 'm' else 'anime'}:synthetic:{n}" for n in liked)
    ranking = engine(filters=filters, limit=50, excluded=[*excluded, *liked], signals=Signals(liked))
    return [item["title"][1:] for item in ranking.items], ranking.variant


def shelf(library, **vectors):
    records = {name: library.record(name, quality_prior=0.5) for name in vectors}
    library.publish(*records.values())
    library.embed(*((records[name], vector) for name, vector in vectors.items() if vector))
    return records


def test_what_is_similar_in_meaning_is_found_without_a_common_label(library):
    shelf(library, m1=[1, 0, 0], m2=[0, 1, 0], m3=[0.9, 0.1, 0], m4=None)
    assert order(service(library), "m1") == (["m3", "m2", "m4"], "+taste-2+semantic")
    assert order(service(library)) == (["m1", "m2", "m3", "m4"], "")


def test_each_liked_item_keeps_its_own_neighbours(library):
    """The average of the two is closest to m5, which resembles neither of them much."""
    shelf(library, m1=[1, 0, 0], m2=[0, 1, 0], m3=[0.95, 0, 0.3], m4=[0, 0.95, 0.3], m5=[0.6, 0.6, 0.5])
    near = library.retrieval().neighbours(library.space, ["movie:synthetic:m1", "movie:synthetic:m2"], MOVIES, limit=10)
    assert near.interests == 2 and near.exact and len(near.similarity) == 3
    assert order(service(library), "m1", "m2")[0] == ["m3", "m4", "m5"]


def test_something_near_two_likes_is_one_candidate_with_the_higher_similarity(library):
    shelf(library, m1=[1, 0, 0], m2=[0, 1, 0], m3=[0.8, 0.6, 0])
    near = library.retrieval().neighbours(library.space, ["movie:synthetic:m1", "movie:synthetic:m2"], MOVIES, limit=10)
    assert near.similarity == {"movie:synthetic:m3": pytest.approx(0.8)}
    assert order(service(library), "m1", "m2")[0] == ["m3"]


def test_only_the_latest_likes_are_searched_for(library):
    vectors = {f"m{n}": [1, n / 10, 0] for n in range(1, 9)}
    shelf(library, **vectors, m9=[1, 0, 0])
    likes = [f"movie:synthetic:m{n}" for n in (8, 7, 6, 5, 4, 3, 2, 1)]
    seen = library.retrieval().neighbours(library.space, likes, MOVIES, limit=10)
    assert seen.interests == MAX_INTERESTS == 5
    assert seen.similarity == {"movie:synthetic:m9": pytest.approx(1 / math.hypot(*vectors["m4"]))}  # Not that of m1.


def test_vectors_of_an_old_text_do_not_count(library):
    records = shelf(library, m1=[1, 0, 0], m2=[0, 1, 0], m3=[1, 0, 0])
    library.publish({**records["m1"], "tags": ["新"]})  # The liked item's own vector is out of date now.
    assert order(service(library), "m1") == (["m2", "m3"], "")
    library.embed(({**records["m1"], "tags": ["新"]}, [1, 0, 0]))
    assert order(service(library), "m1")[0] == ["m3", "m2"]
    library.publish({**records["m3"], "tags": ["旧"]})  # And now that of the candidate.
    near = library.retrieval().neighbours(library.space, ["movie:synthetic:m1"], MOVIES, limit=10)
    assert set(near.similarity) == {"movie:synthetic:m2"}


def test_withdrawn_items_are_neither_searched_for_nor_found(library):
    shelf(library, m1=[1, 0, 0], m2=[0, 1, 0], m3=[1, 0, 0])
    withdraw(library.engine, items=["movie:synthetic:m3"], basis="test")
    assert order(service(library), "m1")[0] == ["m2"]
    withdraw(library.engine, items=["movie:synthetic:m1"], basis="test")
    assert library.retrieval().neighbours(library.space, ["movie:synthetic:m1"], MOVIES, limit=10).interests == 0
    assert order(service(library), "m1") == (["m2"], "")


def test_vectors_of_other_models_and_domains_are_never_compared(library):
    records = shelf(library, m1=[1, 0, 0], m2=None, m3=[0, 1, 0], a1=[1, 0, 0], a2=None)
    other = EmbeddingSpace("synthetic", "2", 3)
    library.embed((records["m2"], [1, 0, 0]), space=other)
    assert order(service(library), "m1") == (["m2", "m3"], "")  # m2 has none in this space, and m3 is unlike it.
    assert order(service(library, space=other), "m1") == (["m2", "m3"], "")
    assert order(service(library), "a1") == (["m1", "m2", "m3"], "")
    assert order(service(library), "m1", filters=ANIME) == (["a1", "a2"], "")


def test_filters_and_exclusions_apply_to_neighbours(library):
    records = [library.record("m1", minutes=300, tags=["甲"]), library.record("m2", tags=["乙"]),
               library.record("m3", minutes=200, tags=["乙"]), library.record("m4", tags=["乙"]), library.record("m5")]
    library.publish(*records)
    library.embed(*((record, [1, 0, 0]) for record in records))
    near = library.retrieval().neighbours(
        library.space, ["movie:synthetic:m1"], {"domain": "movie", "themes": ["乙"], "max_minutes": 120}, limit=10,
        excluded=["movie:synthetic:m4"])
    assert set(near.similarity) == {"movie:synthetic:m2"}  # Though the liked item itself is far too long.


def test_liked_items_are_searched_for_but_not_found(library):
    shelf(library, m1=[1, 0, 0], m2=[1, 0.1, 0], m3=[1, 0.2, 0])
    assert order(service(library), "m1", "m2") == (["m3"], "+taste-2+semantic")
    assert order(service(library), "m1", "m2", "m3") == ([], "")


def test_hidden_items_do_not_take_the_place_of_neighbours(library, monkeypatch):
    monkeypatch.setattr("app.personalization.engine.NEIGHBOURS", 1)
    shelf(library, m1=[1, 0, 0], m2=[1, 0.1, 0], m3=[1, 0.2, 0], m4=None)
    assert order(service(library), "m1", excluded=["movie:synthetic:m2"]) == (["m3", "m4"], "+taste-2+semantic")


def test_the_index_finds_what_an_exact_search_finds(library):
    shelf(library, **{f"m{n}": [1, n / 40, (n % 7) / 10] for n in range(1, 60)})
    library.index()
    find = library.retrieval().neighbours
    likes = ["movie:synthetic:m1", "movie:synthetic:m50"]
    exact = find(library.space, likes, MOVIES, limit=8)
    quick = find(library.space, likes, MOVIES, limit=8, approximate=Approximate(few=0))
    assert (exact.exact, quick.exact) == (True, False) and quick.similarity == pytest.approx(exact.similarity)
    assert find(library.space, likes, MOVIES, limit=8, approximate=Approximate()).exact  # Too few to bother.


@pytest.mark.parametrize("limit", [0, 1001])
def test_the_number_of_neighbours_is_limited(library, limit):
    with pytest.raises(ValueError, match="limit must be from 1 to 1000"):
        library.retrieval().neighbours(library.space, [], MOVIES, limit=limit)


def test_no_likes_need_no_search(library):
    assert library.retrieval().neighbours(library.space, [], MOVIES, limit=5).similarity == {}


def test_an_approval_in_between_does_not_mix_two_revisions(library, monkeypatch):
    records = shelf(library, m1=[1, 0, 0], m2=[0, 1, 0], m3=[0.9, 0.1, 0])
    engine, real, asked = service(library), SemanticRetrieval.neighbours, []

    def interrupted(self, *args, revision=None, **options):
        if not asked:
            library.publish(library.record("m4"))
            withdraw(library.engine, items=[records["m3"]["item_key"]], basis="test")
        asked.append(revision)
        return real(self, *args, revision=revision, **options)

    monkeypatch.setattr(SemanticRetrieval, "neighbours", interrupted)
    liked = ("movie:synthetic:m1",)
    first = engine(filters=MOVIES, limit=10, excluded=list(liked), signals=Signals(liked))
    assert [i["title"] for i in first.items] == ["片m3", "片m2"] and asked == [None, first.catalog_revision]


# Cost and privacy


def test_the_number_of_queries_depends_neither_on_likes_nor_on_items(cinema):
    sent = []

    def listen(*args):
        sent.append(args[2])

    works = [key for key in cinema.works if key.startswith("movie")]
    catalog = cinema.catalog()
    event.listen(cinema.engine, "before_cursor_execute", listen)
    try:
        counts = {}
        for name, engine in (("labels", PersonalizedEngine(catalog)),
                             ("semantic", PersonalizedEngine(catalog, SemanticRetrieval(cinema.engine, catalog), SPACE))):
            for likes in (0, 1, 5, 100):
                for _ in range(2):  # The first one may have to load records.
                    sent.clear()
                    with rights.request():
                        engine(filters=MOVIES, limit=10, excluded=works[:likes], signals=Signals(tuple(works[:likes])))
                    assert all(statement.lstrip().startswith("SELECT") for statement in sent)
                counts[name, likes] = len(sent)
    finally:
        event.remove(cinema.engine, "before_cursor_execute", listen)
    # One of them each time is the register of permissions. Candidates and vectors go by the same reading.
    assert counts == {("labels", 0): 3, ("labels", 1): 3, ("labels", 5): 3, ("labels", 100): 3,
                      ("semantic", 0): 3, ("semantic", 1): 6, ("semantic", 5): 10, ("semantic", 100): 10}


def test_the_log_has_numbers_and_no_taste(cinema, visit, lines, caplog):
    api = visit(SEMANTIC)
    liked = like(api, "科幻")
    lines()
    api.recommend(MOVIES)
    everything = caplog.text
    [line] = lines()
    assert (line["strategy"], line["fallback"], line["model_version"]) == ("semantic", None, BY_MEANING)
    assert line["candidates"] == 239 and 0 < line["semantic_candidates"] <= NEIGHBOURS
    parts = [line[name] for name in ("catalog_ms", "profile_ms", "semantic_ms", "rank_ms")]
    assert min(parts) >= 0 and sum(parts) <= line["engine_ms"] <= line["total_ms"]
    assert line["totals"]["as_configured"] >= 1 and 0 <= line["totals"]["fallback_rate"] <= 1
    work = cinema.works[liked]
    for private in (liked, work["title"], *work["themes"], *work["genres"], *work["tags"], "likes\"", "counts",
                    api.http.cookies["prism_session"], "\\u"):
        assert private not in everything


def test_a_client_never_sees_how_a_list_was_made(cinema, visit):
    usual, api = visit({}), visit(SEMANTIC)
    for person in (usual, api):
        like(person, "科幻")
        person.recommend(MOVIES)
    assert set(api.state) == set(usual.state)
    assert {frozenset(i) for i in api.state["items"]} <= {frozenset(i) for i in usual.state["items"]} | {
        frozenset({"item_key", "title", "score", "evidence", "minutes"})}


def test_the_profile_of_a_session_can_be_inspected(cinema):
    """What a later phase would build on: the same profile from the same feedback, every time."""
    liked = [key for key, work in cinema.works.items() if work["genres"] == ["科幻"]][:3]
    found = cinema.catalog().candidates("movie", named=liked)
    profile = TasteProfile.build(Signals(tuple(liked), {"like": 3}), found.named)
    assert profile == TasteProfile.build(Signals(tuple(liked), {"like": 3}), cinema.catalog().candidates(
        "anime", named=liked).named)
    assert profile.within("movie").genres == {"科幻": 0.875} and profile.counts == {"like": 3}
