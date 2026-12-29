"""Set PRISM_TEST_STORAGE=postgres to run every test here against PostgreSQL instead of memory.

PRISM_TEST_CATALOG=postgres does the same for the catalogue: the three example works are imported,
approved and served from the database. Both can be combined, and need PRISM_TEST_DATABASE_URL.
With that catalogue, PRISM_TEST_PERSONALIZATION=labels turns on personalisation as well.

`structured` and `structured_mmr` do not know quality values, which put the example films in order. So
there the first one gets a year, which the cold start prefers to none, and its score is its place.

PRISM_TEST_INTENT_MODE=hybrid reads messages with the hybrid parser and a model that never answers. Whatever
people say here in plain words has to work without it. With `llm_first` every message goes to a stand-in for a model
that reads plain words correctly, and what it reads has to come through the checks.
"""
import itertools
import json
import os
from collections import defaultdict

import pytest
from fastapi.testclient import TestClient

from app.agent.asking import WithQuestions
from app.config import Settings
from app.main import create_app
from app.storage import InMemorySessionStore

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


STORAGE, CATALOG = os.environ.get("PRISM_TEST_STORAGE", "memory"), os.environ.get("PRISM_TEST_CATALOG", "bundled")
PERSONALIZATION = os.environ.get("PRISM_TEST_PERSONALIZATION", "off")
UNRATED = PERSONALIZATION.startswith("structured")
INTENT_MODE = os.environ.get("PRISM_TEST_INTENT_MODE", "rules")


class _Words:
    """Any answer in words. contracts/README.md asks for a `reply`, and what it says in flow.json is an example."""

    def __eq__(self, other):
        return isinstance(other, str) and bool(other.strip())

    def __repr__(self):
        return "<any words>"


def contract(response):
    """What contracts/flow.json expects. The words and the scores of films are an example there, and all else is not."""
    if "reply" in response:
        response = {**response, "reply": _Words()}
    if not UNRATED or response["filters"]["domain"] != "movie":
        return response
    return {**response, "items": [{**item, "score": 1 / place} for place, item in enumerate(response["items"], 1)]}


class NoModel:
    def propose(self, message):
        from app.agent.local_model import Unavailable
        raise Unavailable("unreachable")


@pytest.fixture(scope="session")
def database():
    if "postgres" not in (STORAGE, CATALOG):
        yield None
        return
    from app.db import make_engine
    from app.db.__main__ import seed
    from app.db.testing import temporary_database
    with temporary_database(os.environ["PRISM_TEST_DATABASE_URL"]) as url:
        engine = make_engine(url)
        seed(engine)
        if UNRATED:
            from app.catalog.importer import import_records
            import_records(engine, [json.dumps({
                "schema_version": 1, "item_key": "movie:demo:1", "title": "倒数第七步", "themes": ["心理博弈"],
                "quality_prior": 0.9, "minutes": 100, "release_year": 2001,
                "provenance": {"dataset": "synthetic", "snapshot": "contracts/flow.json"}})], strict=True, approve="test")
        yield engine
        engine.dispose()


@pytest.fixture
def store(database):
    if STORAGE == "memory":
        return InMemorySessionStore()
    from app.storage.postgres import PostgreSQLSessionStore
    return PostgreSQLSessionStore(database)


@pytest.fixture
def make_app(store, database):
    settings, apps = Settings(), []
    if CATALOG == "postgres":
        settings = Settings(engine="domains", catalog="postgres",
                            personalization=PERSONALIZATION,
                            database_url=database.url.render_as_string(hide_password=False))

    def build(**overrides):
        if INTENT_MODE == "hybrid":
            from app.agent.hybrid import HybridIntentParser
            overrides.setdefault("parser", WithQuestions(HybridIntentParser(NoModel())))
        if INTENT_MODE == "llm_first":
            from app.agent.llm_first import LlmFirstIntentParser
            from tests.agent.scripted import Scripted, agrees
            overrides.setdefault("parser", WithQuestions(LlmFirstIntentParser(Scripted(agrees))))
        apps.append(create_app(settings, store=store, **overrides))
        return apps[-1]

    yield build
    for app in apps:
        if app.state.database is not None:
            app.state.database.dispose()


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
        contract = staticmethod(contract)
    return Helpers
