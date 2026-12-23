"""Exchanging the ranking strategy of a running application, over HTTP. All works are invented."""
import json
from datetime import timedelta

import pytest

from app.catalog.approval import withdraw
from app.personalization.replay import replay, summary
from app.personalization.strategies import STRATEGIES, Labels, Plan
from app.synthetic import films
from backend.domains import MODEL_VERSION
from backend.domains.ranking import Hit, Score
from tests.integration.postgres.test_pg_personalization import (
    ANIME,
    LABELS,
    MOVIES,
    RULES,
    SEMANTIC,
    Clock,
    film,
    names,
)
from tests.integration.ranking import TakingTurns

KNOWN = {**STRATEGIES, "taking_turns": TakingTurns}
FILMS = [film(f"m{n}", genres=genres, themes=themes, quality_prior=n / 20) for n, (genres, themes) in enumerate([
    (["科幻"], ["时间旅行"]), (["科幻"], []), (["科幻", "喜剧"], []), (["喜剧"], ["时间旅行"]), (["喜剧"], []),
    (["战争"], []), (["战争"], ["家国抉择"]), ([], []), (["科幻"], ["家国抉择"]), ([], [])], start=1)]
SERIES = [film("a1", themes=["时间旅行"]), film("a2", genres=["科幻"]), film("a3")]


def key(name):
    return f"movie:synthetic:{name}"


@pytest.fixture
def cinema(shop):
    shop.publish(*FILMS, *SERIES)
    return shop


@pytest.fixture
def visit(cinema, browser):
    """Continues with an earlier session if there is one, in an application that knows nothing but the database."""
    clock = Clock()

    def start(strategy=None, earlier=None, settings=LABELS):
        clock.now += timedelta(hours=1)
        return browser(cinema.boot(settings=settings, strategy=strategy, clock=clock), earlier)
    return start


def test_a_strategy_is_used_from_the_request_to_the_record(cinema, visit):
    api = visit(TakingTurns())
    assert names(api.recommend(MOVIES, limit=4)) == names(visit(TakingTurns()).recommend(MOVIES, limit=4))
    api.feedback("like", key("m1"))
    shown = api.recommend(MOVIES).json()["items"]
    assert {"m2", "m3", "m9"} == {item["title"] for item in shown[:3]} and shown[0]["evidence"] == ["科幻"]
    rows = cinema.sql("SELECT model_version, config_revision FROM recommendation_snapshots ORDER BY created_at")
    assert {tuple(row) for row in rows} == {
        (f"{MODEL_VERSION}+turns-1+everything", RULES + "personalization=taking_turns"),
        (f"{MODEL_VERSION}+turns-1", RULES + "personalization=taking_turns")}


def test_every_past_list_can_be_computed_again_after_the_strategy_was_changed(cinema, visit):
    """One session that goes through four settings, while the catalogue changes as well."""
    api = visit()
    api.recommend(MOVIES)
    api.feedback("like", key("m1"), event_id="first")
    by_labels = names(api.recommend(MOVIES))
    api = visit(TakingTurns(), api)
    assert names(api.session()) == by_labels  # What is on the screen stays there.
    assert names(api.recommend(MOVIES)) != by_labels
    api.feedback("skip", key("m2"))
    cinema.publish(film("m1", genres=["战争"]), film("m11", genres=["科幻"], quality_prior=0.9))
    api.recommend({"domain": "movie", "themes": ["战争"]})
    api.recommend(ANIME)
    api = visit(None, api, settings={})
    api.recommend(MOVIES)
    api = visit(None, api)
    api.recommend(MOVIES)
    withdraw(cinema.engine, items=[key("m1")], basis="b")
    api.recommend(MOVIES)
    api = visit(TakingTurns(), api)
    api.chat("不要战争片", domain="movie")
    api.undo("first")
    cinema.publish(film("m12", genres=["喜剧"], quality_prior=1))
    assert summary(replay(cinema.engine, KNOWN)) == {"labels": {"same": 5}, "off": {"same": 1}, "taking_turns": {"same": 6}}


def test_a_list_is_only_computed_again_by_what_made_it(cinema, visit):
    api = visit(TakingTurns())
    api.feedback("like", api.recommend(MOVIES).json()["items"][0]["item_key"])
    api = visit(None, api)
    api.recommend(MOVIES)
    assert summary(replay(cinema.engine)) == {"labels": {"same": 1}, "taking_turns": {"another_version": 2}}
    newer = {**KNOWN, "taking_turns": lambda: TakingTurns(versions={"taking_turns": "turns-2", "everything": "turns-1+everything"})}
    assert summary(replay(cinema.engine, newer))["taking_turns"] == {"another_version": 1, "same": 1}
    # With vectors it is not tried: they are replaced when the model or a text changes.
    visit(None, api, settings=SEMANTIC).recommend(MOVIES)
    assert summary(replay(cinema.engine))["semantic"] == {"vectors": 1}
    [last] = cinema.sql("SELECT max(created_at) AS at FROM recommendation_snapshots")
    assert summary(replay(cinema.engine, since=last.at)) == {"semantic": {"vectors": 1}}


def test_a_change_without_a_new_version_is_found(cinema, visit):
    class Silent(TakingTurns):
        def plan(self, context):
            plan = super().plan(context)
            return Plan(plan.score, plan.rests_on, lambda ordered: (
                Hit(hit.item, Score(hit.score.value / 2, hit.score.evidence)) for hit in plan.rerank(ordered)))
    api = visit(TakingTurns())
    api.feedback("like", api.recommend(MOVIES).json()["items"][0]["item_key"])
    assert summary(replay(cinema.engine, {**KNOWN, "taking_turns": Silent})) == {"taking_turns": {"different": 2}}

    class Modest(TakingTurns):  # The same lists, but it no longer says that they are personal.
        def plan(self, context):
            plan = super().plan(context)
            return Plan(plan.score, lambda shown: "everything", plan.rerank)
    assert summary(replay(cinema.engine, {**KNOWN, "taking_turns": Modest})) == {"taking_turns": {"different": 1, "same": 1}}


def test_undo_and_a_restart_work_as_with_labels(cinema, visit):
    api = visit(TakingTurns())
    before = api.recommend(MOVIES).json()["items"]
    api.feedback("like", key("m1"), event_id="one")
    after_one = api.recommend(MOVIES).json()["items"]
    api.feedback("like", key("m6"), event_id="two")
    assert api.state["items"] != after_one
    api = visit(TakingTurns(), api)
    assert api.undo("two").json()["items"] == after_one
    api = visit(TakingTurns(), api)
    assert api.recommend(MOVIES).json()["items"] == after_one and api.undo("one").json()["items"] == before


def test_people_are_kept_apart_and_the_same_likes_give_the_same_list(cinema, visit, browser):
    app = visit(TakingTurns()).http.app
    one, twin, other, new = (browser(app) for _ in range(4))
    for api, liked in ((one, "m1"), (twin, "m1"), (other, "m6")):
        api.recommend(MOVIES)
        api.feedback("like", key(liked))
    lists = [api.recommend(MOVIES).json()["items"] for api in (one, twin, other, new)]
    assert lists[0] == lists[1] and lists[0] != lists[2] and lists[3] not in lists[:3]
    assert new.undo("fb-2").status_code == 404 and one.recommend(MOVIES).json()["items"] == lists[0]


def test_hidden_items_and_filters_do_not_depend_on_the_strategy(cinema, visit):
    api = visit(TakingTurns())
    api.recommend(MOVIES)
    for action, name in (("like", "m1"), ("skip", "m2"), ("watched", "m3")):
        api.feedback(action, key(name))
    assert not {"m1", "m2", "m3"} & {*names(api.recommend(MOVIES))}
    assert names(api.recommend({"domain": "movie", "themes": ["科幻"]})) == ["m9"]
    api.recommend(MOVIES)
    assert not {"m6", "m7", "m8", "m10"} & {*names(api.chat("不要战争片", domain="movie"))}


# The cold start, by its setting


COLD = {"personalization": "labels_cold_start"}


@pytest.fixture
def unrated(shop):
    """As the real films: nobody knows how good they are."""
    shop.publish(*map(json.loads, films(120)))
    return shop


def model(shop, api):
    [row] = shop.sql("SELECT model_version, config_revision FROM recommendation_snapshots WHERE snapshot_id = :s",
                     s=api.state["snapshot_id"])
    return tuple(row)


def test_new_people_get_a_varied_page_only_if_that_is_chosen(unrated, browser):
    def first(**settings):
        api = browser(unrated.boot(settings=settings))
        api.recommend(MOVIES)
        return api, [int(key.rsplit(":")[2]) for key in (item["item_key"] for item in api.state["items"])]
    usual, by_key = first()
    _, by_labels = first(**LABELS)
    api, varied = first(**COLD)
    assert by_key == by_labels == [1, 10, 100, 101, 102, 103, 104, 105, 106, 107]
    assert set(varied) != set(by_key) and first(**COLD)[1] == varied  # The same for every new person.
    assert model(unrated, usual) == (MODEL_VERSION, "skip_ttl_seconds=86400")
    assert model(unrated, api) == (f"{MODEL_VERSION}+cold-start-1", RULES + "personalization=labels_cold_start")
    assert [item["evidence"] for item in api.state["items"]] == [[]] * 10
    assert {frozenset(item) for item in api.state["items"]} <= {frozenset(item) for item in usual.state["items"]} | {
        frozenset({"item_key", "title", "score", "evidence", "minutes"})}


def test_the_first_like_ends_the_cold_start_and_its_undo_brings_it_back(unrated, browser, caplog):
    caplog.set_level("INFO", "prism.metrics")
    api, labels = (browser(unrated.boot(settings=chosen)) for chosen in (COLD, LABELS))
    before = api.recommend(MOVIES).json()["items"]
    genres = {row.item_key: row.genres for row in unrated.sql("SELECT item_key, genres FROM media_items")}
    liked = next(item["item_key"] for item in before if genres[item["item_key"]])
    after = api.feedback("like", liked, event_id="one").json()["items"]
    labels.recommend({"domain": "movie", "themes": genres[liked][:1]}, limit=50)
    labels.feedback("like", liked)
    assert after == labels.recommend(MOVIES).json()["items"] != before
    assert model(unrated, api)[0] == f"{MODEL_VERSION}+taste-2"
    later = browser(unrated.boot(settings=COLD), api)
    assert later.undo("one").json()["items"] == before and model(unrated, later)[0] == f"{MODEL_VERSION}+cold-start-1"
    said = [(line["strategy"], line["fallback"]) for line in map(json.loads, (
        r.getMessage() for r in caplog.records if r.name == "prism.metrics")) if "labels_cold" in line["config_revision"]]
    assert said == [("cold_start", "no_likes"), ("labels_cold_start", None), ("cold_start", "no_likes")]


def test_hidden_films_and_conditions_hold_during_the_cold_start(unrated, browser):
    api = browser(unrated.boot(settings=COLD))
    api.recommend(MOVIES)
    hidden = set()
    for action, place in (("watched", 0), ("skip", 4)):
        # From the list as it is now: without the first film, later places may go to others as well.
        hidden.add(api.state["items"][place]["item_key"])
        assert api.feedback(action, api.state["items"][place]["item_key"]).status_code == 200
    assert not hidden & {item["item_key"] for item in api.recommend(MOVIES, limit=50).json()["items"]}
    assert model(unrated, api)[0] == f"{MODEL_VERSION}+cold-start-1"  # Neither of the two is a like.
    genres = {f"movie:synthetic:{n}": record for n, record in enumerate(map(json.loads, films(120)), 1)}
    for item in api.recommend({"domain": "movie", "themes": ["剧情"], "max_minutes": 110}).json()["items"]:
        assert "剧情" in genres[item["item_key"]]["genres"] and item["minutes"] <= 110 and item["evidence"] == ["剧情"]
    api.recommend(MOVIES)
    for item in api.chat("不要剧情片", domain="movie").json()["items"]:
        assert "剧情" not in genres[item["item_key"]]["genres"]


def test_cold_start_lists_can_be_computed_again_and_older_ones_stay_as_they_were(unrated, browser):
    api = browser(unrated.boot(settings=LABELS))
    api.recommend(MOVIES)
    api = browser(unrated.boot(settings=COLD), api)
    api.recommend(MOVIES)
    api.recommend({"domain": "movie", "themes": ["剧情", "喜剧"], "max_minutes": 120}, limit=20)
    api.feedback("skip", api.state["items"][0]["item_key"])
    api.chat("不要剧情片", domain="movie")
    unrated.publish(film("m999", genres=["科幻"], quality_prior=0.9))  # From here on, one film is rated.
    api.recommend(MOVIES)
    assert (api.state["items"][0]["title"], model(unrated, api)[0]) == ("m999", MODEL_VERSION)
    assert summary(replay(unrated.engine)) == {"labels": {"same": 1}, "labels_cold_start": {"same": 5}}


class Broken(Labels):
    """Ranks what it should not, which a list must never show."""

    def plan(self, context):
        plan = super().plan(context)
        return plan and Plan(plan.score, plan.rests_on, lambda ordered: [Hit(context.liked[0], Score(1.0)), *ordered])


def test_a_failing_strategy_leaves_nothing_behind(cinema, visit):
    api = visit(Broken())
    assert api.recommend(MOVIES).status_code == 200  # Nothing is liked yet, so it has nothing to do.
    before = api.session().json()
    failed = api.feedback("like", key("m1"), event_id="e")
    assert (failed.status_code, failed.json()["error"]["code"]) == (503, "SERVICE_UNAVAILABLE")
    assert api.session().json() == before and cinema.sql("SELECT count(*) FROM interaction_events") == [(0,)]
    # The same event goes through as soon as the strategy is replaced.
    api = visit(None, api)
    assert "m1" not in names(api.feedback("like", key("m1"), event_id="e"))


def test_the_public_answer_does_not_say_which_strategy_it_was(cinema, visit):
    answers = []
    for strategy in (None, TakingTurns()):
        api = visit(strategy)
        api.recommend(MOVIES)
        answers.append(api.feedback("like", key("m1")).json())
    assert [set(answer) for answer in answers][0] == set(answers[1])
    assert {frozenset(item) for item in answers[0]["items"]} == {frozenset(item) for item in answers[1]["items"]}
    assert "turns" not in json.dumps(answers)


def test_the_log_of_another_strategy_has_no_taste_either(cinema, visit, caplog):
    caplog.set_level("INFO", "prism.metrics")
    api = visit(TakingTurns())
    api.recommend(MOVIES)
    api.feedback("like", key("m1"))
    line = json.loads([r for r in caplog.records if r.name == "prism.metrics"][-1].getMessage())
    assert (line["strategy"], line["fallback"], line["model_version"]) == ("taking_turns", None, f"{MODEL_VERSION}+turns-1")
    assert 0 <= line["rerank_ms"] <= line["rank_ms"] <= line["engine_ms"] <= line["total_ms"]
    for private in ("m1", "synthetic", "科幻", "时间旅行", "\\u", api.http.cookies["prism_session"]):
        assert private not in caplog.text
