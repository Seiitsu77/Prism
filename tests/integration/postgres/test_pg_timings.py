"""The log tells apart where a request waited: for a connection, for the database, or for its commit."""
import json
import logging
import os
import time

import psycopg
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import event, text

from app import surroundings
from app.db import make_engine

BODY = {"filters": {"domain": "movie", "themes": []}, "limit": 10}
WAITS = ("pool_ms", "db_ms", "commit_ms")


@pytest.fixture
def ask(boot, caplog):
    """The line of a second request, after `prepare` got the engine. The first one opens the connection."""
    caplog.set_level(logging.INFO, "prism.metrics")

    def run(prepare=lambda engine: None):
        app = boot()
        with TestClient(app) as http:
            version = http.post("/api/v2/recommend", json=BODY | {"request_id": "a", "state_version": 0}).json()
            prepare(app.state.database)
            sent = BODY | {"request_id": "b", "state_version": version["state_version"]}
            assert http.post("/api/v2/recommend", json=sent).status_code == 200
        return json.loads([r for r in caplog.records if r.name == "prism.metrics"][-1].getMessage())
    return run


def test_every_wait_is_in_the_line_and_part_of_the_total(ask):
    line = ask()
    assert all(line[name] > 0 for name in WAITS) and sum(line[name] for name in WAITS) < line["total_ms"]
    # Windows counts computing in steps of 16 ms.
    assert line["pid"] == os.getpid() and 0 <= line["cpu_ms"] < line["total_ms"] + 20


def slow_pool(engine, _):
    event.listen(engine, "checkout", lambda *_: time.sleep(0.1))


def slow_ping(engine, monkeypatch):
    ping = engine.dialect.do_ping
    monkeypatch.setattr(engine.dialect, "do_ping", lambda connection: time.sleep(0.1) or ping(connection))


def slow_database(engine, _):
    event.listen(engine, "before_cursor_execute", lambda *_: time.sleep(0.1))


def slow_commit(_, monkeypatch):
    commit = psycopg.Connection.commit
    monkeypatch.setattr(psycopg.Connection, "commit", lambda self: time.sleep(0.1) or commit(self))


@pytest.mark.parametrize("slow, where", [
    (slow_pool, "pool_ms"), (slow_ping, "pool_ms"), (slow_database, "db_ms"), (slow_commit, "commit_ms")])
def test_a_delay_shows_up_where_it_happened_and_nowhere_else(ask, monkeypatch, slow, where):
    line = ask(lambda engine: slow(engine, monkeypatch))
    assert line[where] >= 95 and all(line[name] < line[where] / 2 for name in WAITS if name != where), line


def test_the_surroundings_of_a_measurement(server):
    from app.db.testing import temporary_database
    with temporary_database(server) as url:
        engine = make_engine(url)
        count = text("SELECT count(*) FROM pg_class WHERE relname = 'measured_writes'")
        found = surroundings.describe(engine)
        with engine.connect() as db:
            assert db.scalar(count) == 0
        engine.dispose()
    assert found["database"].keys() == {"server_version", "fsync", "synchronous_commit", "shared_buffers",
                                        "max_connections", "question_ms", "write_ms", "slowest_write_ms"}
    assert found["processors"] >= 1 and 0 < found["database"]["write_ms"] <= found["database"]["slowest_write_ms"]
    # It may be published, so it says nothing about where it was.
    here = {os.environ.get(name) for name in ("USERNAME", "USER", "COMPUTERNAME", "HOSTNAME")} - {None}
    assert not any(name in json.dumps(found) for name in here)
