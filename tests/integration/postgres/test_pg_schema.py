"""Migrations, and the rules the database enforces no matter who writes to it."""
import argparse
import json

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.exc import DBAPIError, IntegrityError

HISTORY = ["recommendation_snapshots", "snapshot_items", "interaction_events", "impressions"]
CATALOGUE = """
    SELECT 'column', table_name || '.' || column_name, concat_ws(' ', udt_name, is_nullable, column_default)
      FROM information_schema.columns WHERE table_schema = 'public'
    UNION ALL
    SELECT 'constraint', conrelid::regclass || '.' || conname, pg_get_constraintdef(oid)
      FROM pg_constraint WHERE connamespace = 'public'::regnamespace AND conrelid <> 0
    UNION ALL
    SELECT 'index', indexname, indexdef FROM pg_indexes WHERE schemaname = 'public'
"""


def step_down(config, revision):
    """Past 0005, which protects the decisions that every import needs."""
    from alembic import command
    config.cmd_opts = argparse.Namespace(x=["drop_data=yes"])
    command.downgrade(config, "0004")
    config.cmd_opts = None
    command.downgrade(config, revision)


def catalogue(url):
    from app.db import make_engine
    engine = make_engine(url)
    with engine.connect() as db:
        rows = {tuple(r) for r in db.exec_driver_sql(CATALOGUE) if "alembic_version" not in r[1]}
    engine.dispose()
    return rows


def test_migrations_and_table_definitions_agree(server, database):
    from app.db import make_engine
    from app.db.tables import metadata
    from app.db.testing import temporary_database
    with temporary_database(server, migrate=False) as url:
        engine = make_engine(url)
        with engine.begin() as db:
            db.exec_driver_sql("CREATE EXTENSION vector")
            metadata.create_all(db)
        engine.dispose()
        expected = catalogue(url)
    assert len(expected) > 100
    assert {r for r in catalogue(database) if "alembic" not in r[1]} == expected


def test_downgrade_is_complete_and_refuses_to_destroy_data(server):
    from alembic import command

    from app.db import alembic_config, check_ready, make_engine
    from app.db.__main__ import seed
    from app.db.testing import temporary_database
    with temporary_database(server) as url:
        config, engine, fresh = alembic_config(url), make_engine(url), catalogue(url)
        command.downgrade(config, "base")
        assert catalogue(url) == set()
        command.upgrade(config, "head")
        assert catalogue(url) == fresh

        assert [seed(engine).inserted, seed(engine).inserted] == [3, 0]
        with pytest.raises(RuntimeError, match="source_permissions is not empty"):
            command.downgrade(config, "base")
        check_ready(engine)
        with pytest.raises(RuntimeError, match="catalog_entries is not empty"):
            step_down(config, "base")
        with engine.begin() as db:
            db.exec_driver_sql("SET LOCAL prism.allow_purge = 'on'")
            db.exec_driver_sql("DELETE FROM catalog_entries")
        # Without approvals the first step is fine, and the second one protects what was imported.
        command.downgrade(config, "0001")
        with pytest.raises(RuntimeError, match="media_items is not empty"):
            command.downgrade(config, "base")
        with engine.connect() as db:
            assert db.exec_driver_sql("SELECT count(*) FROM media_items").scalar() == 3
        command.upgrade(config, "head")
        assert catalogue(url) == fresh
        check_ready(engine)

        config.cmd_opts = argparse.Namespace(x=["drop_data=yes"])
        command.downgrade(config, "base")
        assert catalogue(url) == set()
        engine.dispose()


def test_an_upgrade_keeps_sessions_from_before(server):
    """The server refuses the old schema, then goes on with what the previous version had written."""
    from alembic import command

    from app.config import Settings
    from app.db import DatabaseNotReady, alembic_config, check_ready, make_engine
    from app.db.testing import temporary_database
    from app.main import create_app
    with temporary_database(server, migrate=False) as url:
        engine = make_engine(url)
        command.upgrade(alembic_config(url), "0001")
        with engine.begin() as db:
            for statement in (
                "INSERT INTO sessions (token_hash, state_version) VALUES (encode(sha256('cookie'), 'hex'), 1)",
                "INSERT INTO recommendation_snapshots (session_id, snapshot_id, state_version, filters, item_limit, "
                "engine, model_version) SELECT id, 's-old', 1, '{\"domain\": \"movie\", \"themes\": []}', 10, 'fake', "
                "'fake-1' FROM sessions",
                "INSERT INTO snapshot_items (session_id, snapshot_id, position, item_key, title, score, evidence, details) "
                "SELECT id, 's-old', 1, 'movie:demo:2', '弈局尽头', 0.8, '{}', '{\"minutes\": 100}' FROM sessions",
            ):
                db.exec_driver_sql(statement)
        with pytest.raises(DatabaseNotReady, match="at 0001, expected 0007"):
            check_ready(engine)
        command.upgrade(alembic_config(url), "head")
        app = create_app(Settings(storage="postgres", database_url=url.render_as_string(hide_password=False)))
        with TestClient(app, cookies={"prism_session": "cookie"}) as http:
            assert http.get("/api/v2/session").json()["snapshot_id"] == "s-old"
            marked = http.post("/api/v2/feedback", json={
                "event_id": "e", "state_version": 1, "action": "watched", "item_key": "movie:demo:2",
                "snapshot_id": "s-old"}).json()
            assert [i["item_key"] for i in marked["items"]] == ["movie:demo:1"]
        with engine.connect() as db:
            rows = db.exec_driver_sql("SELECT catalog_revision, config_revision, ranked_at IS NULL "
                                      "FROM recommendation_snapshots ORDER BY state_version").all()
        assert rows == [(None, None, True), (None, "skip_ttl_seconds=86400", False)]  # Unknown is not made up.
        engine.dispose()


def test_export_permissions_start_as_no_and_are_not_dropped_by_accident(library):
    from alembic import command

    from app.catalog.approval import approve
    from app.db import alembic_config
    from app.synthetic import permit
    config = alembic_config(library.shop.url)
    permissions = "SELECT semantic_export FROM catalog_entries WHERE to_revision IS NULL"
    library.publish(library.record("m1"))
    step_down(config, "0003")  # Nobody allowed anything yet, so nothing is lost.
    command.upgrade(config, "head")
    permit(library.engine)
    assert library.shop.sql(permissions) == [(False,)]
    # Nothing changes for what was approved before, so it need not be approved again.
    options = {"source": "synthetic", "basis": "b", "semantic_fields": ["title", "tags"]}
    assert approve(library.engine, **options).unchanged == 1
    assert approve(library.engine, **options, allow_export=True).updated == 1
    with pytest.raises(RuntimeError, match="catalog_entries has export permissions"):
        step_down(config, "0003")
    assert library.shop.sql(permissions) == [(True,)]
    config.cmd_opts = argparse.Namespace(x=["drop_data=yes"])
    command.downgrade(config, "0003")
    config.cmd_opts = None
    command.upgrade(config, "head")
    assert library.shop.sql(permissions) == [(False,)]


def test_genres_that_were_ruled_out_are_not_dropped_by_accident(shop, browser):
    from alembic import command

    from app.db import alembic_config
    config = alembic_config(shop.url)
    shop.publish({"schema_version": 1, "item_key": "movie:synthetic:1", "title": "片", "genres": ["喜剧"],
                  "provenance": {"snapshot": "fixture-1"}})
    api = browser(shop.boot())
    api.chat("换成电影")
    recorded = "SELECT state_version, avoided FROM recommendation_snapshots ORDER BY state_version"
    assert shop.sql(recorded) == [(1, [])]
    command.downgrade(config, "0005")  # Nobody ruled out anything yet, so nothing is lost.
    command.upgrade(config, "head")
    assert api.chat("不要恐怖片").json()["reply"] == "已排除恐怖。试试《片》。"
    assert shop.sql(recorded) == [(1, []), (2, ["恐怖"])]
    with pytest.raises(RuntimeError, match="has genres that people ruled out"):
        command.downgrade(config, "0005")
    assert shop.sql(recorded) == [(1, []), (2, ["恐怖"])]
    config.cmd_opts = argparse.Namespace(x=["drop_data=yes"])
    command.downgrade(config, "0005")
    config.cmd_opts = None
    command.upgrade(config, "head")
    assert shop.sql(recorded) == [(1, []), (2, [])]


def expose(sql, session, snapshot, item_key):
    return sql("INSERT INTO impressions (session_id, snapshot_id, item_key, visible_ms) VALUES (:s, :n, :k, 1200)",
               s=session, n=snapshot, k=item_key)


def test_returning_a_list_does_not_count_as_showing_it(movies, sql, session_id):
    session, snapshot = session_id(movies), movies.state["snapshot_id"]
    movies.feedback("save", "movie:demo:2")
    assert sql("SELECT count(*) FROM snapshot_items WHERE session_id = :s", s=session)[0][0] == 4
    assert sql("SELECT count(*) FROM impressions WHERE session_id = :s", s=session)[0][0] == 0

    expose(sql, session, snapshot, "movie:demo:2")
    with pytest.raises(IntegrityError):  # Already counted.
        expose(sql, session, snapshot, "movie:demo:2")
    with pytest.raises(IntegrityError):  # Never recommended here.
        expose(sql, session, snapshot, "anime:demo:2")
    # The query that experiments need: recommended, exposed and acted on, with rank and model.
    rows = sql("""
        SELECT i.position, i.item_key, r.engine, r.model_version, x.item_key IS NOT NULL, e.action
          FROM recommendation_snapshots r
          JOIN snapshot_items i USING (session_id, snapshot_id)
          LEFT JOIN impressions x USING (session_id, snapshot_id, item_key)
          LEFT JOIN interaction_events e USING (session_id, snapshot_id, item_key)
         WHERE r.session_id = :s AND r.snapshot_id = :n ORDER BY i.position""", s=session, n=snapshot)
    assert [tuple(r) for r in rows] == [
        (1, "movie:demo:1", "fake", "fake-1", False, None), (2, "movie:demo:2", "fake", "fake-1", True, "save")]


@pytest.mark.parametrize("table", HISTORY)
def test_history_cannot_be_rewritten(movies, sql, session_id, table):
    session = session_id(movies)
    movies.feedback("save", "movie:demo:2")
    expose(sql, session, movies.state["snapshot_id"], "movie:demo:1")
    for statement in (f"UPDATE {table} SET session_id = session_id WHERE session_id = '{session}'",
                      f"DELETE FROM {table} WHERE session_id = '{session}'", f"TRUNCATE {table} CASCADE"):
        with pytest.raises(DBAPIError, match=r"(UPDATE|DELETE|TRUNCATE) on \w+ is not allowed"):
            sql(statement)


def test_a_session_can_be_erased_deliberately(movies, database, sql, session_id):
    """The procedure in docs/agent/persistence.md."""
    from app.db import make_engine
    session = session_id(movies)
    movies.feedback("save", "movie:demo:2", event_id="s")
    movies.undo("s")
    expose(sql, session, movies.state["snapshot_id"], "movie:demo:1")
    engine = make_engine(database)
    with engine.begin() as db:
        db.exec_driver_sql("SET LOCAL prism.allow_purge = 'on'")
        for table in ("idempotency_records", "impressions", "interaction_events", "snapshot_items",
                      "recommendation_snapshots"):
            db.exec_driver_sql(f"DELETE FROM {table} WHERE session_id = %s", (session,))
        db.exec_driver_sql("DELETE FROM sessions WHERE id = %s", (session,))
    engine.dispose()
    assert movies.session().json()["state_version"] == 0


EVENT = ("INSERT INTO interaction_events (session_id, event_id, state_version, action, item_key, title, snapshot_id, "
         "target_event_id) VALUES (:s, :e, :v, :a, :k, :t, :n, :g)")


@pytest.mark.parametrize("change", [
    {"a": "dislike"},
    {"k": None},
    {"n": None},
    {"g": "s"},
    {"k": "anime:demo:2"},  # Not in that snapshot.
    {"v": 2},  # Another event already made this version.
    {"e": "s"},
    {"a": "undo", "k": None, "t": None, "n": None},
    {"a": "undo", "g": "s"},
    {"a": "undo", "g": "nope", "k": None, "t": None, "n": None},
])
def test_impossible_events_are_rejected(movies, sql, session_id, change):
    movies.feedback("save", "movie:demo:1", event_id="s", snapshot_id=movies.state["snapshot_id"])
    good = {"s": session_id(movies), "e": "x", "v": 9, "a": "like", "k": "movie:demo:1", "t": "倒数第七步",
            "n": movies.state["snapshot_id"], "g": None}
    with pytest.raises(IntegrityError):
        sql(EVENT, **good | change)
    assert sql(EVENT, **good) == 1


def test_an_undo_cannot_reach_into_another_session_or_happen_twice(movies, boot, browser, sql, session_id):
    movies.feedback("save", "movie:demo:1", event_id="s")
    other = browser(boot())
    other.chat("想看心理博弈类电影")
    undo = {"a": "undo", "k": None, "t": None, "n": None, "g": "s"}
    with pytest.raises(IntegrityError):
        sql(EVENT, s=session_id(other), e="u", v=9, **undo)
    assert sql(EVENT, s=session_id(movies), e="u1", v=9, **undo) == 1
    with pytest.raises(IntegrityError):
        sql(EVENT, s=session_id(movies), e="u2", v=10, **undo)


@pytest.mark.parametrize("change", [
    {"item_key": "movie:demo:other"}, {"domain": "Movie", "item_key": "Movie:x:1"}, {"title": ""},
    {"source": "a:b", "item_key": "game:a:b:1"}, {"domain": "game:a", "item_key": "game:a:x:1"},
    {"external_id": "", "item_key": "game:x:"}, {"minutes": 0},
])
def test_catalogue_rows_must_be_consistent(sql, change):
    row = {"item_key": "game:x:1", "domain": "game", "source": "x", "external_id": "1", "title": "合成游戏",
           "minutes": None} | change
    with pytest.raises(IntegrityError):
        sql("INSERT INTO media_items (item_key, domain, source, external_id, title, minutes, provenance, "
            "schema_version) VALUES (:item_key, :domain, :source, :external_id, :title, :minutes, '{}', 1)", **row)


def test_catalogue_accepts_future_domains_sources_and_relations(sql):
    for key in ("game:x:1", "tv:x:1"):
        domain, source, external_id = key.split(":")
        sql("INSERT INTO media_items (item_key, domain, source, external_id, title, themes, platforms, provenance, "
            "schema_version) VALUES (:k, :d, :s, :e, '合成作品', '{悬疑}', '{pc}', '{\"dataset\": \"synthetic\"}', 1)",
            k=key, d=domain, s=source, e=external_id)
        sql("INSERT INTO media_sources (item_key, source, external_id, retrieved_at) VALUES (:k, 'y', '9', now())",
            k=key)
    sql("INSERT INTO media_relations (from_item_key, to_item_key, relation, source) "
        "VALUES ('tv:x:1', 'game:x:1', 'adaptation_of', 'x')")
    with pytest.raises(IntegrityError):
        sql("INSERT INTO media_relations (from_item_key, to_item_key, relation, source) "
            "VALUES ('tv:x:1', 'tv:x:1', 'sequel_of', 'x')")
    assert sql("SELECT item_key FROM media_items WHERE themes && ARRAY['悬疑'] AND domain = 'game'") == [("game:x:1",)]
    assert sql("DELETE FROM media_items WHERE item_key LIKE '%:x:1'") == 2


def test_a_rollback_does_not_drop_what_is_shown(library):
    from alembic import command

    from app.catalog.presentations import import_presentations
    from app.db import alembic_config
    library.publish(library.record("m1"))
    line = {"schema_version": 1, "item_key": "movie:synthetic:m1", "source": "synthetic", "release_year": 1999,
            "provenance": {"snapshot": "p", "retrieved_at": "2026-12-01T00:00:00Z"}}
    assert import_presentations(library.engine, [json.dumps(line)]).inserted == 1
    library.shop.sql("DELETE FROM source_permissions", purge=True)
    with pytest.raises(RuntimeError, match="media_presentations is not empty"):
        command.downgrade(alembic_config(library.shop.url), "0004")
    assert library.shop.sql("SELECT release_year FROM media_presentations") == [(1999,)]


TITLES = """
    INSERT INTO localized_titles (item_key, source, snapshot, title_zh_cn) VALUES ('movie:wikidata:Q1', 'wikidata', 's', '名')"""


def test_localized_titles_come_and_go_without_touching_anything_else(shop, browser):
    from alembic import command

    from app.db import alembic_config

    def rest():
        return {table: shop.sql(f"SELECT xmin::text, t::text FROM {table} t ORDER BY 2") for (table,) in shop.sql(
            "SELECT table_name FROM information_schema.tables WHERE table_schema = 'public' "
            "AND table_name NOT IN ('localized_titles', 'alembic_version')")}

    def step(revision, *x):
        config = alembic_config(shop.url)
        config.cmd_opts = argparse.Namespace(x=list(x))
        (command.upgrade if revision == "head" else command.downgrade)(config, revision)

    shop.publish({"schema_version": 1, "item_key": "movie:wikidata:Q1", "title": "片", "minutes": 90,
                  "provenance": {"snapshot": "s"}})
    api = browser(shop.boot())
    api.recommend({"domain": "movie", "themes": []})
    api.feedback("like", "movie:wikidata:Q1")
    before, tables = rest(), catalogue(shop.url)
    assert len(before) > 10 and before["interaction_events"]
    step("0006")  # There are no names yet, so nothing is lost.
    assert rest() == before
    assert {row for row in tables if "localized_titles" not in row[1]} == catalogue(shop.url)
    step("head")
    assert rest() == before and catalogue(shop.url) == tables
    shop.sql(TITLES)
    with pytest.raises(RuntimeError, match="localized_titles is not empty"):
        step("0006")
    assert shop.sql("SELECT title_zh_cn FROM localized_titles") == [("名",)]
    step("0006", "drop_data=yes")
    assert rest() == before
    step("head")
    assert rest() == before and shop.sql("SELECT count(*) FROM localized_titles") == [(0,)]


def test_the_service_runs_on_the_schema_before_localized_titles(shop, monkeypatch, caplog):
    """So a new version can start before anybody has upgraded, and an upgrade needs no restart."""
    from alembic import command

    from app.db import DatabaseNotReady, alembic_config, check_ready
    from app.db.__main__ import main
    config = alembic_config(shop.url)
    shop.publish(*({"schema_version": 1, "item_key": f"movie:wikidata:Q{n}", "title": f"片{n}", "minutes": 90,
                    "provenance": {"snapshot": "s"}} for n in (1, 2)))

    def recommend(version):
        return http.post("/api/v2/recommend", json={"request_id": f"r{version}", "state_version": version, "limit": 5,
                                                    "filters": {"domain": "movie", "themes": []}})

    def lookup():
        return http.post("/api/v2/presentations/lookup", json={"item_keys": ["movie:wikidata:Q1"]})

    command.downgrade(config, "0006")
    try:
        with TestClient(shop.boot(settings={"personalization": "structured"})) as http:
            assert "looking them up answers 503. Run: python -m alembic" in caplog.text
            state = recommend(0).json()
            assert len(state["items"]) == 2
            for n, action in enumerate(("save", "like"), 1):
                state = http.post("/api/v2/feedback", json={
                    "event_id": f"e{n}", "state_version": n, "action": action, "item_key": "movie:wikidata:Q2",
                    "snapshot_id": state["snapshot_id"]}).json()
            assert http.post("/api/v2/chat", json={"request_id": "c", "state_version": 3, "domain": "movie", "message":
                             "90分钟以内", "snapshot_id": state["snapshot_id"]}).status_code == 200
            state = http.get("/api/v2/session?include=feedback").json()
            assert state["feedback"]["liked_item_keys"] == ["movie:wikidata:Q2"]
            assert http.get("/healthz").status_code == 200
            assert (lookup().status_code, lookup().json()["error"]["code"]) == (503, "SERVICE_UNAVAILABLE")
            assert http.get("/api/v2/session?include=feedback").json() == state

            # Whatever changes the catalogue still needs the current schema.
            monkeypatch.setenv("PRISM_DATABASE_URL", shop.url.render_as_string(hide_password=False))
            with pytest.raises(DatabaseNotReady, match="at 0006, expected 0007"):
                check_ready(shop.engine)
            with pytest.raises(SystemExit, match="at 0006, expected 0007"):
                main(["remove-titles", "--source", "wikidata"])

            command.upgrade(config, "head")
            assert lookup().json() == {"items": []}
            shop.sql(TITLES)
            assert [item["title_zh_cn"] for item in lookup().json()["items"]] == ["名"]
            assert http.get("/api/v2/session?include=feedback").json() == state
    finally:
        command.upgrade(config, "head")


def test_the_service_does_not_run_on_any_older_schema(shop):
    from alembic import command

    from app.db import DatabaseNotReady, alembic_config
    config = alembic_config(shop.url)
    command.downgrade(config, "0005")
    try:
        with pytest.raises(DatabaseNotReady, match="at 0005, expected 0007"), TestClient(shop.boot()):
            pass
        with pytest.raises(DatabaseNotReady, match="at 0005, expected 0007"):
            shop.catalog().check()
    finally:
        config.cmd_opts = argparse.Namespace(x=["drop_data=yes"])
        command.upgrade(config, "head")


def test_texts_cleared_before_vectors_existed_have_to_be_approved_again(library):
    """0003 cannot know the hash of an earlier approval, and says so instead of guessing."""
    from alembic import command

    from app.catalog.approval import approve
    from app.catalog.embeddings import coverage, import_embeddings
    from app.db import alembic_config
    from app.synthetic import permit
    films = [library.record("m1"), library.record("m2")]
    library.publish(films[0])
    library.publish(films[1], fields=())
    library.embed((films[0], [1, 0, 0]))
    library.index()
    config = alembic_config(library.shop.url)
    step_down(config, "0002")  # Works with indexes and vectors in place, and keeps the vectors.
    command.upgrade(config, "head")
    permit(library.engine)
    assert library.shop.sql("SELECT semantic_fields, semantic_hash FROM catalog_entries ORDER BY item_key") == [
        (["tags", "title"], None), ([], None)]
    assert [(c.current, c.stale, c.missing, c.without_text) for c in coverage(library.engine)] == [(0, 0, 0, 2)]
    line = library.line(films[0], [1, 0, 0])
    assert import_embeddings(library.engine, [line], library.space).reasons == {"no_semantic_text": 1}
    options = {"source": "synthetic", "basis": "test", "semantic_fields": ["title", "tags"]}
    assert approve(library.engine, **options).updated == 2
    assert approve(library.engine, **options).unchanged == 2
    found = library.retrieval().search(library.space, [1, 0, 0], {"domain": "movie"}, limit=5)
    assert [m.item.title for m in found.items] == ["片m1"]
