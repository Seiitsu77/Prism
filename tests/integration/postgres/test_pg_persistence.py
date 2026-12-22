"""What must survive a restart, and what must never be stored."""
import pytest
from fastapi.testclient import TestClient

ROOT = "/api/v2/"


def feedback(api):
    return api.http.get(ROOT + "session?include=feedback").json()


def test_everything_the_user_sees_survives_a_restart(movies, boot, browser):
    movies.feedback("save", "movie:demo:1", event_id="s")
    movies.chat("第二部看过了")
    before = feedback(movies)
    assert before["feedback"]["saved_item_keys"] == ["movie:demo:1"]

    later = browser(boot(), movies)
    assert feedback(later) == before
    assert "set-cookie" not in later.session().headers
    # The conversation goes on where it stopped: same themes, same hidden items.
    assert later.chat("换成动漫").json()["filters"] == {"domain": "anime", "themes": ["心理博弈"]}
    assert [i["item_key"] for i in later.chat("换回电影").json()["items"]] == ["movie:demo:1"]


@pytest.mark.parametrize("by_chat", [True, False])
def test_undo_after_a_restart(movies, boot, browser, helpers, by_chat):
    movies.feedback("watched", "movie:demo:1", event_id="w")
    later = browser(boot(), movies)
    undone = later.chat("撤销") if by_chat else later.undo("w")
    assert helpers.keys(undone) == ["movie:demo:1", "movie:demo:2"]
    # Undone stays undone after another restart, and so does the undo itself.
    last = browser(boot(), later)
    assert feedback(last)["feedback"]["active_events"] == []
    for target in ("w", undone.json()["event_id"]):
        assert helpers.error_code(last.undo(target)) == (404, "EVENT_NOT_FOUND")


def test_a_retry_after_a_restart_gets_the_original_bytes(movies, boot, browser, helpers):
    body = {"event_id": "tap", "state_version": 1, "action": "watched", "item_key": "movie:demo:1",
            "snapshot_id": movies.state["snapshot_id"]}
    first = movies.http.post(ROOT + "feedback?include=feedback", json=body)
    movies.state = first.json()
    movies.undo("tap")
    later = browser(boot(), movies)
    assert later.http.post(ROOT + "feedback?include=feedback", json=body).content == first.content
    assert later.session().json()["state_version"] == 3
    changed = later.http.post(ROOT + "feedback", json=body | {"action": "save"})
    assert helpers.error_code(changed) == (409, "IDEMPOTENCY_CONFLICT")


def test_old_snapshots_still_resolve_but_old_versions_do_not(movies, boot, browser, helpers):
    seen = movies.state["snapshot_id"]
    movies.chat("第一个看过了")
    later = browser(boot(), movies)
    # "The second one" on the list the user was looking at, which now holds one item only.
    assert helpers.keys(later.chat("第二个看过了", snapshot_id=seen)) == []
    assert helpers.error_code(later.feedback("save", "movie:demo:1", state_version=1, snapshot_id=seen)) == (
        409, "STALE_STATE")
    assert helpers.error_code(later.feedback("save", "movie:demo:1", snapshot_id="gone")) == (
        404, "SNAPSHOT_NOT_FOUND")


def test_invalid_event_ids(movies, boot, browser, helpers):
    chosen_by_server = movies.chat("第一部收藏一下").json()["event_id"]
    later = browser(boot(), movies)
    before = feedback(later)
    assert helpers.error_code(later.undo("never-existed")) == (404, "EVENT_NOT_FOUND")
    assert helpers.error_code(later.undo(chosen_by_server, event_id=chosen_by_server)) == (
        409, "IDEMPOTENCY_CONFLICT")
    for bad in ("", "x" * 129, "nul\x00byte", 7, None):
        assert helpers.error_code(later.feedback("like", "movie:demo:1", event_id=bad)) == (422, "INVALID_REQUEST")
        assert helpers.error_code(later.undo(bad)) == (422, "INVALID_REQUEST")
    assert feedback(later) == before


def test_sessions_cannot_reach_each_other(movies, boot, browser, helpers):
    event = movies.chat("第二个看过了", request_id="same").json()["event_id"]
    other = browser(boot())
    other.chat("想看心理博弈类电影", request_id="same")
    foreign = movies.state["snapshot_id"]
    assert helpers.error_code(other.chat("第一个看过了", snapshot_id=foreign)) == (404, "SNAPSHOT_NOT_FOUND")
    assert helpers.error_code(other.feedback("save", "movie:demo:1", snapshot_id=foreign)) == (
        404, "SNAPSHOT_NOT_FOUND")
    assert other.undo(event).json() == other.undo("never-existed").json()
    assert helpers.keys(other.session()) == ["movie:demo:1", "movie:demo:2"]
    assert feedback(other)["feedback"]["active_events"] == []


def test_history_keeps_every_event_as_it_was(movies, sql, session_id):
    seen = movies.state["snapshot_id"]
    for number, action in enumerate(("watched", "like", "save", "skip"), start=1):
        movies.feedback(action, "movie:demo:1", event_id=f"e{number}", snapshot_id=seen)
    movies.undo("e3", event_id="u")
    rows = sql("SELECT event_id, action, item_key, snapshot_id, target_event_id, state_version "
               "FROM interaction_events WHERE session_id = :s ORDER BY state_version", s=session_id(movies))
    assert [tuple(r) for r in rows] == [
        ("e1", "watched", "movie:demo:1", seen, None, 2), ("e2", "like", "movie:demo:1", seen, None, 3),
        ("e3", "save", "movie:demo:1", seen, None, 4), ("e4", "skip", "movie:demo:1", seen, None, 5),
        ("u", "undo", None, None, "e3", 6)]


def test_neither_the_cookie_nor_the_message_is_stored(movies, sql):
    movies.chat("我叫小明，想看悬疑电影")
    token = movies.http.cookies["prism_session"]
    tables = [r[0] for r in sql("SELECT tablename FROM pg_tables WHERE schemaname = 'public'")]
    assert "idempotency_records" in tables
    for table in tables:
        dump = "\n".join(r[0] for r in sql(f"SELECT t::text FROM {table} t"))
        assert token not in dump and "小明" not in dump, table


def test_idle_sessions_expire_and_used_ones_are_renewed(movies, sql, session_id):
    def age(interval):
        sql("UPDATE sessions SET last_seen_at = now() - CAST(:i AS interval) WHERE id = :s",
            i=interval, s=session_id(movies))

    age("29 days")
    assert movies.session().json()["state_version"] == 1
    assert sql("SELECT now() - last_seen_at < interval '1 minute' FROM sessions WHERE id = :s",
               s=session_id(movies))[0][0]
    age("31 days")
    expired = movies.session()
    assert expired.json()["state_version"] == 0 and "set-cookie" in expired.headers


def test_health_and_startup(server, boot):
    from app.db import DatabaseNotReady, make_engine
    from app.db.testing import temporary_database
    from app.storage.postgres import PostgreSQLSessionStore

    with TestClient(boot()) as http:
        assert http.get("/healthz").json() == {"status": "ok"}
    with temporary_database(server, migrate=False) as empty:
        from app.config import Settings
        from app.main import create_app
        engine = make_engine(empty)
        with pytest.raises(DatabaseNotReady, match="alembic"):
            with TestClient(create_app(Settings(), store=PostgreSQLSessionStore(engine))):
                pass
        engine.dispose()


def test_database_outage_is_a_503_that_reveals_nothing(browser, helpers, caplog):
    from app.config import Settings
    from app.main import create_app
    # Nothing listens on port 1.
    app = create_app(Settings(storage="postgres", database_url="postgresql://prism:hunter2@127.0.0.1:1/prism"))
    api = browser(app)
    api.http.cookies.set("prism_session", "some-token", path="/api/v2")
    for response in (api.session(), api.chat("私密内容"), api.http.get("/healthz")):
        assert helpers.error_code(response) == (503, "SERVICE_UNAVAILABLE")
        assert "set-cookie" not in response.headers
    assert "hunter2" not in caplog.text and "私密内容" not in caplog.text
