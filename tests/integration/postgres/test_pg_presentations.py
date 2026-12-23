"""What is only shown to people: kept apart, and removed with its source. Every record here is invented."""
import json
from datetime import datetime, timezone

import pytest
from sqlalchemy.exc import IntegrityError

from app.catalog.permissions import NotPermitted, decide, overview
from app.catalog.presentations import import_presentations, remove_presentations


def film(number, **changes):
    return {"schema_version": 1, "item_key": f"movie:synthetic:{number}", "title": f"片{number}", "minutes": 90,
            "provenance": {"snapshot": "fixture-1"}, **changes}


def shown(number, source="synthetic", *, retrieved_at="2026-12-01T08:00:00Z", **changes):
    return {"schema_version": 1, "item_key": f"movie:synthetic:{number}", "source": source,
            "original_title": f"Film {number}", "original_language": "en", "release_year": 1999,
            "provenance": {"snapshot": "p-1", "retrieved_at": retrieved_at}, **changes}


@pytest.fixture
def load(shop):
    shop.load(film(1), film(2))

    def run(*records, **options):
        return import_presentations(shop.engine, [json.dumps(r) for r in records], **options)
    return run


def outcome(report):
    return report.inserted, report.updated, report.unchanged, [r.reason for r in report.rejected]


def rows(shop):
    return shop.sql("SELECT item_key, source, original_title, original_language, release_year "
                    "FROM media_presentations ORDER BY 1, 2")


def test_removing_a_source_leaves_nothing_of_it_and_all_of_the_others(shop, load):
    assert outcome(load(shown(1), shown(2), shown(1, "test", original_title="别的说法"))) == (3, 0, 0, [])
    before = overview(shop.engine)
    assert remove_presentations(shop.engine, "synthetic") == 2
    assert rows(shop) == [("movie:synthetic:1", "test", "别的说法", "en", 1999)]
    # Nowhere in the database: not one column of any table still has a word of it.
    tables = shop.sql("SELECT table_name FROM information_schema.tables WHERE table_schema = 'public'")
    for (table,) in tables:
        assert shop.sql(f"SELECT count(*) FROM {table} t WHERE t::text LIKE '%Film _%'") == [(0,)], table
    assert remove_presentations(shop.engine, "synthetic") == 0
    counts = [{r["source"]: r["in_use"]["presentations"] for r in found} for found in (before, overview(shop.engine))]
    assert [(c["synthetic"], c["test"]) for c in counts] == [(2, 1), (0, 1)]


def test_removing_needs_no_permission(shop, load):
    load(shown(1))
    decide(shop.engine, "synthetic", ["store", "display"], allowed=False, basis="b", decided_by="r")
    assert "presentations" in next(r for r in overview(shop.engine) if r["source"] == "synthetic")["not_permitted"]
    assert remove_presentations(shop.engine, "synthetic") == 1


@pytest.mark.parametrize("use", ["store", "display"])
def test_both_storing_and_showing_have_to_be_allowed(shop, load, use):
    other = {"store": "display", "display": "store"}[use]
    decide(shop.engine, "archive", [other], allowed=True, basis="b", decided_by="r")
    with pytest.raises(NotPermitted, match=f"archive has no permission for '{use}'"):
        load(shown(1), shown(1, "archive"))
    assert rows(shop) == []
    decide(shop.engine, "archive", [use], allowed=True, basis="b", decided_by="r")
    assert outcome(load(shown(1), shown(1, "archive"))) == (2, 0, 0, [])


def test_repeating_an_import_changes_nothing_and_a_newer_one_replaces(shop, load):
    load(shown(1), shown(2))
    before = shop.sql("SELECT xmin::text, * FROM media_presentations ORDER BY item_key")
    assert outcome(load(shown(2), shown(1))) == (0, 0, 2, [])
    assert shop.sql("SELECT xmin::text, * FROM media_presentations ORDER BY item_key") == before
    # What the source does not say any more is unknown again, not left over from before.
    newer = shown(1, original_title=None, release_year=None, retrieved_at="2026-12-02T08:00:00+08:00")
    assert outcome(load(newer, shown(2))) == (0, 1, 1, [])
    assert rows(shop)[0] == ("movie:synthetic:1", "synthetic", None, "en", None)
    assert shop.sql("SELECT retrieved_at, provenance FROM media_presentations WHERE item_key = 'movie:synthetic:1'") == [
        (datetime(2026, 12, 2, tzinfo=timezone.utc), newer["provenance"])]


@pytest.mark.parametrize("change", [
    {"original_title": None, "original_language": None, "release_year": None},
    {"original_title": " "},
    {"original_title": "x" * 301},
    {"original_language": "english"},
    {"original_language": "EN"},
    {"original_language": "zh_CN"},
    {"release_year": 1869},
    {"release_year": datetime.now(timezone.utc).year + 2},
    {"release_year": "1999"},
    {"source": "Synthetic"},
    {"source": None},
    {"item_key": "synthetic:1"},
    {"schema_version": 2},
    {"provenance": {"snapshot": "p-1"}},
    {"provenance": {"snapshot": "p-1", "retrieved_at": "2026-12-01T08:00:00"}},  # Whose eight o'clock?
    {"description": "a synopsis has a licence of its own"},
    {"poster_url": "https://example.org/1.jpg"},
])
def test_wrong_records_are_rejected_and_the_others_stored(shop, load, change):
    records = [shown(1, **change), shown(2)]
    assert outcome(load(*records, strict=True)) == (0, 0, 0, ["invalid"])
    assert rows(shop) == []
    assert outcome(load(*records)) == (1, 0, 0, ["invalid"])


@pytest.mark.parametrize("change", [
    {"original_language": "zh-Hant"}, {"original_language": "zh-CN"}, {"original_language": "yue"},
    {"original_language": "es-419"}, {"original_language": "zh-Hant-TW"}, {"release_year": 1870},
    {"release_year": datetime.now(timezone.utc).year + 1}, {"original_title": "x" * 300},
])
def test_unusual_but_right(load, change):
    assert outcome(load(shown(1, **change))) == (1, 0, 0, [])


def test_other_reasons_to_reject(shop, load):
    report = load(shown(1), shown(3), shown(1, original_title="again"), shown(2, "movielens"),
                  shown(2, provenance={"snapshot": "p", "retrieved_at": "2026-12-01T08:00:00Z", "dataset": "MovieLens"}),
                  shown(2, research_only=True))
    assert [(r.number, r.reason) for r in report.rejected] == [
        (2, "not_imported"), (3, "duplicate"), (4, "research_only"), (5, "research_only"), (6, "research_only")]
    assert (report.total, report.inserted, len(rows(shop))) == (6, 1, 1)
    assert load(json.loads("[1]")).rejected[0].reason == "invalid"


@pytest.mark.parametrize("values, rule", [
    ("'synthetic', NULL, NULL, NULL", "content"), ("'synthetic', ' ', NULL, NULL", "original_title"),
    ("'Synthetic', 'x', NULL, NULL", "source"), ("'movielens-32m', 'x', NULL, NULL", "research"),
])
def test_the_database_refuses_it_too(shop, load, values, rule):
    with pytest.raises(IntegrityError, match=f"ck_media_presentations_{rule}"):
        shop.sql("INSERT INTO media_presentations (item_key, source, original_title, original_language, release_year, "
                 f"provenance, retrieved_at) VALUES ('movie:synthetic:1', {values}, '{{}}', now())")


def test_recommendations_do_not_depend_on_it(library):
    """Neither a list, nor a text, nor the hash of a text."""
    shop = library.shop
    library.publish(library.record("m1"), library.record("m2"))
    library.embed((library.record("m1"), [1, 0, 0]))

    def state():
        from app.catalog.quality import quality
        return (shop.catalog().candidates("movie"), library.stored(), quality(shop.engine),
                shop.sql("SELECT * FROM catalog_entries ORDER BY item_key"), shop.sql("SELECT * FROM media_items ORDER BY 1"))

    before = state()
    lines = [json.dumps({**shown(1), "item_key": "movie:synthetic:m1"})]
    assert import_presentations(shop.engine, lines).inserted == 1
    assert state() == before


def test_it_goes_with_its_item(shop, load):
    load(shown(1), shown(2))
    shop.sql("DELETE FROM media_items WHERE item_key = 'movie:synthetic:1'")
    assert [row[0] for row in rows(shop)] == ["movie:synthetic:2"]


def test_command_line(shop, load, monkeypatch, capsys, tmp_path):
    from app.db.__main__ import main
    monkeypatch.setenv("PRISM_DATABASE_URL", shop.url.render_as_string(hide_password=False))

    def run(*args):
        code = main(list(args))
        return code, json.loads(capsys.readouterr().out)

    path = tmp_path / "shown.jsonl"
    path.write_text("\n".join(map(json.dumps, (shown(1), shown(3)))), encoding="utf-8")
    code, report = run("import-presentations", str(path), "--strict")
    assert (code, report["written"], report["rejected"][0]["reason"]) == (1, False, "not_imported")
    code, report = run("import-presentations", str(path))
    assert (code, report["written"], report["inserted"]) == (1, True, 1)
    path.write_text(json.dumps(shown(2)), encoding="utf-8")
    assert run("import-presentations", str(path))[0] == 0
    assert run("remove-presentations", "--source", "synthetic") == (0, {"source": "synthetic", "removed": 2})
    with pytest.raises(SystemExit) as stopped:
        main(["remove-presentations"])
    assert stopped.value.code == 2
    with pytest.raises(SystemExit, match="Cannot read"):
        main(["import-presentations", str(tmp_path / "missing.jsonl")])
