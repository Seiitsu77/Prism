"""Replay the public contract through a real, isolated Uvicorn process. No live service URL."""
import json
from pathlib import Path

import httpx
import pytest

from app.load_test import Server

FLOW = json.loads(Path("contracts/flow.json").read_text(encoding="utf-8"))
EMPTY = {"saved_item_keys": [], "liked_item_keys": [], "active_events": []}


@pytest.fixture(scope="module", params=["fake", "domains"])
def api(request):
    settings = {"PRISM_ENGINE": request.param, "PRISM_STORAGE": "memory", "PRISM_CATALOG": "bundled",
                "PRISM_INTENT_MODE": "rules", "PRISM_PERSONALIZATION": "off"}
    with Server("", settings) as server:
        yield server.url + "/api/v2/"


@pytest.mark.parametrize("extended", [False, True])
def test_flow(api, extended):
    params = {"include": "feedback"} if extended else {}
    ids = {}
    with httpx.Client(base_url=api, params=params, trust_env=False) as client:
        start = client.get("session")
        assert start.status_code == 200 and start.json()["state_version"] == 0
        assert client.cookies.get("prism_session")
        for step in FLOW:
            body = dict(step.get("request", {}))
            for key in ("snapshot_id", "target_event_id"):
                if body.get(key):
                    body[key] = ids[body[key]]
            result = client.post(step["path"], json=body) if body else client.get(step["path"])
            assert result.status_code == 200
            expected = dict(step["response"])
            actual = result.json()
            # Only the server-issued IDs may differ. Repeated IDs must keep their original meaning.
            for key in ("snapshot_id", "event_id"):
                if key in expected and (key == "snapshot_id" or key not in body):
                    token = actual[key]
                    assert isinstance(token, str) and token
                    label = expected[key]
                    if label not in ids:
                        assert token not in ids.values()
                        ids[label] = token
                    expected[key] = ids[label]
            if extended:
                events = []
                if expected["state_version"] == 3:
                    events.append({"action": "watched", "event_id": ids["e1"], "item_key": "movie:demo:2",
                                   "title": "弈局尽头", "state_version": 3})
                expected["feedback"] = {**EMPTY, "active_events": events}
            assert actual == expected
            assert result.headers["cache-control"] == "no-store"
            if body:
                replay = client.post(step["path"], json=body)
                assert replay.status_code == 200 and replay.json() == expected

        # A late retry must not roll the session back or re-apply the watched event.
        watched = {**FLOW[2]["request"], "snapshot_id": ids["s2"]}
        retry = client.post("chat", json=watched)
        assert retry.status_code == 200 and retry.json()["event_id"] == ids["e1"]
        assert client.post("chat", json={**watched, "message": "第一个看过了"}).status_code == 409
        assert client.get("session").json() == expected


def test_lookup_is_independent(api):
    with httpx.Client(base_url=api, trust_env=False) as client:
        for keys, status in [([], 422), (["anime:demo:2"], 422), (["movie:wikidata:Q1"] * 51, 422),
                             (["movie:wikidata:Q1"] * 50, 200)]:
            result = client.post("presentations/lookup", json={"item_keys": keys})
            assert result.status_code == status
            assert "set-cookie" not in result.headers
            if status == 200:
                assert result.json() == {"items": []}
                assert result.headers["cache-control"] == "no-store"
