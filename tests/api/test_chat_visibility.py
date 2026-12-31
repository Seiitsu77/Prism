"""A proposal that is not part of the application: app/visibility.py. What becomes of it when sources end is in
tests/integration/postgres/test_pg_chat_visibility.py."""
import pytest

from app.visibility import MOST, PATH, add_to


@pytest.fixture
def page(make_app, helpers):
    """A conversation with a list, a button and four replies."""
    api = helpers.Api(add_to(make_app()))
    for number, message in enumerate(("想看心理博弈类电影，两小时以内", "第一部多长", "收藏第一部", "你好"), 1):
        assert api.chat(message, request_id=f"turn-{number}", domain="movie").status_code == 200
    first = api.recommend(api.state["filters"], request_id="a-list").json()["items"][0]
    assert api.feedback("save", first["item_key"], event_id="a-button").status_code == 200
    return api


TURNS = ["turn-1", "turn-2", "turn-3", "turn-4"]


def ask(api, *turns):
    return api.http.post(PATH, json={"request_ids": turns})


def test_the_application_does_not_have_it(api, helpers):
    assert helpers.error_code(ask(api, "turn-1")) == (404, "NOT_FOUND")
    assert PATH not in api.http.get("/openapi.json").json()["paths"]


def test_replies_come_back_in_the_order_of_the_request(page):
    before = page.session().json()
    asked = ask(page, "turn-3", "made-up", "a-list", "turn-1", "a-button", "turn-4", "turn-2")
    assert asked.status_code == 200 and asked.json() == {"visible_request_ids": ["turn-3", "turn-1", "turn-4", "turn-2"]}
    assert asked.headers["cache-control"] == "no-store" and "set-cookie" not in asked.headers
    assert page.session().json() == before and page.chat("你好", domain="movie").status_code == 200


def test_a_button_may_have_the_id_of_a_message(page):
    """Each kind has ids of its own, and only messages are asked about."""
    first = page.session().json()["items"][0]["item_key"]
    page.chat("你好", domain="movie", request_id="a-button")
    assert page.feedback("save", first, event_id="turn-4").status_code == 200
    assert ask(page, "turn-4", "a-button").json() == {"visible_request_ids": ["turn-4", "a-button"]}


def test_nobody_learns_about_the_session_of_somebody_else(page, helpers):
    other = helpers.Api(page.http.app)
    for token in (None, "made-up"):
        if token:
            other.http.cookies.set("prism_session", token, path="/api/v2")
        asked = ask(other, *TURNS)
        assert asked.status_code == 200 and asked.json() == {"visible_request_ids": []} and "set-cookie" not in asked.headers


@pytest.mark.parametrize("raw", [
    '{"request_ids": []}', '{"request_ids": ["secret", "secret"]}', '{"request_ids": ["secret", " secret "]}', '{"request_ids": "secret"}',
    '{"request_ids": [""]}', '{"request_ids": [1]}', '{"request_ids": ["a\\u0000secret"]}', '{"request_ids": ["\\ud800secret"]}',
    '{"request_ids": ["secret"], "token": "secret"}', '["secret"]', '{"request_ids": ["' + "secret" * 22 + '"]}',
    '{"request_ids": [' + ", ".join(f'"secret-{n}"' for n in range(MOST + 1)) + ']}', 'secret', ''], ids=range(14))
def test_what_is_no_such_request_is_refused_as_everywhere(page, helpers, raw):
    refused = page.http.post(PATH, content=raw, headers={"content-type": "application/json"})
    assert helpers.error_code(refused) == (422, "INVALID_REQUEST") and "secret" not in refused.text


def test_fifty_at_once(page):
    asked = ask(page, *(f"none-{number}" for number in range(MOST - 1)), "turn-4")
    assert asked.json() == {"visible_request_ids": ["turn-4"]}


def test_it_takes_a_post(page, helpers):
    assert helpers.error_code(page.http.get(PATH)) == (405, "METHOD_NOT_ALLOWED")
