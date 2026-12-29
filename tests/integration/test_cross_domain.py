"""The Phase 0 promise, end to end over HTTP, against the fake and (once merged) the real engine."""
import itertools

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.engine import load_engine
from app.main import create_app


def _engine(name):
    try:
        return load_engine(name)
    except RuntimeError as exc:
        pytest.skip(str(exc))


@pytest.fixture(params=["fake", "domains"])
def talk(request):
    http = TestClient(create_app(Settings(), engine=_engine(request.param)))
    ids = itertools.count(1)
    state = http.get("/api/v2/session").json()

    def say(message, domain=None):
        nonlocal state
        response = http.post("/api/v2/chat", json={
            "request_id": str(next(ids)), "state_version": state["state_version"], "message": message,
            "domain": domain or state["filters"]["domain"], "snapshot_id": state["snapshot_id"]})
        assert response.status_code == 200, response.text
        state = response.json()
        assert http.get("/api/v2/session").json() == {
            k: v for k, v in state.items() if k not in ("reply", "event_id")}
        return state

    return say


def keys(state):
    return [item["item_key"] for item in state["items"]]


def test_theme_follows_the_user_while_length_limits_stay_behind(talk):
    assert talk("想看心理博弈类动漫，最多12集")["filters"] == {
        "domain": "anime", "themes": ["心理博弈"], "max_episodes": 12}
    movies = talk("换成电影，两小时以内")
    assert movies["filters"] == {"domain": "movie", "themes": ["心理博弈"], "max_minutes": 120}
    assert keys(movies) == ["movie:demo:1", "movie:demo:2"]
    assert keys(talk("第二部看过了")) == ["movie:demo:1"]
    # anime:demo:2 shares its number with the watched movie and must stay visible.
    anime = talk("换成动漫")
    assert keys(anime) == ["anime:demo:2"]
    assert anime["filters"] == {"domain": "anime", "themes": ["心理博弈"]}
    assert keys(talk("换回电影")) == ["movie:demo:1"]
    assert keys(talk("撤销")) == ["movie:demo:1", "movie:demo:2"]


def test_length_of_the_wrong_domain_asks_and_keeps_the_state(talk):
    before = talk("想看心理博弈类动漫，最多12集")
    after = talk("两小时以内")
    assert "集数" in after["reply"] and "event_id" not in after
    assert {**after, "reply": before["reply"]} == before
    assert talk("换成电影，12集以内")["filters"] == before["filters"]


def test_empty_result_names_the_limits_that_can_be_relaxed(talk):
    empty = talk("想看心理博弈类动漫，最多3集")
    # Without the theme there is nothing that short either, so that is not suggested.
    assert empty["items"] == [] and "说“12 集以内”" in empty["reply"] and "不限主题" not in empty["reply"]
    assert keys(talk("12 集以内")) == ["anime:demo:2"]


def test_page_domain_applies_when_the_user_switched_without_a_request(talk):
    talk("想看心理博弈类动漫，最多12集")
    assert talk("两小时以内", domain="movie")["filters"] == {
        "domain": "movie", "themes": ["心理博弈"], "max_minutes": 120}


def test_pointing_at_this_one_needs_a_single_candidate(talk):
    talk("想看心理博弈类电影")
    question = talk("这部看过了")
    assert "event_id" not in question and len(question["items"]) == 2
    talk("第一个看过了")
    assert "event_id" in talk("这部看过了")


def test_feedback_describing_another_domain_is_not_applied(talk):
    before = talk("想看心理博弈类电影")
    assert talk("第二部动漫看过了")["state_version"] == before["state_version"]


def test_undo_without_feedback_asks(talk):
    assert talk("撤销")["state_version"] == 0
