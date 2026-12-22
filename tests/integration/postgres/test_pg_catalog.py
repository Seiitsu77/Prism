"""Catalogue import against PostgreSQL. Every record here is invented."""
import json
import threading
from datetime import datetime, timezone

import pytest
from sqlalchemy.exc import DBAPIError

FULL = {
    "schema_version": 1, "item_key": "anime:synthetic:1", "domain": "anime", "source": "synthetic",
    "external_id": "1", "title": "光之匣", "original_title": "ひかりの匣", "alternative_titles": ["Box of Light"],
    "description": "自编简介", "genres": ["悬疑"], "themes": ["心理博弈", "群像"], "tags": ["谜题"],
    "creators": ["甲", {"name": "乙", "role": "导演"}], "studios": ["合成工作室"], "platforms": ["tv"],
    "release_year": 2024, "family_id": "f1", "quality_prior": 0.8, "popularity": 12.5, "rating_count": 3,
    "episodes": 12, "minutes": 24, "metadata_json": {"season": {"part": [1, None]}},
    "provenance": {"snapshot": "fixture-1", "retrieved_at": "2026-03-01T08:00:00+08:00", "license": "CC0-1.0",
                   "url": "https://example.invalid/1", "content_hash": "abc", "semantic_fields": ["title"]},
}


def media(number, **changes):
    return {"schema_version": 1, "item_key": f"anime:synthetic:{number}", "title": f"作品{number}",
            "provenance": {"snapshot": "fixture-1"}, **changes}


def related(relation, number):
    return {"relation": relation, "item_key": f"anime:synthetic:{number}"}


@pytest.fixture
def load(database, sql):
    """Imports records, and removes them again after the test."""
    from app.catalog.importer import import_records
    from app.db import make_engine
    engine = make_engine(database)
    yield lambda *records, **options: import_records(engine, [json.dumps(r) for r in records], **options)
    engine.dispose()
    sql("DELETE FROM media_items WHERE source = 'synthetic'")


@pytest.fixture
def stored(sql):
    def rows(table="media_items", order="item_key"):
        where = "source = 'synthetic'"
        return [dict(r._mapping) for r in sql(f"SELECT * FROM {table} WHERE {where} ORDER BY {order}")]
    return rows


def counts(report):
    return report.inserted, report.updated, report.unchanged


def links(sql):
    return {tuple(r) for r in sql("SELECT from_item_key, relation, to_item_key FROM media_relations")}


def test_every_field_can_be_read_back(load, stored):
    report = load(FULL)
    assert (report.total, report.written, counts(report), report.rejected) == (1, True, (1, 0, 0), ())
    [row] = stored()
    assert {name: row[name] for name in FULL} == FULL
    [origin] = stored("media_sources")
    assert origin == {"item_key": "anime:synthetic:1", "source": "synthetic", "external_id": "1",
                      "url": "https://example.invalid/1", "license": "CC0-1.0", "content_hash": "abc",
                      "retrieved_at": datetime(2026, 3, 1, tzinfo=timezone.utc)}


def test_missing_metadata_stays_unknown(load, stored):
    load(media(1))
    [row] = stored()
    assert {k for k, v in row.items() if v is None} == {
        "original_title", "description", "release_year", "family_id", "quality_prior", "popularity",
        "rating_count", "episodes", "minutes"}
    assert row["provenance"] == {"snapshot": "fixture-1"}
    assert stored("media_sources") == []  # The import time is not passed off as the time of retrieval.


def test_importing_again_changes_nothing(load, stored, sql):
    batch = [{**FULL, "relations": [related("sequel_of", 2)]}, media(2)]
    versions = "SELECT 1, xmin::text FROM media_items UNION ALL SELECT 2, xmin::text FROM media_sources " \
               "UNION ALL SELECT 3, xmin::text FROM media_relations ORDER BY 1, 2"
    load(*batch)
    before = stored(), stored("media_sources"), links(sql), sql(versions)
    report = load(*reversed(batch))
    assert (counts(report), report.relations_added, report.relations_removed) == ((0, 0, 2), 0, 0)
    assert (stored(), stored("media_sources"), links(sql), sql(versions)) == before


def test_a_new_snapshot_replaces_the_record_and_forgets_what_it_no_longer_says(load, stored):
    load(FULL, media(2))
    before = {row["item_key"]: row for row in stored()}
    report = load(media(1, title="光之匣 改", provenance={"snapshot": "fixture-2"}), media(3))
    assert counts(report) == (1, 1, 0)
    after = {row["item_key"]: row for row in stored()}
    changed = after["anime:synthetic:1"]
    assert (changed["title"], changed["provenance"]) == ("光之匣 改", {"snapshot": "fixture-2"})
    assert (changed["episodes"], changed["genres"], changed["metadata_json"]) == (None, [], {})
    assert changed["created_at"] == before["anime:synthetic:1"]["created_at"] < changed["updated_at"]
    assert stored("media_sources") == []  # The old snapshot's licence and date do not carry over.
    assert after["anime:synthetic:2"] == before["anime:synthetic:2"]  # Not mentioned, not touched.


def test_other_sources_of_an_item_are_left_alone(load, sql):
    load(FULL)
    sql("INSERT INTO media_sources (item_key, source, external_id, retrieved_at) "
        "VALUES ('anime:synthetic:1', 'elsewhere', '9', now())")
    load(media(1))
    assert sql("SELECT source FROM media_sources WHERE item_key = 'anime:synthetic:1'") == [("elsewhere",)]


def test_bad_records_are_reported_and_the_rest_is_stored(load, stored):
    batch = [media(1), media(2, episodes=0), media(3, research_only=True), media(1, title="另一个"),
             media(4, item_key="movie:movielens:4"), media(5)]
    report = load(*batch)
    assert (report.total, report.written, counts(report)) == (6, True, (2, 0, 0))
    assert [(r.number, r.reason) for r in report.rejected] == [
        (2, "invalid"), (3, "research_only"), (4, "duplicate"), (5, "research_only")]
    assert [row["title"] for row in stored()] == ["作品1", "作品5"]


def test_strict_stores_all_or_nothing(load, stored):
    report = load(media(1), media(2, episodes=0), strict=True)
    assert (report.written, counts(report), len(report.rejected)) == (False, (0, 0, 0), 1)
    assert stored() == []
    assert load(media(1), media(2), strict=True).inserted == 2


@pytest.mark.parametrize("table", ["media_items", "media_sources", "media_relations"])
def test_a_database_error_undoes_the_whole_batch(load, stored, sql, table):
    load(FULL)
    before = stored(), stored("media_sources"), links(sql)
    # Fails on the last row of the batch, or on the only row of the later steps.
    row = {"media_items": "NEW.item_key = 'anime:synthetic:3'"}.get(table, "true")
    sql(f"CREATE FUNCTION refuse() RETURNS trigger LANGUAGE plpgsql AS "
        f"$$ BEGIN IF {row} THEN RAISE EXCEPTION 'disk on fire'; END IF; RETURN NEW; END $$")
    sql(f"CREATE TRIGGER refuse BEFORE INSERT ON {table} FOR EACH ROW EXECUTE FUNCTION refuse()")
    batch = [media(1, title="改"), media(2), media(3, relations=[related("sequel_of", 2)],
                                                 provenance=FULL["provenance"])]
    try:
        with pytest.raises(DBAPIError, match="disk on fire"):
            load(*batch)
    finally:
        sql("DROP FUNCTION refuse CASCADE")
    assert (stored(), stored("media_sources"), links(sql)) == before
    assert counts(load(*batch)) == (2, 1, 0)


def test_unknown_relations_are_reported_and_never_guessed(load, stored, sql):
    report = load(media(1, relations=[
        related("sequel_of", 2),  # Comes later in the same batch.
        related("sequel_of", 404), related("Inspired by", 2), related("sequel_of", 1), "anime:synthetic:2",
        {"relation": "adaptation_of", "item_key": "not a key"},
    ]), media(2))
    assert counts(report) == (2, 0, 0) and report.rejected == ()
    assert [(s.number, s.relation, s.target.rpartition(":")[2], s.reason) for s in report.skipped_relations] == [
        (1, "sequel_of", "404", "unknown_target"), (1, "Inspired by", "2", "unknown_type"),
        (1, "sequel_of", "1", "self"), (1, None, "2", "no_type"), (1, "adaptation_of", "not a key", "unknown_target")]
    assert links(sql) == {("anime:synthetic:1", "sequel_of", "anime:synthetic:2")}
    assert len(stored()) == 2  # No placeholder was made up for the missing one.


def test_a_relation_is_stored_once_its_target_exists(load, sql):
    sequel = media(2, relations=[related("sequel_of", 1)])
    assert load(sequel).skipped_relations[0].reason == "unknown_target"
    load(media(1))
    report = load(sequel)
    assert (counts(report), report.relations_added, report.skipped_relations) == ((0, 0, 1), 1, ())


def test_relations_follow_the_latest_record_of_their_own_source(load, sql):
    load(media(1), media(2), media(3, relations=[related("sequel_of", 1), related("sequel_of", 2)]))
    sql("INSERT INTO media_relations (from_item_key, to_item_key, relation, source) "
        "VALUES ('anime:synthetic:3', 'anime:synthetic:1', 'adaptation_of', 'curator')")
    report = load(media(3, relations=[related("sequel_of", 2)]))
    assert (report.relations_added, report.relations_removed) == (0, 1)
    assert links(sql) == {("anime:synthetic:3", "sequel_of", "anime:synthetic:2"),
                          ("anime:synthetic:3", "adaptation_of", "anime:synthetic:1")}


def test_two_imports_in_opposite_order_do_not_deadlock(load, sql):
    # Each insert takes a while, so both imports are certain to hold one item when they ask for the other.
    sql("CREATE FUNCTION dawdle() RETURNS trigger LANGUAGE plpgsql AS "
        "$$ BEGIN PERFORM pg_sleep(0.3); RETURN NEW; END $$")
    sql("CREATE TRIGGER dawdle BEFORE INSERT ON media_items FOR EACH ROW EXECUTE FUNCTION dawdle()")
    batch, barrier, results = [media(1), media(2)], threading.Barrier(2), []

    def run(records):
        barrier.wait()
        results.append(counts(load(*records)))

    threads = [threading.Thread(target=run, args=(records,)) for records in (batch, batch[::-1])]
    try:
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
    finally:
        sql("DROP FUNCTION dawdle CASCADE")
    assert sorted(results) == [(0, 0, 2), (2, 0, 0)]


def test_a_batch_larger_than_the_parameter_limit(load):
    batch = [media(n, relations=[related("sequel_of", n - 1)] if n else []) for n in range(4000)]
    report = load(*batch)
    assert (report.inserted, report.relations_added, report.skipped_relations) == (4000, 3999, ())
    assert counts(load(*batch)) == (0, 0, 4000)


def test_command_line(database, monkeypatch, capsys, tmp_path, stored, load):
    from app.db.__main__ import main
    monkeypatch.setenv("PRISM_DATABASE_URL", database.render_as_string(hide_password=False))
    path = tmp_path / "records.jsonl"
    path.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in (FULL, media(2, minutes=0))), encoding="utf-8")
    assert main(["import", str(path), "--strict"]) == 1
    assert json.loads(capsys.readouterr().out)["written"] is False and stored() == []
    assert main(["import", str(path)]) == 1
    printed = json.loads(capsys.readouterr().out)
    assert (printed["inserted"], printed["rejected"][0]["item_key"]) == (1, "anime:synthetic:2")
    path.write_text(json.dumps(FULL), encoding="utf-8")
    assert main(["import", str(path)]) == 0
    assert json.loads(capsys.readouterr().out)["unchanged"] == 1
    with pytest.raises(SystemExit, match="Cannot read"):
        main(["import", str(tmp_path / "missing.jsonl")])
