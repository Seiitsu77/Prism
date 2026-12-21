import itertools
from collections import defaultdict

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app

ROOT = "/api/v2/"


class Api:
    """One browser: keeps its own cookies and, by default, sends the state it last saw."""

    def __init__(self, app):
        self.http = TestClient(app)
        self.state = {"state_version": 0, "snapshot_id": None, "filters": {"domain": "anime"}}
        self._ids = itertools.count(1)

    def post(self, path, body):
        response = self.http.post(ROOT + path, json=body)
        if response.status_code == 200:
            self.state = response.json()
        return response

    def session(self):
        return self.http.get(ROOT + "session")

    def chat(self, message, **overrides):
        return self.post("chat", {
            "request_id": f"chat-{next(self._ids)}", "state_version": self.state["state_version"],
            "domain": self.state["filters"]["domain"], "message": message,
            "snapshot_id": self.state["snapshot_id"], **overrides,
        })

    def recommend(self, filters, limit=10, **overrides):
        return self.post("recommend", {
            "request_id": f"rec-{next(self._ids)}", "state_version": self.state["state_version"],
            "filters": filters, "limit": limit, **overrides,
        })

    def feedback(self, action, item_key, **overrides):
        return self.post("feedback", {
            "event_id": f"fb-{next(self._ids)}", "state_version": self.state["state_version"],
            "action": action, "item_key": item_key, "snapshot_id": self.state["snapshot_id"], **overrides,
        })

    def undo(self, target, **overrides):
        return self.post("feedback", {
            "event_id": f"fb-{next(self._ids)}", "state_version": self.state["state_version"],
            "action": "undo", "target_event_id": target, **overrides,
        })


def keys(response):
    return [item["item_key"] for item in response.json()["items"]]


def error_code(response):
    body = response.json()
    assert set(body) == {"error"} and set(body["error"]) == {"code", "message"}
    return response.status_code, body["error"]["code"]


@pytest.fixture
def make_app():
    def build(**overrides):
        return create_app(Settings(), **overrides)
    return build


@pytest.fixture
def sequential_ids():
    """s1, s2, e1 ... as used in contracts/flow.json."""
    counters = defaultdict(lambda: itertools.count(1))
    return lambda kind: f"{kind}{next(counters[kind])}"


@pytest.fixture
def app(make_app):
    return make_app()


@pytest.fixture
def api(app):
    return Api(app)


@pytest.fixture
def movies(api):
    """A session looking at the two synthetic movies."""
    assert api.chat("想看心理博弈类电影，两小时以内").status_code == 200
    return api


@pytest.fixture
def helpers():
    class Helpers:
        Api = Api
        keys = staticmethod(keys)
        error_code = staticmethod(error_code)
    return Helpers
