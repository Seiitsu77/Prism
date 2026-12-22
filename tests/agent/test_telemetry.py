"""One line per recommendation request, with numbers and versions only."""
import json
import logging

import pytest
from fastapi.testclient import TestClient

from app import telemetry
from app.config import Settings
from app.errors import StaleState, StorageUnavailable
from app.main import create_app

FILTERS = {"domain": "movie", "themes": ["私密主题"]}


@pytest.fixture
def lines(caplog):
    caplog.set_level(logging.INFO)

    def read():
        found = [json.loads(r.getMessage()) for r in caplog.records if r.name == "prism.metrics"]
        caplog.clear()
        return found
    return read


@pytest.fixture
def post():
    http = TestClient(create_app(Settings(engine="domains")), raise_server_exceptions=False)
    ids = iter(range(100))

    def send(path, version=0, **body):
        return http.post(f"/api/v2/{path}", json={"state_version": version, "request_id": f"r{next(ids)}", **body})
    send.http = http
    return send


def test_a_recommendation_is_measured(lines, post):
    before = telemetry.totals()
    assert post("recommend", filters={"domain": "movie", "themes": []}, limit=10).status_code == 200
    [line] = lines()
    assert {k: line[k] for k in ("event", "route", "outcome", "domain", "engine", "model_version", "catalog_revision",
                                 "config_revision", "returned", "empty")} == {
        "event": "recommendation", "route": "/api/v2/recommend", "outcome": "OK", "domain": "movie",
        "engine": "domains", "model_version": "prism-prior-2.1.1", "catalog_revision": None,
        "config_revision": "skip_ttl_seconds=86400", "returned": 2, "empty": False}
    assert 0 < line["engine_ms"] <= line["total_ms"]
    assert line["totals"]["recommendations"] == before["recommendations"] + 1


def test_empty_lists_and_failures_are_counted_apart(lines, post):
    before = telemetry.totals()
    post("recommend", filters=FILTERS, limit=10)
    [empty] = lines()
    assert (empty["returned"], empty["empty"], empty["outcome"]) == (0, True, "OK")

    def broken(**_):
        raise RuntimeError("secret detail")
    http = TestClient(create_app(Settings(), engine=broken))
    assert http.post("/api/v2/recommend", json={
        "state_version": 0, "request_id": "r", "filters": FILTERS, "limit": 1}).status_code == 503
    [failed] = lines()
    assert (failed["outcome"], failed["empty"], failed["engine"]) == ("SERVICE_UNAVAILABLE", False, "injected")
    assert "returned" not in failed
    after = failed["totals"]
    assert [after[k] - before[k] for k in ("recommendations", "empty", "failed")] == [2, 1, 1]
    assert after["empty_rate"] == pytest.approx(after["empty"] / (after["recommendations"] - after["failed"]), abs=1e-4)


def test_only_requests_that_rank_write_a_line(lines, post):
    body = {"request_id": "same", "filters": {"domain": "anime", "themes": []}, "limit": 10}
    post("recommend", **body)
    lines()
    post("recommend", **body)  # A replay.
    post("recommend", filters=FILTERS, limit=10)  # A stale version.
    post("chat", version=1, domain="anime", message="你好", snapshot_id=None)  # A question back.
    post.http.get("/api/v2/session")
    assert lines() == []


def test_nothing_personal_is_recorded(lines, post, caplog):
    post("chat", domain="movie", message="想看心理博弈类电影，两小时以内", snapshot_id=None)
    state = post.http.get("/api/v2/session").json()
    post.http.post("/api/v2/feedback", json={
        "event_id": "my-event", "state_version": 1, "action": "watched", "item_key": "movie:demo:2",
        "snapshot_id": state["snapshot_id"]})
    post("recommend", version=2, filters=FILTERS, limit=10)
    everything = caplog.text
    assert [line["route"].rpartition("/")[2] for line in lines()] == ["chat", "feedback", "recommend"]
    for private in ("心理", "想看", "私密", "两小时", "movie:demo", "弈局", "倒数", "my-event", state["snapshot_id"],
                    post.http.cookies["prism_session"], "\\u"):
        assert private not in everything


def test_numbers_outside_a_request_go_nowhere():
    telemetry.note(returned=1)
    with telemetry.timed("engine_ms"):
        pass


def test_a_client_that_is_too_late_is_not_our_failure(lines):
    """Somebody else's write came first, after the list was already computed."""
    before = telemetry.totals()
    with pytest.raises(StaleState), telemetry.request("/api/v2/recommend"):
        telemetry.note(domain="movie", returned=0)
        raise StaleState()
    [line] = lines()
    assert (line["outcome"], line["totals"]["failed"]) == ("STALE_STATE", before["failed"])


def test_an_outage_is_counted_and_logged_without_its_details(caplog):
    from sqlalchemy.exc import OperationalError

    from app.db.connection import available
    before = telemetry.totals()
    with pytest.raises(StorageUnavailable), available():
        raise OperationalError("SELECT 'watched'", {"key": "movie:demo:1"}, TimeoutError("while reading movie:demo:1"))
    assert telemetry.totals()["database_failures"] == before["database_failures"] + 1
    assert "TimeoutError" in caplog.text
    assert "watched" not in caplog.text and "movie:demo" not in caplog.text
