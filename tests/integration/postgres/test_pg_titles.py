"""Chinese and English names: the import, the lookup, and that nothing else notices either of them. All invented."""
import hashlib
import json
import threading
import time
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import event
from sqlalchemy.exc import DBAPIError, IntegrityError

from app.catalog.approval import approve, withdraw
from app.catalog.permissions import NotPermitted, Terms, decide, overview
from app.catalog.titles import import_titles, parse_titles, remove_titles

SNAPSHOT = "synthetic-bilingual-1"
NAMES = {"Q900001": ("回声之城", "City of Echoes"), "Q900002": (None, "Quiet Orbit"), "Q900003": ("纸上海岸", None),
         "Q900004": (None, None)}


def key(name):
    return f"movie:wikidata:{name}"


def film(name, **changes):
    return {"schema_version": 1, "item_key": key(name), "title": f"旧名{name}", "minutes": 90, "genres": ["剧情"],
            "provenance": {"snapshot": SNAPSHOT}, **changes}


def bundle(names=NAMES, **changes):
    items = [{"item_key": key(name), "title_zh_cn": zh, "title_en": en} for name, (zh, en) in names.items()]
    return json.dumps({"schema_version": 1, "source": "wikidata", "snapshot": SNAPSHOT, "items": items, **changes},
                      ensure_ascii=False).encode()


def shown(name, names=NAMES):
    return {"item_key": key(name), "title_zh_cn": names[name][0], "title_en": names[name][1], "poster_url": None}


@pytest.fixture
def films(shop):
    """Four approved films without names."""
    shop.publish(*map(film, NAMES))
    return shop


@pytest.fixture
def named(films):
    import_titles(films.engine, bundle())
    return films


@pytest.fixture
def ask(named):
    with TestClient(named.boot()) as http:
        yield lambda *names: http.post("/api/v2/presentations/lookup", json={"item_keys": [*map(key, names)]})


def listed(response):
    assert response.status_code == 200, response.text
    return [item["item_key"].rpartition(":")[2] for item in response.json()["items"]]


def rows(shop):
    return {row.item_key.rpartition(":")[2]: (row.title_zh_cn, row.title_en) for row in shop.sql(
        "SELECT * FROM localized_titles WHERE to_revision IS NULL")}


def counts(report):
    return report.inserted, report.updated, report.unchanged


# Import

def test_import_counts_and_stores_exactly_what_the_file_says(films):
    report = import_titles(films.engine, bundle())
    assert counts(report) == (4, 0, 0)
    assert (report.total, report.both, report.cn_only, report.en_only, report.missing) == (4, 1, 1, 1, 1)
    assert rows(films) == NAMES
    assert films.sql("SELECT DISTINCT source, snapshot FROM localized_titles") == [("wikidata", SNAPSHOT)]


def test_repeating_it_writes_nothing_and_a_corrected_file_replaces(named):
    stored = "SELECT xmin::text, * FROM localized_titles ORDER BY item_key"
    revisions = "SELECT revision, action, source FROM title_revisions ORDER BY 1"
    assert named.sql(revisions) == [(0, "create", None), (1, "import", "wikidata")]
    before = named.sql(stored)
    assert counts(import_titles(named.engine, bundle())) == (0, 0, 4)
    assert named.sql(stored) == before and len(named.sql(revisions)) == 2
    corrected = {**NAMES, "Q900002": ("安静的轨道", "Quiet Orbit"), "Q900001": ("回声之城", None)}
    assert counts(import_titles(named.engine, bundle(corrected))) == (0, 2, 2)
    assert rows(named) == corrected
    # What was there before is kept, so that an earlier list can be computed again.
    assert named.sql("SELECT item_key, title_zh_cn, title_en, from_revision, to_revision FROM localized_titles "
                     "WHERE item_key < 'movie:wikidata:Q900003' ORDER BY 1, 4") == [
        (key("Q900001"), "回声之城", "City of Echoes", 1, 2), (key("Q900001"), "回声之城", None, 2, None),
        (key("Q900002"), None, "Quiet Orbit", 1, 2), (key("Q900002"), "安静的轨道", "Quiet Orbit", 2, None)]
    assert named.sql(revisions)[2:] == [(2, "import", "wikidata")]


@pytest.mark.parametrize("names, message", [
    ({k: v for k, v in NAMES.items() if k != "Q900003"},
     "1 approved in this snapshot are not in the file: movie:wikidata:Q900003$"),
    ({**NAMES, "Q900009": ("别的", None)}, "1 in the file are not approved in this snapshot: movie:wikidata:Q900009$"),
])
def test_the_films_have_to_be_exactly_the_approved_ones(films, names, message):
    with pytest.raises(ValueError, match=message):
        import_titles(films.engine, bundle(names))
    assert rows(films) == {}


def test_what_is_not_approved_counts_as_unknown(films):
    """Imported only, withdrawn, from another snapshot, and of another source."""
    films.load(film("Q900005"))
    films.publish(film("Q900006", provenance={"snapshot": "later"}))
    films.publish({**film("1"), "item_key": "movie:synthetic:1"})
    films.publish({"schema_version": 1, "item_key": "anime:wikidata:Q900007", "title": "番", "episodes": 12,
                   "provenance": {"snapshot": SNAPSHOT}})
    for name in ("Q900005", "Q900006"):
        with pytest.raises(ValueError, match=f"are not approved in this snapshot: movie:wikidata:{name}$"):
            import_titles(films.engine, bundle({**NAMES, name: ("片", None)}))
    assert counts(import_titles(films.engine, bundle())) == (4, 0, 0)
    withdraw(films.engine, basis="b", items=[key("Q900004")])
    with pytest.raises(ValueError, match="1 in the file are not approved in this snapshot: movie:wikidata:Q900004$"):
        import_titles(films.engine, bundle())
    # What was approved counts, not what has been imported since.
    films.load(film("Q900001", provenance={"snapshot": "later"}))
    assert counts(import_titles(films.engine, bundle({k: v for k, v in NAMES.items() if k != "Q900004"}))) == (0, 0, 3)
    with pytest.raises(ValueError, match="no approved film of wikidata came from the snapshot 'other'"):
        import_titles(films.engine, bundle(snapshot="other"))


@pytest.mark.parametrize("use", ["store", "display"])
def test_both_storing_and_showing_have_to_be_allowed(films, use):
    decide(films.engine, "wikidata", [use], allowed=False, basis="b", decided_by="r")
    with pytest.raises(NotPermitted, match=f"wikidata has no permission for '{use}'"):
        import_titles(films.engine, bundle())
    assert rows(films) == {}
    decide(films.engine, "wikidata", [use], allowed=True, basis="b", decided_by="r")
    assert counts(import_titles(films.engine, bundle())) == (4, 0, 0)


def test_if_the_database_refuses_one_row_none_is_stored(films):
    films.sql("CREATE FUNCTION refuse() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN RAISE 'no room' USING ERRCODE = "
              "'check_violation'; END $$")
    films.sql("CREATE TRIGGER refuse BEFORE INSERT ON localized_titles FOR EACH ROW "
              "WHEN (NEW.item_key = 'movie:wikidata:Q900004') EXECUTE FUNCTION refuse()")
    try:
        with pytest.raises(IntegrityError, match="no room"):
            import_titles(films.engine, bundle())
        assert rows(films) == {}
    finally:
        films.sql("DROP FUNCTION refuse CASCADE")
    assert counts(import_titles(films.engine, bundle())) == (4, 0, 0)


def test_two_imports_at_once_both_finish(films):
    other = {name: (en, zh) for name, (zh, en) in NAMES.items()}
    reports = []
    threads = [threading.Thread(target=lambda b=b: reports.append(import_titles(films.engine, b)))
               for b in (bundle(), bundle(other), bundle(), bundle(other))]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(20)
    assert len(reports) == 4 and sum(report.inserted for report in reports) == 4
    assert rows(films) in (NAMES, other)


@pytest.mark.parametrize("values, rule", [
    ("'wikidata', 's', ' ', NULL", "title_zh_cn"), ("'wikidata', 's', NULL, ''", "title_en"),
    ("'wikidata', 's', repeat('x', 301), NULL", "title_zh_cn"), ("'wikidata', 's', NULL, repeat('x', 301)", "title_en"),
    ("'Wikidata', 's', NULL, NULL", "source"), ("'wikidata', ' ', NULL, NULL", "snapshot"),
    ("'movielens-32m', 's', NULL, NULL", "research"),
])
def test_the_database_has_the_same_rules(films, values, rule):
    with pytest.raises(IntegrityError, match=f"ck_localized_titles_{rule}"):
        films.sql("INSERT INTO localized_titles (item_key, from_revision, source, snapshot, title_zh_cn, title_en) "
                  f"VALUES ('movie:wikidata:Q900001', 0, {values})")


def test_a_film_has_one_current_name_and_revisions_are_not_rewritten(named):
    with pytest.raises(IntegrityError, match="uq_localized_titles_current"):
        named.sql("INSERT INTO localized_titles (item_key, from_revision, source, snapshot) "
                  "VALUES ('movie:wikidata:Q900001', 0, 'wikidata', 's')")
    with pytest.raises(IntegrityError, match="ck_localized_titles_to_revision"):
        named.sql("UPDATE localized_titles SET to_revision = from_revision")
    for statement in ("UPDATE title_revisions SET source = 'x' WHERE revision = 1", "DELETE FROM title_revisions",
                      "TRUNCATE title_revisions CASCADE"):
        with pytest.raises(DBAPIError, match=r"(UPDATE|DELETE|TRUNCATE) on title_revisions is not allowed"):
            named.sql(statement)


# Removal

def test_removing_leaves_no_name_and_needs_no_permission(named):
    import_titles(named.engine, bundle({**NAMES, "Q900001": ("回声城", "Echo City")}))  # Earlier names go as well.
    decide(named.engine, "wikidata", ["store", "display"], allowed=False, basis="b", decided_by="r")
    report = next(r for r in overview(named.engine) if r["source"] == "wikidata")
    assert report["in_use"]["titles"] == 4 and "titles" in report["not_permitted"]
    assert remove_titles(named.engine, "synthetic") == 0
    assert remove_titles(named.engine, "wikidata") == 4
    for (table,) in named.sql("SELECT table_name FROM information_schema.tables WHERE table_schema = 'public'"):
        assert named.sql(f"SELECT count(*) FROM {table} t WHERE t::text ~ '回声之城|City of Echoes'") == [(0,)], table
    assert named.sql("SELECT action, source FROM title_revisions WHERE revision = 3") == [("remove", "wikidata")]
    assert remove_titles(named.engine, "wikidata") == 0
    assert named.sql("SELECT max(revision) FROM title_revisions") == [(3,)]
    assert next(r for r in overview(named.engine) if r["source"] == "wikidata")["in_use"]["titles"] == 0


def test_the_names_go_with_their_film(named):
    named.sql("DELETE FROM catalog_entries WHERE item_key = 'movie:wikidata:Q900001'", purge=True)
    named.sql("DELETE FROM media_items WHERE item_key = 'movie:wikidata:Q900001'")
    assert rows(named) == {name: names for name, names in NAMES.items() if name != "Q900001"}


# Lookup

def test_the_answer_has_both_names_and_no_poster(ask):
    response = ask(*NAMES)
    assert response.status_code == 200
    assert response.json() == {"items": [shown(name) for name in NAMES]}
    assert response.headers["cache-control"] == "no-store" and "set-cookie" not in response.headers


def test_the_order_is_that_of_the_first_mention_without_the_unknown(ask):
    assert listed(ask("Q900004", "Q1", "Q900002", "Q900004", "Q900001", "Q900002")) == ["Q900004", "Q900002", "Q900001"]
    assert ask("Q1", "Q2").json() == {"items": []}


def test_a_film_without_names_is_not_there_and_one_known_to_have_none_is(films, ask):
    films.publish(film("Q900005"))
    assert ask("Q900005", "Q900004").json() == {"items": [shown("Q900004")]}


def test_a_film_is_left_out_as_soon_as_it_is_withdrawn(films, ask):
    withdraw(films.engine, basis="b", items=[key("Q900001")])
    assert listed(ask("Q900001", "Q900002")) == ["Q900002"]
    approve(films.engine, basis="b", items=[key("Q900001")])
    assert ask("Q900001").json() == {"items": [shown("Q900001")]}


@pytest.mark.parametrize("use", ["store", "display"])
def test_nothing_is_shown_once_a_permission_was_taken_back(films, ask, use):
    decide(films.engine, "wikidata", [use], allowed=False, basis="b", decided_by="r")
    assert ask(*NAMES).json() == {"items": []}
    assert len(rows(films)) == 4  # Nothing was deleted: that is up to somebody.
    decide(films.engine, "wikidata", [use], allowed=True, basis="b", decided_by="r")
    assert listed(ask(*NAMES)) == [*NAMES]


@pytest.mark.parametrize("terms", [Terms(max_age_days=30), Terms(notice="from X")])
def test_a_permission_with_a_condition_nobody_meets_shows_nothing(films, ask, terms):
    decide(films.engine, "wikidata", ["display"], allowed=True, basis="b", decided_by="r", terms=terms)
    assert ask(*NAMES).json() == {"items": []}


def test_a_permission_ends_by_itself(films, ask):
    today = datetime.now(timezone.utc).date()
    decide(films.engine, "wikidata", ["display"], allowed=True, basis="b", decided_by="r", terms=Terms(valid_until=today))
    assert listed(ask(*NAMES)) == [*NAMES]
    films.sql("INSERT INTO source_permissions (source, use, allowed, basis, decided_by, valid_until) "
              "VALUES ('wikidata', 'display', true, 'b', 'r', :day)", day=today - timedelta(days=2))
    assert ask(*NAMES).json() == {"items": []}


def test_no_decision_means_no(films, ask):
    films.sql("DELETE FROM source_permissions WHERE source = 'wikidata'", purge=True)
    assert ask(*NAMES).json() == {"items": []}


def test_being_allowed_to_use_pictures_does_not_bring_any(films, ask):
    decide(films.engine, "wikidata", ["image"], allowed=True, basis="invented", decided_by="r")
    assert ask("Q900001").json() == {"items": [shown("Q900001")]}


def test_fifty_films_are_one_read(shop):
    names = {f"Q{n}": (f"片{n}", None) for n in range(1, 51)}
    shop.publish(*map(film, names))
    import_titles(shop.engine, bundle(names))
    app, statements, read_only = shop.boot(), [], []

    def note(connection, cursor, statement, *_):
        statements.append(statement)
        read_only.append(cursor.connection.read_only)

    with TestClient(app) as http:
        event.listen(app.state.database, "before_cursor_execute", note)
        response = http.post("/api/v2/presentations/lookup", json={"item_keys": [key(name) for name in reversed(names)]})
    assert listed(response) == [*reversed(names)]
    assert sum("localized_titles" in s for s in statements) == 1 and len(statements) == 3, statements
    assert statements[0] == "SET LOCAL statement_timeout = '2s'" and all(read_only)
    assert not any(word in s for s in statements for word in ("INSERT", "UPDATE", "DELETE", "sessions", "LOCK"))


# What it must not touch

def everything(shop):
    """All that is stored but the names, including which transaction wrote it."""
    return {table: shop.sql(f"SELECT xmin::text, t::text FROM {table} t ORDER BY 2") for (table,) in shop.sql(
        "SELECT table_name FROM information_schema.tables WHERE table_schema = 'public' "
        "AND table_name NOT IN ('localized_titles', 'title_revisions') ORDER BY 1")}


def test_a_session_is_the_same_before_and_after(films):
    with TestClient(films.boot()) as http:
        def post(path, **body):
            return http.post(f"/api/v2/{path}", json=body).json()

        listed_first = post("recommend", request_id="r", state_version=0, limit=10,
                            filters={"domain": "movie", "themes": []})
        liked = listed_first["items"][1]["item_key"]
        post("feedback", event_id="e", state_version=1, action="like", item_key=liked,
             snapshot_id=listed_first["snapshot_id"])
        before, stored = http.get("/api/v2/session?include=feedback").json(), everything(films)
        assert (before["state_version"], before["feedback"]["liked_item_keys"]) == (2, [liked])

        import_titles(films.engine, bundle())
        assert everything(films) == stored
        found = post("presentations/lookup", item_keys=[item["item_key"] for item in before["items"]])
        assert len(found["items"]) == len(before["items"]) == 4
        assert http.get("/api/v2/session?include=feedback").json() == before
        remove_titles(films.engine, "wikidata")
        after = everything(films)
        # Only reading the session leaves a trace, which is when it was last seen.
        assert {table for table in after if after[table] != stored[table]} <= {"sessions"}
        # Not even the next list knows the names. It shows the title it always had.
        import_titles(films.engine, bundle())
        again = post("recommend", request_id="r2", state_version=2, limit=10, filters={"domain": "movie", "themes": []})
        assert [(i["item_key"], i["title"], i["score"]) for i in again["items"]] == [
            (i["item_key"], i["title"], i["score"]) for i in listed_first["items"]]


def test_a_lookup_ignores_the_session_cookie(films, ask):
    before = films.sql("SELECT count(*) FROM sessions")
    ask("Q900001")
    assert films.sql("SELECT count(*) FROM sessions") == before


def test_no_ranking_or_text_is_made_from_the_names(films, tmp_path):
    from app.catalog.quality import quality
    from app.catalog.texts import export_texts

    def seen(name):
        export_texts(films.engine, tmp_path / name)
        return films.catalog().candidates("movie"), quality(films.engine), (tmp_path / name).read_text("utf-8")

    approve(films.engine, basis="b", source="wikidata", semantic_fields=["title", "genres"], allow_export=True)
    before, stored = seen("before"), everything(films)
    assert "旧名Q900001" in before[2]
    import_titles(films.engine, bundle())
    assert seen("after") == before and everything(films) == stored


# When it cannot answer

def test_it_fails_alone_and_soon(named):
    """A lock on the names, such as that of a migration, does not hold up anything else."""
    app, answers = named.boot(), []
    with TestClient(app) as http:
        def look():
            start = time.perf_counter()
            response = http.post("/api/v2/presentations/lookup", json={"item_keys": [key("Q900001")]})
            answers.append((response, time.perf_counter() - start))

        threads = [threading.Thread(target=look) for _ in range(25)]  # More than the pool has connections.
        with named.engine.begin() as other:
            other.exec_driver_sql("LOCK TABLE localized_titles IN ACCESS EXCLUSIVE MODE")
            for thread in threads:
                thread.start()
            time.sleep(0.5)
            start, before = time.perf_counter(), len(answers)
            recommended = http.post("/api/v2/recommend", json={
                "request_id": "r", "state_version": 0, "limit": 5, "filters": {"domain": "movie", "themes": []}})
            waited = time.perf_counter() - start
            # Nothing is judged before all of them have ended: a failure must not leave any behind.
            for thread in threads:
                thread.join(20)
        assert recommended.status_code == 200 and len(recommended.json()["items"]) == 4
        assert waited < 1.4 and before == 0
        assert len(answers) == 25
        for response, seconds in answers:
            assert (response.status_code, response.json()["error"]["code"]) == (503, "SERVICE_UNAVAILABLE")
            assert seconds < 5.5
        assert listed(http.post("/api/v2/presentations/lookup", json={"item_keys": [key("Q900001")]})) == ["Q900001"]


# Command line

def test_command_line(films, monkeypatch, capsys, tmp_path):
    from app.db.__main__ import main
    monkeypatch.setenv("PRISM_DATABASE_URL", films.url.render_as_string(hide_password=False))

    def run(*args):
        code = main(list(args))
        return code, json.loads(capsys.readouterr().out)

    file = tmp_path / "titles-v1.json"
    file.write_bytes(b"\xef\xbb\xbf" + bundle())  # PowerShell 5 writes this mark.
    digest = hashlib.sha256(file.read_bytes()).hexdigest()
    with pytest.raises(SystemExit, match="Nothing was written: .* has another SHA-256"):
        main(["import-titles", str(file), "--sha256", "0" * 64])
    assert run("import-titles", str(file), "--sha256", digest.upper()) == (0, {
        "source": "wikidata", "snapshot": SNAPSHOT, "total": 4, "inserted": 4, "updated": 0, "unchanged": 0,
        "both": 1, "cn_only": 1, "en_only": 1, "missing": 1})
    assert run("remove-titles", "--source", "wikidata") == (0, {"source": "wikidata", "removed": 4})
    file.write_bytes(bundle({"Q900001": NAMES["Q900001"]}))
    with pytest.raises(SystemExit, match="Nothing was written: the films are not the same; 3 approved"):
        main(["import-titles", str(file)])
    decide(films.engine, "wikidata", ["display"], allowed=False, basis="b", decided_by="r")
    with pytest.raises(SystemExit, match="Nothing was written: wikidata has no permission for 'display'"):
        main(["import-titles", str(file)])
    with pytest.raises(SystemExit) as stopped:
        main(["remove-titles"])
    assert stopped.value.code == 2
    with pytest.raises(SystemExit, match="Cannot read"):
        main(["import-titles", str(tmp_path / "missing.json")])


def test_a_whole_catalogue_of_5000(shop):
    names = {f"Q{n}": (f"片{n}" if n % 3 else None, f"Film {n}" if n % 5 else None) for n in range(1, 5001)}
    shop.publish(*map(film, names))
    report = import_titles(shop.engine, bundle(names))
    assert counts(report) == (5000, 0, 0)
    assert (report.both, report.cn_only, report.en_only, report.missing) == (2667, 667, 1333, 333)
    assert counts(import_titles(shop.engine, bundle(names))) == (0, 0, 5000)
    assert rows(shop) == names
    assert parse_titles(bundle(names)).items[4999].item_key == key("Q5000")
