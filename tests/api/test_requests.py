"""Validation, feedback semantics and the error envelope."""
from datetime import timedelta

import pytest

from app import session as session_module

MOVIE = {"domain": "movie", "themes": ["心理博弈"]}


@pytest.mark.parametrize("filters", [
    {"domain": "movie", "themes": [], "max_episodes": 12},
    {"domain": "anime", "themes": [], "max_minutes": 120},
    {"domain": "game", "themes": []},
    {"domain": "movie", "themes": [], "max_minutes": 0},
    {"domain": "movie", "themes": [], "max_minutes": "120"},
    {"domain": "movie", "themes": [" "]},
    {"themes": []},
])
def test_bad_filters(api, helpers, filters):
    assert helpers.error_code(api.recommend(filters)) == (422, "INVALID_REQUEST")
    assert api.session().json()["state_version"] == 0


@pytest.mark.parametrize("limit", [0, 51, "5", True, None])
def test_bad_limit(api, helpers, limit):
    assert helpers.error_code(api.recommend(MOVIE, limit=limit)) == (422, "INVALID_REQUEST")


@pytest.mark.parametrize("override", [
    {"message": "   "}, {"message": "长" * 1001}, {"domain": "music"}, {"state_version": -1},
    {"state_version": "0"}, {"request_id": ""}, {"extra": 1},
])
def test_bad_chat(api, helpers, override):
    message = override.pop("message", "换成电影")
    assert helpers.error_code(api.chat(message, **override)) == (422, "INVALID_REQUEST")


@pytest.mark.parametrize("body", [
    {"action": "undo"},
    {"action": "undo", "target_event_id": "e", "item_key": "movie:demo:1"},
    {"action": "watched", "item_key": "movie:demo:1"},
    {"action": "watched", "target_event_id": "e"},
    {"action": "dislike", "item_key": "movie:demo:1", "snapshot_id": "s"},
])
def test_bad_feedback(api, helpers, body):
    assert helpers.error_code(api.post("feedback", {"event_id": "x", "state_version": 0, **body})) == (
        422, "INVALID_REQUEST")


def test_every_error_uses_the_envelope_without_echoing_input(api, helpers):
    malformed = api.http.post("/api/v2/chat", content="{", headers={"content-type": "application/json"})
    assert helpers.error_code(malformed) == (422, "INVALID_REQUEST")
    assert helpers.error_code(api.http.get("/api/v2/nope")) == (404, "NOT_FOUND")
    assert helpers.error_code(api.http.get("/api/v2/chat")) == (405, "METHOD_NOT_ALLOWED")
    assert "私密内容" not in api.chat("私密内容" * 400).text


def test_saving_and_liking_keep_the_item_and_watching_and_skipping_hide_it(movies, helpers):
    for action in ("save", "like"):
        assert helpers.keys(movies.feedback(action, "movie:demo:1")) == ["movie:demo:1", "movie:demo:2"]
    assert helpers.keys(movies.feedback("skip", "movie:demo:1")) == ["movie:demo:2"]
    assert helpers.keys(movies.feedback("watched", "movie:demo:2")) == []


def test_undo_only_affects_a_live_event_once(movies, helpers):
    movies.feedback("watched", "movie:demo:1", event_id="w1")
    assert helpers.keys(movies.undo("w1", event_id="u1")) == ["movie:demo:1", "movie:demo:2"]
    for target in ("w1", "u1"):
        assert helpers.error_code(movies.undo(target)) == (404, "EVENT_NOT_FOUND")
    assert movies.session().json()["state_version"] == 3


def test_undoing_one_of_two_marks_keeps_the_item_hidden(movies, helpers):
    seen = movies.state["snapshot_id"]
    movies.feedback("watched", "movie:demo:1", event_id="a")
    movies.feedback("watched", "movie:demo:1", event_id="b", snapshot_id=seen)
    assert helpers.keys(movies.undo("a")) == ["movie:demo:2"]
    assert helpers.keys(movies.undo("b")) == ["movie:demo:1", "movie:demo:2"]


def test_feedback_backfills_using_the_last_requested_limit(api, helpers):
    api.recommend(MOVIE, limit=1)
    assert helpers.keys(api.feedback("watched", "movie:demo:1")) == ["movie:demo:2"]


def test_skipping_wears_off_but_watching_does_not(movies, helpers, monkeypatch):
    movies.feedback("skip", "movie:demo:1", event_id="s")
    movies.feedback("watched", "movie:demo:2")
    again = {"domain": "movie", "themes": ["心理博弈"]}
    assert helpers.keys(movies.recommend(again)) == []
    tomorrow = session_module.utcnow() + timedelta(hours=25)
    monkeypatch.setattr(session_module, "utcnow", lambda: tomorrow)
    assert helpers.keys(movies.recommend(again)) == ["movie:demo:1"]
    # It is still part of the history and can still be undone.
    assert helpers.keys(movies.undo("s")) == ["movie:demo:1"]


@pytest.mark.parametrize("bad", ["a\x00b", "\ud800"])
def test_text_that_cannot_be_stored_is_rejected_by_every_store(movies, helpers, bad):
    escaped = bad.replace("\x00", "\\u0000").replace("\ud800", "\\ud800")
    for path, body in (
        ("feedback", '"event_id": "%s", "action": "undo", "target_event_id": "x"'),
        ("feedback", '"event_id": "x", "action": "undo", "target_event_id": "%s"'),
        ("chat", '"request_id": "%s", "domain": "movie", "message": "换成动漫", "snapshot_id": null'),
        ("chat", '"request_id": "x", "domain": "movie", "message": "换成动漫", "snapshot_id": "%s"'),
        ("recommend", '"request_id": "x", "limit": 5, "filters": {"domain": "movie", "themes": ["%s"]}'),
    ):
        content = '{"state_version": 1, ' + body % escaped + "}"
        response = movies.http.post("/api/v2/" + path, content=content.encode(),
                                    headers={"content-type": "application/json"})
        assert helpers.error_code(response) == (422, "INVALID_REQUEST"), body


def test_healthz_is_not_part_of_the_contract(api):
    assert api.http.get("/healthz").json() == {"status": "ok"}
    assert "/healthz" not in api.http.get("/openapi.json").json()["paths"]
