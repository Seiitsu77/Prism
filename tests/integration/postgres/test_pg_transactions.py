"""Several processes writing at once, and failures in the middle of a write."""
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import pytest
from sqlalchemy import event as sa_event

from app.agent.hybrid import HybridIntentParser
from app.agent.rules import RuleIntentParser
from app.engine.fake import FakeEngine
from tests.agent.fake_ollama import FakeOllama, proposal


def race(jobs):
    barrier = threading.Barrier(len(jobs))

    def go(job):
        barrier.wait(timeout=10)
        return job()

    with ThreadPoolExecutor(len(jobs)) as pool:
        return [f.result(timeout=30) for f in [pool.submit(go, job) for job in jobs]]


@pytest.fixture
def two_processes(boot, browser):
    """The same visitor on two servers whose engine is slow enough for all requests to overlap."""
    fake = FakeEngine()

    def slow(**kwargs):
        time.sleep(0.1)
        return fake(**kwargs)

    first = browser(boot(engine=slow))
    first.chat("想看心理博弈类电影")
    return first, browser(boot(engine=slow), first)


def tap(api, event_id, item_key="movie:demo:1"):
    return api.http.post("/api/v2/feedback", json={
        "event_id": event_id, "state_version": 1, "action": "watched", "item_key": item_key,
        "snapshot_id": api.state["snapshot_id"]})


def counts(sql, session):
    return {table: sql(f"SELECT count(*) FROM {table} WHERE session_id = :s", s=session)[0][0] for table in (
        "recommendation_snapshots", "snapshot_items", "interaction_events", "idempotency_records")}


def test_one_of_several_writes_to_the_same_version_wins(two_processes, sql, session_id):
    jobs = [lambda i=i: tap(two_processes[i % 2], f"tap{i}") for i in range(8)]
    responses = race(jobs)
    assert sorted(r.status_code for r in responses) == [200] + [409] * 7
    assert {r.json()["error"]["code"] for r in responses if r.status_code == 409} == {"STALE_STATE"}
    assert two_processes[0].session().json()["state_version"] == 2
    stored = counts(sql, session_id(two_processes[0]))
    assert (stored["interaction_events"], stored["recommendation_snapshots"], stored["idempotency_records"]) == (
        1, 2, 2)


def test_copies_of_one_request_apply_once_and_get_the_same_answer(two_processes, sql, session_id):
    responses = race([lambda i=i: tap(two_processes[i % 2], "tap") for i in range(8)])
    assert {r.status_code for r in responses} == {200}
    assert len({r.content for r in responses}) == 1
    assert counts(sql, session_id(two_processes[0]))["interaction_events"] == 1


@pytest.mark.parametrize("second, status", [("tap", 200), ("other", 409)])
def test_a_write_waits_for_the_one_before_it(boot, browser, sql, second, status):
    """Stops the first write just before it commits, so the overlap does not depend on timing."""
    app = boot()
    first = browser(app)
    first.chat("想看心理博弈类电影")
    late = browser(boot(), first)
    pool, waiting = ThreadPoolExecutor(1), []

    def overlap(connection, cursor, statement, *_):
        if waiting or not statement.startswith("INSERT INTO idempotency_records "):
            return
        waiting.append(pool.submit(tap, late, second))
        deadline = time.monotonic() + 5
        while not sql("SELECT FROM pg_locks WHERE NOT granted"):
            assert time.monotonic() < deadline and not waiting[0].done(), "the second write did not wait"
            time.sleep(0.01)

    sa_event.listen(app.state.database, "before_cursor_execute", overlap)
    winner, other = tap(first, "tap"), waiting[0].result(timeout=10)
    pool.shutdown()
    assert (winner.status_code, other.status_code) == (200, status)
    assert first.session().json()["state_version"] == 2
    if status == 200:
        assert other.content == winner.content


def test_a_copy_stored_between_two_reads_of_another_is_recognised(boot, browser):
    """Stores the first copy right after the second one has looked for it and found nothing."""
    app = boot()
    late = browser(app)
    late.chat("想看心理博弈类电影")
    first, stored = browser(boot(), late), []

    def overlap(connection, cursor, statement, *_):
        if not stored and "FROM idempotency_records" in statement:
            stored.append(None)
            stored[0] = tap(first, "tap")

    sa_event.listen(app.state.database, "after_cursor_execute", overlap)
    answer = tap(late, "tap")
    assert (stored[0].status_code, answer.status_code) == (200, 200), answer.text
    assert answer.content == stored[0].content
    assert late.session().json()["state_version"] == 2


def test_no_transaction_stays_open_while_the_model_thinks(boot, browser, sql):
    observed = []

    class Watching(RuleIntentParser):
        def parse(self, message, context):
            observed.append((app.state.database.pool.checkedout(), sql(
                "SELECT count(*) FROM pg_stat_activity WHERE datname = current_database() "
                "AND backend_type = 'client backend' "  # An automatic vacuum is none of ours.
                "AND pid <> pg_backend_pid() AND (state <> 'idle' OR xact_start IS NOT NULL)")[0][0]))
            return super().parse(message, context)

    app = boot(parser=Watching())
    api = browser(app)
    api.chat("想看心理博弈类电影")
    api.chat("第一部看过了")
    assert observed == [(0, 0), (0, 0)]


def test_a_slow_answer_loses_to_a_newer_write_and_can_be_retried(boot, browser, helpers):
    class Overtaken(RuleIntentParser):
        meanwhile = None

        def parse(self, message, context):
            if job := self.meanwhile:
                self.meanwhile = None
                assert job().status_code == 200
            return super().parse(message, context)

    parser = Overtaken()
    slow = browser(boot(parser=parser))
    slow.chat("想看心理博弈类电影")
    fast = browser(boot(), slow)
    parser.meanwhile = lambda: fast.feedback("save", "movie:demo:1")
    # Even a reply that changes nothing is refused, because it was made up for an older state.
    assert helpers.error_code(slow.chat("第九个看过了", request_id="r")) == (409, "STALE_STATE")
    slow.state = slow.session().json()
    assert slow.state["state_version"] == 2
    assert slow.chat("第二个看过了", request_id="r").json()["state_version"] == 3


@pytest.mark.parametrize("table", ["recommendation_snapshots", "snapshot_items", "interaction_events",
                                   "idempotency_records"])
@pytest.mark.parametrize("failure", ["error", "lost connection"])
def test_a_failure_at_any_step_leaves_nothing_behind(boot, browser, sql, session_id, helpers, table, failure):
    app = boot()
    api = browser(app)
    api.chat("想看心理博弈类电影")
    before, stored = api.session().json(), counts(sql, session_id(api))
    armed = True

    def sabotage(connection, cursor, statement, *_):
        nonlocal armed
        if armed and statement.startswith(f"INSERT INTO {table} "):
            armed = False
            if failure == "error":
                raise ZeroDivisionError
            sql("SELECT pg_terminate_backend(:pid)", pid=connection.connection.driver_connection.info.backend_pid)
            time.sleep(0.05)

    sa_event.listen(app.state.database, "before_cursor_execute", sabotage)
    if failure == "error":
        with pytest.raises(ZeroDivisionError):
            api.feedback("watched", "movie:demo:1", event_id="e")
    else:
        assert helpers.error_code(api.feedback("watched", "movie:demo:1", event_id="e")) == (
            503, "SERVICE_UNAVAILABLE")
    assert not armed
    assert api.session().json() == before and counts(sql, session_id(api)) == stored
    # The failed id was not used up.
    assert helpers.keys(api.feedback("watched", "movie:demo:1", event_id="e")) == ["movie:demo:2"]


def test_a_new_visitor_whose_request_fails_leaves_no_session(boot, browser, sql, helpers):
    before = sql("SELECT count(*) FROM sessions")
    api = browser(boot())
    assert helpers.error_code(api.chat("换成电影", state_version=5)) == (409, "STALE_STATE")
    assert helpers.error_code(api.feedback("save", "movie:demo:1", snapshot_id="s")) == (404, "SNAPSHOT_NOT_FOUND")
    assert sql("SELECT count(*) FROM sessions") == before


def test_no_transaction_stays_open_while_ollama_answers(boot, browser, sql, helpers):
    """The same with the hybrid parser, seen from the other end of the line, and a write that overtakes it."""
    ollama, observed = FakeOllama(), []
    ollama.says(proposal([("心理博弈", "烧脑")]))
    ready = ollama.replies["/api/chat"]

    def look(_):
        observed.append((app.state.database.pool.checkedout(), sql(
            "SELECT count(*) FROM pg_stat_activity WHERE datname = current_database() "
            "AND backend_type = 'client backend' "  # An automatic vacuum is none of ours.
            "AND pid <> pg_backend_pid() AND (state <> 'idle' OR xact_start IS NOT NULL)")[0][0]))
        if len(observed) == 2:
            assert fast.feedback("save", "movie:demo:1").status_code == 200
        return ready

    ollama.replies["/api/chat"] = look
    try:
        app = boot(parser=HybridIntentParser(ollama.model()))
        slow = browser(app)
        assert slow.chat("来部烧脑的电影").json()["state_version"] == 1
        fast = browser(boot(), slow)
        assert helpers.error_code(slow.chat("来点烧脑的")) == (409, "STALE_STATE")
        assert observed == [(0, 0), (0, 0)]
        assert slow.session().json()["state_version"] == 2
    finally:
        ollama.close()
