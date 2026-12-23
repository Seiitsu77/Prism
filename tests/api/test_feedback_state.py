"""include=feedback, as accepted in docs/agent/contract-proposal-feedback.md."""
import json
from pathlib import Path

import pytest

from app.schemas import FeedbackState

FLOW = json.loads((Path(__file__).parents[2] / "contracts/flow.json").read_text(encoding="utf-8"))
ROOT = "/api/v2/"
EMPTY = {"saved_item_keys": [], "liked_item_keys": [], "active_events": []}


def feedback(api):
    state = api.http.get(ROOT + "session?include=feedback").json()["feedback"]
    FeedbackState.model_validate(state)  # The documented schema and the wire format stay in step.
    return state


def actions(state):
    return [(e["action"], e["item_key"]) for e in state["active_events"]]


# 1. Nothing changes for clients that do not ask.

@pytest.mark.parametrize("query, extra", [
    ("", False), ("?include=", False), ("?include=messages", False), ("?include=feedback", True),
    ("?include=messages&include=feedback", True),
])
def test_the_field_is_opt_in_and_the_rest_of_the_contract_flow_is_identical(
        make_app, sequential_ids, helpers, query, extra):
    http = helpers.Api(make_app(new_id=sequential_ids)).http
    for step in FLOW:
        url = ROOT + step["path"] + query
        body = (http.post(url, json=step["request"]) if "request" in step else http.get(url)).json()
        assert ("feedback" in body) is extra
        body.pop("feedback", None)
        assert body == helpers.contract(step["response"])


def test_a_new_session_has_empty_lists(api):
    assert feedback(api) == EMPTY


def test_errors_do_not_carry_feedback(movies):
    response = movies.http.post(ROOT + "feedback?include=feedback", json={
        "event_id": "x", "state_version": 9, "action": "undo", "target_event_id": "y"})
    assert response.status_code == 409 and set(response.json()) == {"error"}


# 2. Feedback given in conversation is visible at once and after a refresh.

def test_saving_by_chat_tells_the_client_which_item_it_was(movies):
    response = movies.http.post(ROOT + "chat?include=feedback", json={
        "request_id": "r", "state_version": 1, "domain": "movie", "message": "第一部收藏一下",
        "snapshot_id": movies.state["snapshot_id"]}).json()
    assert response["feedback"] == {
        "saved_item_keys": ["movie:demo:1"], "liked_item_keys": [],
        "active_events": [{"event_id": response["event_id"], "action": "save", "item_key": "movie:demo:1",
                           "title": "倒数第七步", "state_version": response["state_version"]}],
    }
    assert feedback(movies) == response["feedback"]


def test_a_watched_item_keeps_its_title_after_leaving_the_list(movies, helpers):
    movies.feedback("watched", "movie:demo:2", event_id="w")
    assert helpers.keys(movies.session()) == ["movie:demo:1"]
    assert feedback(movies)["active_events"] == [
        {"event_id": "w", "action": "watched", "item_key": "movie:demo:2", "title": "弈局尽头", "state_version": 2}]


# 3. Undo removes the target, and is not offered as something to undo.

def test_undoing_by_chat_clears_the_highlight(movies):
    movies.feedback("save", "movie:demo:1", event_id="s")
    movies.feedback("like", "movie:demo:2", event_id="l")
    undo = movies.chat("撤销").json()["event_id"]
    state = feedback(movies)
    assert (state["saved_item_keys"], state["liked_item_keys"]) == (["movie:demo:1"], [])
    assert [e["event_id"] for e in state["active_events"]] == ["s"]
    assert undo not in {e["event_id"] for e in state["active_events"]}


def test_chat_undo_takes_the_last_listed_event(movies):
    movies.feedback("save", "movie:demo:1")
    movies.feedback("like", "movie:demo:1")
    movies.feedback("skip", "movie:demo:2")
    while listed := feedback(movies)["active_events"]:
        movies.chat("撤销")
        assert feedback(movies)["active_events"] == listed[:-1]


def test_an_item_saved_twice_is_listed_once_until_both_are_undone(movies):
    movies.feedback("save", "movie:demo:1", event_id="a")
    movies.feedback("save", "movie:demo:1", event_id="b")
    assert feedback(movies)["saved_item_keys"] == ["movie:demo:1"]
    movies.undo("a")
    assert feedback(movies)["saved_item_keys"] == ["movie:demo:1"]
    movies.undo("b")
    assert feedback(movies) == EMPTY


# 4. Every domain is included, whichever page is open.

def test_feedback_from_the_other_domain_stays_listed(movies):
    movies.feedback("save", "movie:demo:2")
    movies.chat("换成动漫")
    movies.feedback("save", "anime:demo:2")
    movies.recommend({"domain": "movie", "themes": []})
    assert feedback(movies)["saved_item_keys"] == ["movie:demo:2", "anime:demo:2"]


# 5. Replays return the original feedback. Sessions never see each other's.

def test_a_retry_returns_the_feedback_of_the_first_answer(movies):
    body = {"event_id": "s", "state_version": 1, "action": "save", "item_key": "movie:demo:1",
            "snapshot_id": movies.state["snapshot_id"]}
    first = movies.http.post(ROOT + "feedback?include=feedback", json=body).json()
    movies.state = first
    movies.feedback("like", "movie:demo:2")
    assert movies.http.post(ROOT + "feedback?include=feedback", json=body).json() == first
    assert "feedback" not in movies.http.post(ROOT + "feedback", json=body).json()


def test_only_the_retry_may_ask_for_feedback(movies):
    body = {"event_id": "s", "state_version": 1, "action": "save", "item_key": "movie:demo:1",
            "snapshot_id": movies.state["snapshot_id"]}
    movies.state = movies.http.post(ROOT + "feedback", json=body).json()
    movies.undo("s")
    retry = movies.http.post(ROOT + "feedback?include=feedback", json=body)
    assert retry.status_code == 200
    assert actions(retry.json()["feedback"]) == [("save", "movie:demo:1")]
    assert feedback(movies) == EMPTY


def test_other_sessions_see_nothing(movies, helpers):
    movies.feedback("save", "movie:demo:1")
    assert feedback(helpers.Api(movies.http.app)) == EMPTY


# 6. Questions leave it untouched: tests/api/test_non_actions.py compares this field for every message.
