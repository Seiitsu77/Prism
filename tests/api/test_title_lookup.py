"""POST /presentations/lookup, as far as it is the same with every catalogue. test_pg_titles.py has the names."""
import pytest

PATH = "/api/v2/presentations/lookup"
KEY = "movie:wikidata:Q900001"


@pytest.fixture
def lookup(api):
    return lambda body: api.http.post(PATH, json=body)


def test_films_without_names_are_left_out(lookup):
    response = lookup({"item_keys": [KEY, "movie:wikidata:Q900002"]})
    assert (response.status_code, response.json()) == (200, {"items": []})
    assert response.headers["cache-control"] == "no-store"


@pytest.mark.parametrize("count, status", [(0, 422), (1, 200), (50, 200), (51, 422)])
def test_one_to_fifty_films(lookup, helpers, count, status):
    response = lookup({"item_keys": [f"movie:wikidata:Q{n + 1}" for n in range(count)]})
    assert response.status_code == status
    if status == 422:
        assert helpers.error_code(response) == (422, "INVALID_REQUEST")


def test_repeated_films_count_too(lookup):
    assert lookup({"item_keys": [KEY] * 50}).status_code == 200
    assert lookup({"item_keys": [KEY] * 51}).status_code == 422


@pytest.mark.parametrize("key", [
    "anime:wikidata:Q1", "movie:demo:1", "movie:tmdb:603", "movie:wikidata:603", "movie:wikidata:Q0", "movie:wikidata:q1",
    " movie:wikidata:Q1", "movie:wikidata:Q1\n", "movie:wikidata:Q1' OR 'a'='a", "movie:wikidata:Q" + "1" * 113, "", None,
    1, [KEY]])
def test_one_wrong_key_makes_the_request_wrong(lookup, helpers, key):
    response = lookup({"item_keys": [KEY, key]})
    assert helpers.error_code(response) == (422, "INVALID_REQUEST")
    # It says which one, and does not repeat it.
    assert response.json()["error"]["message"] == "参数不合法：item_keys.1"


def test_the_longest_key(lookup):
    assert lookup({"item_keys": ["movie:wikidata:Q" + "1" * 112]}).status_code == 200


@pytest.mark.parametrize("body", [
    {}, [], None, {"item_keys": None}, {"item_keys": KEY}, {"item_keys": {KEY: 1}}, {"item_keys": [KEY], "locale": "en"},
    {"item_keys": [KEY], "session_id": "1"}])
def test_other_wrong_requests(lookup, helpers, body):
    assert helpers.error_code(lookup(body)) == (422, "INVALID_REQUEST")


def test_only_as_a_post(api, helpers):
    assert helpers.error_code(api.http.get(PATH)) == (405, "METHOD_NOT_ALLOWED")


def test_it_does_not_change_a_session(movies):
    before = movies.http.get("/api/v2/session?include=feedback").json()
    for _ in range(3):
        assert "set-cookie" not in movies.http.post(PATH, json={"item_keys": [KEY]}).headers
    assert movies.http.get("/api/v2/session?include=feedback").json() == before
    # The version is still the one that the page knows, so the next click is not refused.
    assert movies.feedback("like", movies.state["items"][0]["item_key"]).status_code == 200


def test_a_first_visitor_gets_no_cookie(make_app, helpers):
    http = helpers.Api(make_app()).http
    http.post(PATH, json={"item_keys": [KEY]})
    assert not http.cookies
