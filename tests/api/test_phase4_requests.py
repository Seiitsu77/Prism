"""What every catalogue answers to the requests that came with phase 4. The names are in tests/integration/postgres."""
import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.schemas import (
    ChatRequest,
    ItemFeedbackRequest,
    RecommendRequest,
    SearchLikeRequest,
    UndoFeedbackRequest,
)
from app.storage import RequestKey

MOVIES = {"domain": "movie", "themes": []}


@pytest.fixture
def bundled():
    """The catalogue that comes with the engine. It has no names in other languages."""
    return TestClient(create_app(Settings(engine="domains")))


def test_without_names_a_language_is_accepted_and_not_confirmed(bundled):
    body = {"request_id": "r", "state_version": 0, "filters": MOVIES, "limit": 10}
    plain = bundled.post("/api/v2/recommend", json=body).json()
    asked = TestClient(bundled.app).post("/api/v2/recommend", json=body | {"locale": "en"}).json()
    assert "display" not in asked and asked["items"] == plain["items"]


def test_without_names_there_is_no_search(bundled, helpers):
    answer = bundled.post("/api/v2/search", json={"query": "x", "domain": "movie", "locale": "en", "limit": 5})
    assert helpers.error_code(answer) == (503, "SERVICE_UNAVAILABLE") and "set-cookie" not in answer.headers
    liked = bundled.post("/api/v2/feedback", json={
        "event_id": "e", "state_version": 0, "action": "like", "item_key": "movie:demo:1", "search_id": "q"})
    assert helpers.error_code(liked) == (404, "SEARCH_NOT_FOUND")


def test_conditions_can_be_explained_by_every_catalogue(bundled):
    listed = bundled.post("/api/v2/recommend", json={
        "request_id": "r", "state_version": 0, "limit": 10,
        "filters": {"domain": "movie", "themes": ["心理博弈"], "max_minutes": 120}}).json()
    answer = bundled.post("/api/v2/explanations", json={
        "snapshot_id": listed["snapshot_id"], "item_key": listed["items"][0]["item_key"]}).json()
    assert (answer["category"], [r["kind"] for r in answer["reasons"]]) == ("filters", ["filters"])
    assert answer["reasons"][0]["evidence"] == [
        {"field": "themes", "values": ["心理博弈"]}, {"field": "max_minutes", "values": [120]}]


@pytest.mark.parametrize("kind, request_, fingerprint", [
    ("request", RecommendRequest(request_id="r", state_version=3, limit=10, filters={"domain": "movie", "themes": ["科幻"]}),
     "71075175d0504588295b50239fb796c3eb4b62886e28d3aac8b752d7fa6dd83c"),
    ("request", ChatRequest(request_id="c", state_version=3, domain="movie", message="换成电影", snapshot_id=None),
     "2239e26cd17b2acf29fd18fda77525aafc1223745371f440836e01f21e8e570a"),
    ("event", ItemFeedbackRequest(event_id="e", state_version=3, action="like", item_key="movie:demo:1", snapshot_id="s"),
     "843cae9d566bf2268c82fae12cdacbdca769af6c43929815ec19c11e3429d54b"),
    ("event", UndoFeedbackRequest(event_id="e", state_version=3, action="undo", target_event_id="x"),
     "2094e6bcc8576c5b72bca3d71c3b89f5dcb41a01d31e43b616ffddfbf8d3bb28"),
])
def test_requests_from_before_an_upgrade_can_still_be_repeated(kind, request_, fingerprint):
    """Stores keep these, so they must not change with a field that nobody has sent."""
    assert RequestKey.of(kind, "i", request_).fingerprint == fingerprint


def test_a_request_with_a_language_or_from_a_search_is_another_one():
    plain = RecommendRequest(request_id="r", state_version=3, limit=10, filters=MOVIES)
    chosen = plain.model_copy(update={"locale": "en"})
    assert RequestKey.of("request", "i", plain) != RequestKey.of("request", "i", chosen)
    ids = {"event_id": "e", "state_version": 3, "action": "like", "item_key": "movie:demo:1"}
    assert RequestKey.of("event", "i", ItemFeedbackRequest(**ids, snapshot_id="s")) != RequestKey.of(
        "event", "i", SearchLikeRequest(**ids, search_id="s"))
