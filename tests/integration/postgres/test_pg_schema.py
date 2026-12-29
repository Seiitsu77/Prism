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
        with pytest.raises(DatabaseNotReady, match="at 0001, expected 0008"):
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
    assert api.chat("不要恐怖片").json()["reply"].startswith("恐怖已经避开了。现在符合的只有《片》这一部。")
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
        for table in ("idempotency_records", "impressions", "interaction_events", "searches", "snapshot_items",
                      "recommendation_snapshots"):
            db.exec_driver_sql(f"DELETE FROM {table} WHERE session_id = %s", (session,))
        db.exec_driver_sql("DELETE FROM sessions WHERE id = %s", (session,))
    engine.dispose()
    assert movies.session().json()["state_version"] == 0


SEARCH = ("INSERT INTO searches (session_id, search_id, display_locale, display_policy, title_revision, "
          "catalog_revision, expires_at) VALUES (:s, 'q', 'en', 'movie-title-1', 0, 0, now())")
EVENT = ("INSERT INTO interaction_events (session_id, event_id, state_version, action, item_key, title, snapshot_id, "
         "search_id, target_event_id) VALUES (:s, :e, :v, :a, :k, :t, :n, :q, :g)")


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
    {"q": "q"},  # From a list and from a search.
    {"q": "nope", "n": None},
    {"q": "q", "n": None, "k": "movie:demo:2"},  # Not what that search has found.
    {"q": "q", "n": None, "a": "save"},  # Only a like can come from a search.
    {"q": "q", "a": "undo", "g": "s", "k": None, "t": None, "n": None},
])
def test_impossible_events_are_rejected(movies, sql, session_id, change):
    movies.feedback("save", "movie:demo:1", event_id="s", snapshot_id=movies.state["snapshot_id"])
    good = {"s": session_id(movies), "e": "x", "v": 9, "a": "like", "k": "movie:demo:1", "t": "倒数第七步",
            "n": movies.state["snapshot_id"], "q": None, "g": None}
    sql(SEARCH, s=good["s"])
    sql("INSERT INTO search_hits VALUES (:s, 'q', 'movie:demo:1', '倒数第七步')", s=good["s"])
    with pytest.raises(IntegrityError):
        sql(EVENT, **good | change)
    assert sql(EVENT, **good) == 1
    assert sql(EVENT, **good | {"n": None, "q": "q", "e": "y", "v": 10}) == 1


def test_what_a_search_found_is_not_changed_and_stays_as_long_as_a_like_refers_to_it(movies, sql, session_id):
    session = session_id(movies)
    sql(SEARCH, s=session)
    sql("INSERT INTO search_hits VALUES (:s, 'q', 'movie:demo:1', '倒数第七步')", s=session)
    for table in ("searches", "search_hits"):
        with pytest.raises(DBAPIError, match=f"UPDATE on {table} is not allowed"):
            sql(f"UPDATE {table} SET search_id = 'other'")
    sql(EVENT, s=session, e="x", v=9, a="like", k="movie:demo:1", t="倒数第七步", n=None, q="q", g=None)
    with pytest.raises(IntegrityError, match="fk_interaction_events_search_hits"):
        sql("DELETE FROM searches")


@pytest.mark.parametrize("values", ["'en', NULL, NULL", "NULL, 'movie-title-1', 0", "'en', 'movie-title-1', 999"])
def test_a_list_says_all_about_its_language_or_nothing(movies, sql, session_id, values):
    insert = ("INSERT INTO recommendation_snapshots (session_id, snapshot_id, state_version, filters, item_limit, engine, "
              "display_locale, display_policy, title_revision) VALUES (:s, 'x', 9, '{}', 1, 'fake', {})")
    with pytest.raises(IntegrityError):
        sql(insert.replace("{})", values + ")"), s=session_id(movies))


def test_an_undo_cannot_reach_into_another_session_or_happen_twice(movies, boot, browser, sql, session_id):
    movies.feedback("save", "movie:demo:1", event_id="s")
    other = browser(boot())
    other.chat("想看心理博弈类电影")
    undo = {"a": "undo", "k": None, "t": None, "n": None, "g": "s"}
    with pytest.raises(IntegrityError):
        sql(EVENT, s=session_id(other), e="u", v=9, q=None, **undo)
    assert sql(EVENT, s=session_id(movies), e="u1", v=9, q=None, **undo) == 1
    with pytest.raises(IntegrityError):
        sql(EVENT, s=session_id(movies), e="u2", v=10, q=None, **undo)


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
    WITH added AS (INSERT INTO title_revisions (revision, action, source) VALUES (1, 'import', 'wikidata') RETURNING revision)
    INSERT INTO localized_titles (item_key, from_revision, source, snapshot, title_zh_cn)
    SELECT 'movie:wikidata:Q1', revision, 'wikidata', 's', '名' FROM added"""
OLD_TITLES = """
    INSERT INTO localized_titles (item_key, source, snapshot, title_zh_cn) VALUES ('movie:wikidata:Q1', 'wikidata', 's', '名')"""
FILM = {"schema_version": 1, "item_key": "movie:wikidata:Q1", "title": "片", "minutes": 90, "provenance": {"snapshot": "s"}}
MOVIES = {"domain": "movie", "themes": []}


def rest(shop):
    """Everything but the names."""
    return {table: shop.sql(f"SELECT xmin::text, t::text FROM {table} t ORDER BY 2") for (table,) in shop.sql(
        "SELECT table_name FROM information_schema.tables WHERE table_schema = 'public' "
        "AND table_name NOT IN ('localized_titles', 'title_revisions', 'alembic_version')")}


def step(shop, revision, *x):
    from alembic import command

    from app.db import alembic_config
    config = alembic_config(shop.url)
    config.cmd_opts = argparse.Namespace(x=list(x))
    (command.upgrade if revision == "head" else command.downgrade)(config, revision)


def test_localized_titles_come_and_go_without_touching_anything_else(shop, browser):
    shop.publish(FILM)
    api = browser(shop.boot())
    api.recommend(MOVIES)
    api.feedback("like", FILM["item_key"])
    before, tables = rest(shop), catalogue(shop.url)
    assert len(before) > 10 and before["interaction_events"]
    step(shop, "0006")  # There are no names yet, so nothing is lost.
    assert not any(name in what for _, what, _ in catalogue(shop.url)
                   for name in ("localized_titles", "title_revision", "searches", "search_hits", "display"))
    step(shop, "head")
    assert rest(shop) == before and catalogue(shop.url) == tables
    shop.sql(TITLES)
    with pytest.raises(RuntimeError, match="localized_titles is not empty"):
        step(shop, "0006")
    assert shop.sql("SELECT title_zh_cn FROM localized_titles") == [("名",)]
    step(shop, "0006", "drop_data=yes")
    step(shop, "head")
    assert rest(shop) == before and shop.sql("SELECT count(*) FROM localized_titles") == [(0,)]


def test_an_upgrade_to_languages_keeps_names_lists_and_feedback(shop, browser):
    """What is there from before says nothing about a language, and the names it has can be shown in one at once."""
    shop.publish(FILM)
    api = browser(shop.boot())
    api.recommend(MOVIES)
    api.feedback("like", FILM["item_key"], event_id="before")
    seen, stored = api.session().json(), rest(shop)
    step(shop, "0007")
    shop.sql(OLD_TITLES)
    step(shop, "head")
    assert rest(shop) == stored
    assert shop.sql("SELECT * FROM title_revisions ORDER BY 1")[1][:3] == (1, "import", "wikidata")
    assert shop.sql("SELECT item_key, title_zh_cn, title_en, from_revision, to_revision FROM localized_titles") == [
        (FILM["item_key"], "名", None, 1, None)]

    again = browser(shop.boot(), earlier=api)
    assert again.session().json() == seen and "display" not in seen
    assert [i["title"] for i in seen["items"]] == ["片"]
    listed = again.recommend(MOVIES, locale="zh-CN").json()
    assert [i["title"] for i in listed["items"]] == ["名"] and listed["display"]["locale"] == "zh-CN"
    assert again.undo("before").status_code == 200
    # A name that nobody has corrected survives the way back, and so does the feedback.
    with pytest.raises(RuntimeError, match="The database has lists in a chosen language. Back it up"):
        step(shop, "0007")
    step(shop, "0007", "drop_data=yes")
    assert shop.sql("SELECT title_zh_cn FROM localized_titles") == [("名",)]
    assert shop.sql("SELECT event_id, action FROM interaction_events ORDER BY state_version")[0] == ("before", "like")
    step(shop, "head")


def test_going_back_does_not_drop_a_like_or_a_corrected_name_by_accident(shop, browser):
    from app.catalog.titles import import_titles
    shop.publish(FILM)

    def names(title):
        return json.dumps({"schema_version": 1, "source": "wikidata", "snapshot": "s", "items": [
            {"item_key": FILM["item_key"], "title_zh_cn": title, "title_en": None}]}).encode()

    import_titles(shop.engine, names("旧译"))
    import_titles(shop.engine, names("新译"))
    with pytest.raises(RuntimeError, match="The database has names that were corrected since. Back it up"):
        step(shop, "0007")
    api = browser(shop.boot())
    found = api.http.post("/api/v2/search", json={
        "query": "新译", "domain": "movie", "locale": "zh-CN", "limit": 5}).json()
    liked = api.post("feedback", {"event_id": "e", "state_version": 0, "action": "like", "item_key": FILM["item_key"],
                                  "search_id": found["search_id"]})
    assert liked.status_code == 200, liked.text
    api.state = liked.json()
    assert api.undo("e").status_code == 200
    api.feedback("save", FILM["item_key"], event_id="kept")
    with pytest.raises(RuntimeError, match="has likes that came from a search, lists in a chosen language, names that"):
        step(shop, "0007")
    step(shop, "0007", "drop_data=yes")
    assert shop.sql("SELECT title_zh_cn FROM localized_titles") == [("新译",)]
    assert shop.sql("SELECT event_id FROM interaction_events") == [("kept",)]
    step(shop, "head")
    assert browser(shop.boot(), earlier=api).session().json()["state_version"] == 3


@pytest.mark.parametrize("revision", ["0005", "0006", "0007"])
def test_the_service_does_not_run_on_any_older_schema(shop, monkeypatch, revision):
    """It could not say in which language a list is, and would lose what somebody was offered."""
    from app.db import DatabaseNotReady
    from app.db.__main__ import main
    wrong = f"at {revision}, expected 0008. Run: python -m alembic -c app/alembic.ini upgrade head"
    monkeypatch.setenv("PRISM_DATABASE_URL", shop.url.render_as_string(hide_password=False))
    step(shop, revision)
    try:
        with pytest.raises(DatabaseNotReady, match=wrong), TestClient(shop.boot()):
            pass
        with pytest.raises(DatabaseNotReady, match=wrong):
            shop.catalog().check()
        with pytest.raises(SystemExit, match=wrong):
            main(["remove-titles", "--source", "wikidata"])
    finally:
        step(shop, "head")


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
