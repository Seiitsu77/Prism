"""Idempotency, versions, snapshots, isolation and failure atomicity."""
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import pytest

from app.agent.intents import FeedbackIntent
from app.agent.rules import RuleIntentParser
from app.engine.fake import FakeEngine


# Repeated requests

def test_repeated_chat_returns_the_original_response_even_when_stale(movies, helpers):
    body = {"request_id": "again", "state_version": 1, "domain": "movie", "message": "第二个看过了",
            "snapshot_id": movies.state["snapshot_id"]}
    first, repeat = movies.post("chat", body), movies.post("chat", body)
    assert first.status_code == repeat.status_code == 200 and repeat.json() == first.json()
    assert helpers.keys(movies.session()) == ["movie:demo:1"]
    assert movies.session().json()["state_version"] == 2
    # Refreshing the version turns it into a different request under a used id.
    assert helpers.error_code(movies.post("chat", body | {"state_version": 2})) == (409, "IDEMPOTENCY_CONFLICT")


def test_repeated_feedback_does_not_remove_the_next_card(movies, helpers):
    body = {"event_id": "tap", "state_version": 1, "action": "watched", "item_key": "movie:demo:1",
            "snapshot_id": movies.state["snapshot_id"]}
    first, second = movies.post("feedback", body), movies.post("feedback", body)
    assert first.json() == second.json()
    assert helpers.keys(movies.session()) == ["movie:demo:2"]


def test_same_key_with_another_payload_conflicts(movies, helpers):
    movies.feedback("save", "movie:demo:1", event_id="k")
    before = movies.session().json()
    assert helpers.error_code(movies.feedback("like", "movie:demo:1", event_id="k")) == (409, "IDEMPOTENCY_CONFLICT")
    movies.chat("第一个看过了", request_id="r")
    assert helpers.error_code(movies.recommend({"domain": "anime", "themes": []}, request_id="r")) == (
        409, "IDEMPOTENCY_CONFLICT")
    assert before["state_version"] + 1 == movies.session().json()["state_version"]


def test_client_cannot_reuse_a_server_generated_event_id(movies, helpers):
    event_id = movies.chat("第二个看过了").json()["event_id"]
    assert helpers.error_code(movies.feedback("save", "movie:demo:1", event_id=event_id)) == (
        409, "IDEMPOTENCY_CONFLICT")


def test_repeated_clarification_is_stable(movies):
    first = movies.chat("第九个看过了", request_id="c")
    movies.chat("第二个看过了")
    body = first.request.read()
    again = movies.http.post("/api/v2/chat", content=body, headers={"content-type": "application/json"})
    assert again.json() == first.json()


# Versions and snapshots

@pytest.mark.parametrize("version", [0, 2, 99])
def test_wrong_version_is_rejected_without_writing(movies, helpers, version):
    before = movies.session().json()
    for response in (
        movies.chat("第二个看过了", state_version=version),
        movies.recommend({"domain": "anime", "themes": []}, state_version=version),
        movies.feedback("watched", "movie:demo:1", state_version=version),
    ):
        assert helpers.error_code(response) == (409, "STALE_STATE")
    assert movies.session().json() == before


def test_expired_view_is_rejected_then_succeeds_after_refresh(movies, helpers):
    old = dict(movies.state)
    movies.chat("第一个看过了")
    late = movies.chat("第一个看过了", state_version=old["state_version"], snapshot_id=old["snapshot_id"],
                       request_id="late")
    assert helpers.error_code(late) == (409, "STALE_STATE")
    # A rejected request records nothing, so the same id works once the client has refreshed.
    movies.state = movies.session().json()
    assert movies.chat("第一个看过了", request_id="late").status_code == 200
    assert helpers.keys(movies.session()) == []


def test_ordinals_resolve_against_the_snapshot_the_user_saw(movies, helpers):
    seen = movies.state["snapshot_id"]
    movies.chat("第一个看过了")
    response = movies.chat("第二个看过了", snapshot_id=seen)
    assert response.json()["event_id"]
    assert helpers.keys(response) == []


def test_unknown_snapshot_is_not_found(movies, helpers):
    assert helpers.error_code(movies.chat("第二个看过了", snapshot_id="nope")) == (404, "SNAPSHOT_NOT_FOUND")
    assert helpers.error_code(movies.feedback("save", "movie:demo:1", snapshot_id="nope")) == (
        404, "SNAPSHOT_NOT_FOUND")


def test_item_must_be_in_the_snapshot(movies, helpers):
    assert helpers.error_code(movies.feedback("watched", "anime:demo:2")) == (422, "INVALID_REQUEST")


def test_ordinal_without_a_snapshot_asks(movies):
    response = movies.chat("第二个看过了", snapshot_id=None).json()
    assert response["state_version"] == 1 and "event_id" not in response


# Users

def test_sessions_are_isolated(app, helpers):
    alice, bob = helpers.Api(app), helpers.Api(app)
    alice.chat("想看心理博弈类电影")
    event = alice.chat("第二个看过了", request_id="same").json()["event_id"]
    assert bob.session().json()["state_version"] == 0
    bob.chat("想看心理博弈类电影", request_id="same")
    assert helpers.keys(bob.session()) == ["movie:demo:1", "movie:demo:2"]

    foreign = alice.state["snapshot_id"]
    assert helpers.error_code(bob.chat("第一个看过了", snapshot_id=foreign)) == (404, "SNAPSHOT_NOT_FOUND")
    assert helpers.error_code(bob.feedback("save", "movie:demo:1", snapshot_id=foreign)) == (
        404, "SNAPSHOT_NOT_FOUND")
    foreign_undo, unknown_undo = bob.undo(event), bob.undo("never-existed")
    assert helpers.error_code(foreign_undo) == (404, "EVENT_NOT_FOUND")
    assert foreign_undo.json() == unknown_undo.json()
    assert helpers.keys(alice.session()) == ["movie:demo:1"]


def test_identity_comes_from_the_server(api, helpers):
    api.http.cookies.set("prism_session", "chosen-by-client", path="/api/v2")
    issued = api.session().headers["set-cookie"]
    assert "chosen-by-client" not in issued
    assert "HttpOnly" in issued and "SameSite=lax" in issued and "Path=/api/v2" in issued
    assert helpers.error_code(api.chat("换成电影", user_id="alice")) == (422, "INVALID_REQUEST")


def test_session_survives_a_refresh_and_failures_do_not_create_one(app, helpers):
    api = helpers.Api(app)
    assert "set-cookie" not in api.chat("换成电影", state_version=5).headers
    assert "set-cookie" in api.chat("换成电影").headers
    assert "set-cookie" not in api.session().headers
    assert api.session().json()["filters"]["domain"] == "movie"


# Failures

class FlakyParser(RuleIntentParser):
    result = None
    error = TimeoutError("想看的内容不应出现在日志里")

    def parse(self, message, context):
        if self.error:
            raise self.error
        return self.result or super().parse(message, context)


def test_model_outage_writes_nothing_and_leaves_manual_controls_working(make_app, helpers, caplog):
    parser = FlakyParser()
    api = helpers.Api(make_app(parser=parser))
    assert api.recommend({"domain": "movie", "themes": ["心理博弈"]}).status_code == 200
    before = api.session().json()

    assert helpers.error_code(api.chat("第二个看过了", request_id="retry")) == (503, "SERVICE_UNAVAILABLE")
    assert api.session().json() == before
    assert "想看的内容" not in caplog.text and "第二个看过了" not in caplog.text
    assert api.feedback("save", "movie:demo:1").status_code == 200

    parser.error = None
    assert api.chat("第二个看过了", request_id="retry").json()["reply"].startswith(("记下啦", "好，标记"))


@pytest.mark.parametrize("proposal", [
    {"kind": "sql", "query": "DROP TABLE"},
    {"kind": "search", "max_minutes": -5},
    {"kind": "search", "domain": "game"},
    {"kind": "feedback", "action": "watched", "item_key": "movie:demo:1"},
    "not an intent",
])
def test_invalid_model_output_is_an_outage(make_app, helpers, proposal):
    parser = FlakyParser()
    parser.error, parser.result = None, proposal
    api = helpers.Api(make_app(parser=parser))
    assert helpers.error_code(api.chat("你好")) == (503, "SERVICE_UNAVAILABLE")
    assert api.session().json()["state_version"] == 0


def test_model_pointing_past_the_list_asks_instead_of_writing(make_app, helpers):
    parser = FlakyParser()
    parser.error, parser.result = None, FeedbackIntent(action="watched", ordinal=7)
    api = helpers.Api(make_app(parser=parser))
    api.recommend({"domain": "movie", "themes": []})
    response = api.chat("随便什么").json()
    assert response["state_version"] == 1 and "event_id" not in response


def test_engine_outage_never_half_writes(make_app, helpers):
    healthy, broken = FakeEngine(), False

    def engine(**kwargs):
        if broken:
            raise ConnectionError
        return healthy(**kwargs)

    api = helpers.Api(make_app(engine=engine))
    api.recommend({"domain": "movie", "themes": ["心理博弈"]})
    before, broken = api.session().json(), True
    for response in (
        api.chat("第二个看过了", request_id="r"), api.feedback("watched", "movie:demo:1", event_id="e"),
        api.recommend({"domain": "anime", "themes": []}),
    ):
        assert helpers.error_code(response) == (503, "SERVICE_UNAVAILABLE")
    assert api.session().json() == before

    broken = False
    assert helpers.keys(api.feedback("watched", "movie:demo:1", event_id="e")) == ["movie:demo:2"]


# Concurrency

@pytest.fixture
def slow_movies(make_app, helpers):
    """The engine is slow enough that unlocked requests would all pass the version check together."""
    fake = FakeEngine()

    def engine(**kwargs):
        time.sleep(0.05)
        return fake(**kwargs)

    api = helpers.Api(make_app(engine=engine))
    api.recommend({"domain": "movie", "themes": ["心理博弈"]})
    return api


def _race(jobs):
    barrier = threading.Barrier(len(jobs))

    def go(job):
        barrier.wait(timeout=10)
        return job()

    with ThreadPoolExecutor(len(jobs)) as pool:
        return [f.result(timeout=20) for f in [pool.submit(go, job) for job in jobs]]


def _feedback(movies, event_id, item_key):
    return movies.http.post("/api/v2/feedback", json={
        "event_id": event_id, "state_version": 1, "action": "watched", "item_key": item_key,
        "snapshot_id": movies.state["snapshot_id"]})


def test_concurrent_duplicates_apply_once(slow_movies):
    responses = _race([lambda: _feedback(slow_movies, "tap", "movie:demo:1")] * 8)
    assert {r.status_code for r in responses} == {200}
    assert len({r.text for r in responses}) == 1
    assert slow_movies.session().json()["state_version"] == 2


def test_concurrent_different_writes_have_one_winner(slow_movies):
    responses = _race([lambda i=i: _feedback(slow_movies, f"tap{i}", "movie:demo:1") for i in range(8)])
    assert sorted(r.status_code for r in responses) == [200] + [409] * 7
    assert slow_movies.session().json()["state_version"] == 2
