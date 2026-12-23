"""Only reviewed records may be recommended. Every record here is invented."""
import json
import threading

import pytest
from sqlalchemy import event
from sqlalchemy.exc import DBAPIError, IntegrityError

from app.catalog.approval import approve, overview, withdraw
from backend.domains.catalog import SyntheticCatalogAdapter


def film(number, **changes):
    return {"schema_version": 1, "item_key": f"movie:synthetic:{number}", "title": f"片{number}", "minutes": 90,
            "quality_prior": 0.5, "provenance": {"snapshot": "fixture-1"}, **changes}


def served(shop):
    found = shop.catalog().candidates("movie")
    return {m.item_key.rpartition(":")[2]: m.title for m in found.items}


def revisions(shop):
    return shop.sql("SELECT revision, action, basis FROM catalog_revisions ORDER BY revision")


def test_importing_makes_nothing_eligible(shop):
    report = shop.load(film(1))
    assert (report.inserted, report.approval, served(shop)) == (1, None, {})
    assert approve(shop.engine, source="synthetic", basis="自编数据").added == 1
    assert served(shop) == {"1": "片1"}
    assert revisions(shop) == [(0, "create", "empty catalogue"), (1, "approve", "自编数据")]


def test_a_record_cannot_vouch_for_itself(shop):
    claims = {"approved": True, "eligible": True, "reviewed": "yes", "research_only": False, "basis": "trust me"}
    shop.load(film(1, provenance={"snapshot": "fixture-1", **claims}, metadata_json=claims))
    assert served(shop) == {}
    from app.catalog.importer import import_records
    for name, value in claims.items():
        if name != "research_only":
            rejected = import_records(shop.engine, [json.dumps(film(2, **{name: value}))]).rejected
            assert rejected[0].reason == "invalid"


def test_what_was_reviewed_is_served_until_a_newer_version_is_reviewed(shop):
    shop.publish(film(1), film(2))
    shop.load(film(1, title="未审核的新标题"), film(3))
    assert served(shop) == {"1": "片1", "2": "片2"}
    report = approve(shop.engine, source="synthetic", basis="second look")
    assert (report.revision, report.added, report.updated, report.unchanged) == (2, 1, 1, 1)
    assert served(shop) == {"1": "未审核的新标题", "2": "片2", "3": "片3"}
    # Both versions are kept, each with the revisions it was served in.
    assert shop.sql("SELECT from_revision, to_revision, record ->> 'title' FROM catalog_entries "
                    "WHERE item_key = 'movie:synthetic:1' ORDER BY 1") == [(1, 2, "片1"), (2, None, "未审核的新标题")]


def test_approving_the_same_content_again_changes_nothing(shop):
    shop.publish(film(1), film(2, relations=[{"relation": "sequel_of", "item_key": "movie:synthetic:1"}]))
    before = shop.sql("SELECT xmin::text, * FROM catalog_entries ORDER BY item_key")
    report = approve(shop.engine, source="synthetic", basis="again")
    assert (report.revision, report.added, report.updated, report.unchanged) == (1, 0, 0, 2)
    assert shop.sql("SELECT xmin::text, * FROM catalog_entries ORDER BY item_key") == before
    assert len(revisions(shop)) == 2


def test_a_changed_relation_or_permission_is_a_new_version(shop):
    shop.publish(film(1), film(2))
    shop.load(film(2, relations=[{"relation": "sequel_of", "item_key": "movie:synthetic:1"}]))
    assert approve(shop.engine, source="synthetic", basis="relation").updated == 1
    assert approve(shop.engine, items=["movie:synthetic:1"], basis="cleared", semantic_fields=["title"]).updated == 1
    media = {m.external_id: m for m in shop.catalog().candidates("movie").items}
    assert media["2"].relations == ("movie:synthetic:1",)
    assert (media["1"].semantic_text, media["2"].semantic_text) == ("title: 片1", None)


def test_only_the_selection_is_approved(shop):
    shop.load(film(1), film(2, provenance={"snapshot": "fixture-2"}), film(1, item_key="movie:test:1"))
    assert approve(shop.engine, source="synthetic", snapshot="fixture-2", basis="b").added == 1
    assert set(served(shop)) == {"2"}
    report = approve(shop.engine, items=["movie:synthetic:1", "movie:synthetic:404"], basis="b")
    assert (report.added, [(r.item_key, r.reason) for r in report.refused]) == (
        1, [("movie:synthetic:404", "not imported")])
    assert approve(shop.engine, source="synthetic", basis="b").added == 0  # movie:test:1 is another source.
    with pytest.raises(ValueError, match="select a source or items"):
        approve(shop.engine, basis="everything")


def test_a_takedown_survives_the_next_bulk_approval(shop):
    shop.publish(film(1), film(2))
    assert withdraw(shop.engine, items=["movie:synthetic:1"], basis="rights holder asked").withdrawn == 1
    assert served(shop) == {"2": "片2"}
    assert withdraw(shop.engine, items=["movie:synthetic:1"], basis="again").withdrawn == 0

    shop.load(film(1, title="新版本"))
    for report in (approve(shop.engine, source="synthetic", basis="weekly"),
                   shop.load(film(1, title="新版本"), film(2), approve="weekly").approval):
        assert [r.item_key for r in report.refused] == ["movie:synthetic:1"] and "withdrawn" in report.refused[0].reason
        assert served(shop) == {"2": "片2"}
    assert approve(shop.engine, items=["movie:synthetic:1"], basis="settled").added == 1
    assert served(shop) == {"1": "新版本", "2": "片2"}
    assert withdraw(shop.engine, source="synthetic", basis="licence ended").withdrawn == 2
    assert served(shop) == {}


def test_a_record_marked_for_a_closer_look_is_only_approved_by_name(shop):
    """The marks come from the acquisition, by way of the adapter. A person looks at each of these films."""
    marked = {"snapshot": "fixture-1", "review": ["P921 Q1 a difficult subject", "P136 Q2 another"]}
    records = film(1, provenance=marked), film(2), film(3, provenance={"snapshot": "fixture-1", "review": []})
    reports = [shop.load(*records, approve="weekly").approval, approve(shop.engine, source="synthetic", basis="weekly"),
               approve(shop.engine, source="synthetic", snapshot="fixture-1", basis="weekly")]
    for report in reports:
        assert [r.item_key for r in report.refused] == ["movie:synthetic:1"]
        assert report.refused[0].reason == ("to be looked at first (P921 Q1 a difficult subject; P136 Q2 another); "
                                            "name it to approve it")
        assert set(served(shop)) == {"2", "3"}
    assert approve(shop.engine, items=["movie:synthetic:1"], basis="looked at it").added == 1
    assert set(served(shop)) == {"1", "2", "3"}
    # That decision was about this version. It stays, and a new version is looked at again.
    assert approve(shop.engine, source="synthetic", basis="weekly").unchanged == 3
    shop.load(film(1, title="新版本", provenance=marked))
    report = approve(shop.engine, source="synthetic", basis="weekly")
    assert ([r.item_key for r in report.refused], served(shop)["1"]) == (["movie:synthetic:1"], "片1")


@pytest.mark.parametrize("review", ["just a text", {"a": 1}, 7, True, [None], ["x" * 9000]])
def test_a_mark_of_another_form_is_a_mark_as_well(shop, review):
    shop.load(film(1, provenance={"snapshot": "fixture-1", "review": review}))
    [refused] = approve(shop.engine, source="synthetic", basis="weekly").refused
    assert "to be looked at first" in refused.reason and len(refused.reason) < 300 and served(shop) == {}


INSERT = ("INSERT INTO media_items (item_key, domain, source, external_id, title, creators, provenance, schema_version) "
          "VALUES (:k, split_part(:k, ':', 1), split_part(:k, ':', 2), split_part(:k, ':', 3), 'x', "
          "CAST(:c AS jsonb), CAST(:p AS jsonb), 1)")


@pytest.mark.parametrize("key, provenance", [
    ("movie:movielens:1", {"snapshot": "s"}), ("movie:MovieLens-32m:1", {"snapshot": "s"}),
    ("movie:synthetic:1", {"snapshot": "s", "research_only": True}),
    ("movie:synthetic:1", {"snapshot": "ml", "dataset": "movielens-32m"}),
])
def test_research_records_are_refused_even_if_they_got_into_the_table(shop, key, provenance):
    shop.sql(INSERT, k=key, c="[]", p=json.dumps(provenance))
    shop.load(film(9))
    report = approve(shop.engine, items=[key, "movie:synthetic:9"], basis="by mistake")
    assert (report.added, [r.item_key for r in report.refused]) == (1, [key])
    assert "research" in report.refused[0].reason
    assert set(served(shop)) == {"9"}


@pytest.mark.parametrize("key, record", [("movie:movielens:1", {}), ("movie:x:1", {"research_only": True})])
def test_the_database_itself_keeps_research_records_out(shop, key, record):
    shop.sql(INSERT, k=key, c="[]", p='{"snapshot": "s"}')
    record = {"item_key": key, "domain": "movie", "episodes": None, "minutes": None, **record}
    with pytest.raises(IntegrityError, match="ck_catalog_entries_research"):
        shop.sql("INSERT INTO catalog_entries (item_key, from_revision, domain, labels, record) "
                 "VALUES (:k, 0, 'movie', '{}', CAST(:r AS jsonb))", k=key, r=json.dumps(record))


def test_records_that_cannot_be_represented_are_refused_one_by_one(shop):
    shop.publish(film(1))
    shop.sql(INSERT, k="movie:synthetic:2", c='[{"role": "导演"}]', p='{"snapshot": "s"}')
    shop.sql(INSERT, k="movie:synthetic:3", c="[]", p="{}")
    shop.load(film(4), film(1, creators=[None]))
    report = approve(shop.engine, source="synthetic", basis="b")
    assert {r.item_key[-1]: r.reason for r in report.refused} == {
        "1": "creator without a name", "2": "creator without a name", "3": "provenance without a snapshot"}
    # An item whose new version is refused goes on with the version that was reviewed.
    assert served(shop) == {"1": "片1", "4": "片4"}


def test_an_approved_version_cannot_be_rewritten(shop):
    shop.publish(film(1))
    withdraw(shop.engine, items=["movie:synthetic:1"], basis="b")
    shop.publish(film(2))
    for change in ("record = record || '{\"title\": \"x\"}'", "labels = '{x}'", "semantic_fields = '{title}'",
                   "to_revision = NULL", "to_revision = to_revision", "to_revision = 3, minutes = NULL"):
        with pytest.raises(DBAPIError, match="approved versions never change"):
            shop.sql(f"UPDATE catalog_entries SET {change}")
    for statement in ("DELETE FROM catalog_entries", "TRUNCATE catalog_entries", "DELETE FROM catalog_revisions",
                      "UPDATE catalog_revisions SET basis = 'x'", "TRUNCATE catalog_revisions CASCADE"):
        with pytest.raises(DBAPIError, match="the table is append-only"):
            shop.sql(statement)
    with pytest.raises(IntegrityError):  # Still served, or at least part of the record.
        shop.sql("DELETE FROM media_items WHERE item_key = 'movie:synthetic:1'")


def test_the_modules_own_export_can_be_imported_and_served(shop):
    media = SyntheticCatalogAdapter().normalize(
        {"item_key": "movie:synthetic:1", "title": " Cafe\u0301  noir ", "genres": ["悬疑"], "minutes": 0,
         "creators": ["甲"], "relations": ["anime:synthetic:7"], "metadata_json": '{"b": 1, "a": 2.5}'}, snapshot="v1")
    shop.publish(json.loads(json.dumps(media.to_database_record())))
    [read] = shop.catalog().candidates("movie").items
    # Zero minutes meant unknown, and the record's own semantic permissions are not taken over.
    assert (read.title, read.minutes, read.relations, read.metadata_json) == (
        "Café noir", None, ("anime:synthetic:7",), '{"a": 2.5, "b": 1}')
    assert (media.semantic_text is None, read.semantic_text is None) == (False, True)


def test_approvals_at_the_same_time_get_revisions_of_their_own(shop):
    shop.load(*(film(n) for n in range(8)))
    barrier, results = threading.Barrier(8), []

    def run(number):
        barrier.wait()
        results.append(approve(shop.engine, items=[f"movie:synthetic:{number}"], basis=str(number)).revision)

    threads = [threading.Thread(target=run, args=(n,)) for n in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert sorted(results) == list(range(1, 9)) and len(served(shop)) == 8


def test_a_failing_approval_leaves_nothing_behind(shop):
    shop.publish(film(1))
    shop.load(film(1, title="改"), film(2))
    with pytest.raises(IntegrityError):
        approve(shop.engine, source="synthetic", basis=" ")
    with pytest.raises(IntegrityError):  # The import is part of the same transaction.
        shop.load(film(3), approve="")
    assert (served(shop), len(revisions(shop))) == ({"1": "片1"}, 2)
    assert shop.sql("SELECT count(*) FROM media_items") == [(2,)]


def test_more_items_than_one_batch(shop):
    report = shop.publish(*(film(n) for n in range(2500)))
    assert (report.revision, report.added) == (1, 2500)
    assert len(served(shop)) == 2500
    assert approve(shop.engine, source="synthetic", basis="b").unchanged == 2500


def test_a_large_import_is_reviewed_in_batches(shop):
    """All keys in one condition made the database compare every row with every key, until it timed out."""
    seen = []

    def listen(_connection, _cursor, statement, values, *_):
        if "served_record" in statement:
            seen.append(len(values["items"]))

    event.listen(shop.engine, "before_cursor_execute", listen)
    assert shop.publish(*(film(n) for n in range(2500))).added == 2500
    assert seen == [1000, 1000, 500]


def test_command_line(shop, monkeypatch, capsys, tmp_path):
    from app.db.__main__ import main
    monkeypatch.setenv("PRISM_DATABASE_URL", shop.url.render_as_string(hide_password=False))

    def run(*args):
        code = main(list(args))
        return code, json.loads(capsys.readouterr().out)

    path = tmp_path / "records.jsonl"
    path.write_text("\n".join(json.dumps(r) for r in (film(1), film(2, creators=[None]))), encoding="utf-8")
    assert run("import", str(path))[1]["approval"] is None
    code, report = run("approve", "--source", "synthetic", "--basis", "自编数据")
    assert (code, report["added"], report["refused"][0]["item_key"]) == (1, 1, "movie:synthetic:2")
    assert run("catalog")[1]["sources"] == [{"domain": "movie", "source": "synthetic", "imported": 2, "served": 1}]
    assert run("withdraw", "--item", "movie:synthetic:1", "--basis", "b") == (0, {"revision": 2, "withdrawn": 1})
    assert run("import", str(path), "--approve", "b")[0] == 1
    assert overview(shop.engine)["revision"] == 2
    for wrong in (["approve", "--source", "synthetic"], ["approve", "--basis", "b"], ["withdraw", "--basis", "b"],
                  ["approve", "--source", "synthetic", "--basis", " "], ["import", str(path), "--approve", ""],
                  ["approve", "--source", "s", "--basis", "b", "--semantic-fields", "metadata_json"]):
        with pytest.raises(SystemExit) as stopped:
            main(wrong)
        assert stopped.value.code == 2
