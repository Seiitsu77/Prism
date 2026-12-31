"""Nothing is done with a source that nobody has allowed. Every source and record here is invented."""
import json
import threading
import time
from datetime import date, datetime, timedelta, timezone

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError, IntegrityError

from app.catalog.approval import approve, withdraw
from app.catalog.embeddings import import_embeddings
from app.catalog.importer import import_records
from app.catalog.permissions import USES, NotPermitted, Permissions, Terms, decide, overview
from app.catalog.texts import export_texts
from app.db.embeddings import EmbeddingSpace

SPACE = EmbeddingSpace("synthetic", "1", 3)
UNDECIDED = "archive has no permission for {!r}: nobody has decided about it"


def film(number, source="archive", **changes):
    return {"schema_version": 1, "item_key": f"movie:{source}:{number}", "title": f"片{number}", "minutes": 90,
            "provenance": {"snapshot": "fixture-1"}, **changes}


@pytest.fixture
def allow(shop):
    def run(*uses, source="archive", allowed=True, basis="b", **terms):
        return decide(shop.engine, source, uses, allowed=allowed, basis=basis, decided_by="reviewer",
                      terms=Terms(**terms))
    return run


@pytest.fixture
def deny(allow):
    return lambda *uses, **options: allow(*uses, allowed=False, **options)


def today():
    return datetime.now(timezone.utc).date()


def stored(shop):
    return shop.sql("SELECT (SELECT count(*) FROM media_items), (SELECT count(*) FROM catalog_entries), "
                    "(SELECT max(revision) FROM catalog_revisions)")[0]


def found(shop, source="archive"):
    return next((report for report in overview(shop.engine) if report["source"] == source), None)


def refused(use):
    return pytest.raises(NotPermitted, match=UNDECIDED.format(use))


def test_every_use_is_refused_until_somebody_allows_it(shop, allow, tmp_path):
    """From nothing to vectors, one decision after another. None of them brings the next one along."""
    lines = [json.dumps(film(1))]
    with refused("store"):
        import_records(shop.engine, lines)
    assert stored(shop) == (0, 0, 0)
    allow("store")
    assert import_records(shop.engine, lines).inserted == 1

    everything = {"source": "archive", "basis": "b", "semantic_fields": ["title"], "allow_export": True}
    with refused("display"):
        approve(shop.engine, source="archive", basis="b")
    allow("display")
    with refused("embed"):
        approve(shop.engine, source="archive", basis="b", semantic_fields=["title"])
    with refused("embed"):
        approve(shop.engine, **everything)
    assert stored(shop) == (1, 0, 0)
    assert approve(shop.engine, source="archive", basis="b").added == 1
    allow("embed")
    with refused("redistribute"):
        approve(shop.engine, **everything)
    assert stored(shop) == (1, 1, 1)
    assert approve(shop.engine, **{**everything, "allow_export": False}).updated == 1
    allow("redistribute")
    assert approve(shop.engine, **everything).updated == 1
    assert export_texts(shop.engine, tmp_path / "texts.jsonl").exported == 1


def test_one_refused_source_stops_the_whole_import_and_approval(shop, allow):
    lines = [json.dumps(film(1, "test")), json.dumps(film(1))]
    with refused("store"):
        import_records(shop.engine, lines)
    assert stored(shop) == (0, 0, 0)
    allow("store")
    with refused("display"):  # Importing and approving at once is one transaction.
        import_records(shop.engine, lines, approve="b")
    assert stored(shop) == (0, 0, 0)
    import_records(shop.engine, lines)
    with refused("display"):
        approve(shop.engine, basis="b", items=["movie:test:1", "movie:archive:1"])
    assert stored(shop) == (2, 0, 0)
    assert approve(shop.engine, basis="b", source="test").added == 1  # The others are not held up.


def test_what_a_record_claims_is_no_permission(shop):
    claims = {"license": "CC0-1.0", "allowed": True, "permissions": ["store", "display"], "source": "test"}
    with refused("store"):
        import_records(shop.engine, [json.dumps(film(1, provenance={"snapshot": "s", **claims}))])


def test_a_rejected_record_needs_no_permission(shop):
    """Its source is not even looked up, so that the report still names what is wrong with it."""
    report = import_records(shop.engine, [json.dumps(film(1, title=""))])
    assert [r.reason for r in report.rejected] == ["invalid"]


def test_a_denial_stops_exports_and_vectors_but_deletes_nothing(library, allow, deny, tmp_path):
    shop, names = library.shop, iter(range(9))
    films = [film(1), film(2)]
    allow("store", "display", "embed", "redistribute")
    library.publish(*films, allow_export=True)
    library.embed((films[0], [1, 0, 0]))

    def export():
        return export_texts(library.engine, tmp_path / f"{next(names)}.jsonl")

    def embed(vector):
        line = library.line(films[1], vector)
        return import_embeddings(library.engine, [line], library.space)

    assert (export().exported, export().skipped) == (2, {})
    for use in ("embed", "redistribute"):
        assert deny(use)["recorded"] == [use]
        report = export()
        assert (report.written, report.exported, report.skipped) == (False, 0, {"source_not_permitted": 2})
        if use == "embed":
            rejected = embed([0, 1, 0]).rejected
            assert [(r.reason, r.problem) for r in rejected] == [
                ("not_permitted", "archive has no permission for 'embed': it was denied")]
        allow(use)
    assert embed([0, 1, 0]).inserted == 1
    deny("redistribute")  # Sending texts away has nothing to do with vectors that come back.
    assert embed([0, 1, 0]).unchanged == 1

    # What is there stays in the database, and the overview says so. Somebody has to decide what happens to it. It is not
    # shown any more, though. It was, until the product owner decided that a denial ends that as well.
    deny(*USES)
    assert shop.catalog().candidates("movie").items == []
    report = found(shop)
    assert report["in_use"] == {"imported": 2, "served": 2, "semantic": 2, "exportable": 2, "vectors": 2,
                                "presentations": 0, "titles": 0}
    assert report["not_permitted"] == {
        name: f"archive has no permission for {use!r}: it was denied" for name, use in (
            ("imported", "store"), ("served", "store"), ("semantic", "embed"), ("exportable", "embed"),
            ("vectors", "embed"))}
    with pytest.raises(NotPermitted, match="'store': it was denied"):
        approve(shop.engine, source="archive", basis="b")
    assert withdraw(shop.engine, source="archive", basis="denied").withdrawn == 2  # Never needs a permission.
    assert set(found(shop)["not_permitted"]) == {"imported", "vectors"}


def test_exports_of_other_sources_go_on(library, allow, deny, tmp_path, monkeypatch, capsys):
    from app.db.__main__ import main
    allow("store", "display", "embed", "redistribute")
    library.publish(film(1), film(1, "test"), allow_export=True)
    deny("redistribute")
    report = export_texts(library.engine, tmp_path / "texts.jsonl")
    assert (report.exported, report.skipped) == (1, {"source_not_permitted": 1})
    assert '"movie:test:1"' in (tmp_path / "texts.jsonl").read_text("utf-8")
    monkeypatch.setenv("PRISM_DATABASE_URL", library.shop.url.render_as_string(hide_password=False))
    assert main(["export-texts", str(tmp_path / "again.jsonl")]) == 1  # Written, but not all that was approved.
    assert json.loads(capsys.readouterr().out)["written"] is True


def test_a_permission_holds_up_to_and_including_its_last_day(shop, allow):
    allow("store", valid_until=today() + timedelta(days=1))
    assert shop.load(film(1)).inserted == 1
    with pytest.raises(ValueError, match="valid_until is in the past"):
        allow("store", valid_until=today() - timedelta(days=2))
    for days, problem in ((0, None), (1, f"ended on {today() - timedelta(days=1)}")):
        # Time passes: this is what a decision from back then looks like.
        shop.sql("INSERT INTO source_permissions (source, use, allowed, basis, decided_by, valid_until) "
                 "VALUES ('archive', 'store', true, 'b', 'r', CAST(now() AT TIME ZONE 'UTC' AS date) - :days)", days=days)
        with shop.engine.connect() as db:
            answer = Permissions(db).problem("archive", "store")
        assert problem in answer if problem else answer is None
    assert "ended on" in found(shop)["not_permitted"]["imported"]


@pytest.mark.parametrize("condition, problem", [
    ({"max_age_days": 180}, "data may be kept for 180 days, and nothing removes it in time yet"),
    ({"notice": "Shown with thanks"}, "it requires a notice, and nothing shows it yet"),
])
def test_a_condition_that_nothing_meets_yet_is_not_ignored(shop, allow, condition, problem):
    report = allow("store", **condition)
    assert report["uses"]["store"] == {
        "allowed": False, "reason": problem, "basis": "b", "decided_by": "reviewer", **condition,
        "decided_at": report["uses"]["store"]["decided_at"]}
    with pytest.raises(NotPermitted, match=problem):
        shop.load(film(1))
    allow("store")
    assert shop.load(film(1)).inserted == 1


def test_the_latest_decision_counts_and_all_stay_on_record(shop, allow, deny):
    terms = {"terms_url": "https://example.org/terms", "terms_dated": date(2026, 1, 2)}
    assert allow("store", "display", "store", **terms)["recorded"] == ["store", "display"]
    report = allow("display", "store", "embed", **terms)
    assert (report["recorded"], report["unchanged"]) == (["embed"], ["display", "store"])
    assert deny("store")["uses"]["store"]["allowed"] is False
    assert allow("store", basis="asked again")["uses"]["store"]["basis"] == "asked again"
    assert allow("store", basis="asked again", terms_url="https://example.org/2")["recorded"] == ["store"]
    assert shop.sql("SELECT use, allowed, basis, terms_url, terms_dated FROM source_permissions "
                    "WHERE source = 'archive' ORDER BY decision") == [
        ("store", True, "b", *terms.values()), ("display", True, "b", *terms.values()),
        ("embed", True, "b", *terms.values()), ("store", False, "b", None, None),
        ("store", True, "asked again", None, None), ("store", True, "asked again", "https://example.org/2", None)]
    for statement in ("UPDATE source_permissions SET allowed = true", "DELETE FROM source_permissions",
                      "TRUNCATE source_permissions"):
        with pytest.raises(DBAPIError, match="on source_permissions is not allowed"):
            shop.sql(statement)


@pytest.mark.parametrize("change, problem", [
    ({"source": "Archive"}, "written as in an item key"),
    ({"source": ""}, "written as in an item key"),
    ({"uses": []}, "name at least one"),
    ({"uses": ["store", "sell"]}, "name at least one"),
    ({"basis": " "}, "on what basis"),
    ({"decided_by": ""}, "who decided it"),
    ({"terms": Terms(terms_url="example.org")}, "web address"),
    ({"terms": Terms(max_age_days=0)}, "at least 1"),
    ({"terms": Terms(notice=" ")}, "notice is empty"),
    ({"allowed": False, "terms": Terms(max_age_days=1)}, "only a permission"),
    ({"allowed": False, "terms": Terms(notice="n")}, "only a permission"),
    ({"allowed": False, "terms": Terms(valid_until=date(2999, 1, 1))}, "only a permission"),
])
def test_a_decision_has_to_be_complete(shop, change, problem):
    decision = {"source": "archive", "uses": ["store"], "allowed": True, "basis": "b", "decided_by": "r", **change}
    with pytest.raises(ValueError, match=problem):
        decide(shop.engine, decision.pop("source"), decision.pop("uses"), **decision)
    assert found(shop) is None


@pytest.mark.parametrize("source", ["tmdb", "tmdb-2026", "themoviedb"])
def test_what_is_not_used_can_only_be_denied(shop, allow, deny, source):
    with pytest.raises(ValueError, match="is not used"):
        allow("store", source=source)
    assert found(shop, source=source) is None
    assert deny("store", source=source)["recorded"] == ["store"]


@pytest.mark.parametrize("source", ["movielens", "movielens-32m", "mal", "mal-2020", "myanimelist", "anime_compass"])
def test_research_sources_can_only_be_denied(shop, allow, deny, source):
    with pytest.raises(ValueError, match="research only"):
        allow("store", source=source)
    assert deny("store", source=source)["recorded"] == ["store"]
    with pytest.raises(IntegrityError, match="ck_source_permissions_research"):
        shop.sql("INSERT INTO source_permissions (source, use, allowed, basis, decided_by) "
                 "VALUES (:source, 'store', true, 'b', 'r')", source=source)


@pytest.mark.parametrize("values", [
    "'Archive', 'store', true, 'b', 'r', NULL, NULL", "'archive', 'sell', true, 'b', 'r', NULL, NULL",
    "'archive', 'store', true, ' ', 'r', NULL, NULL", "'archive', 'store', true, 'b', '', NULL, NULL",
    "'archive', 'store', true, 'b', 'r', 0, NULL", "'archive', 'store', false, 'b', 'r', 1, NULL",
    "'archive', 'store', false, 'b', 'r', NULL, 'n'", "'archive', 'store', NULL, 'b', 'r', NULL, NULL",
])
def test_the_database_refuses_incomplete_decisions_too(shop, values):
    with pytest.raises(IntegrityError):
        shop.sql("INSERT INTO source_permissions (source, use, allowed, basis, decided_by, max_age_days, notice) "
                 f"VALUES ({values})")


def until_somebody_waits(db):
    for _ in range(200):
        if db.scalar(text("SELECT count(*) FROM pg_locks WHERE NOT granted "
                          "AND relation = 'source_permissions'::regclass")):
            return
        threading.Event().wait(0.02)
    pytest.fail("nobody is waiting")


def test_a_denial_waits_for_what_is_being_written(shop, allow, deny):
    """So nothing is committed after a denial that was allowed only before it."""
    allow("store")
    denied = threading.Event()

    def change():
        deny("store")
        denied.set()

    waiting = threading.Thread(target=change)
    with shop.engine.begin() as db:
        Permissions(db).require("archive", "store")
        waiting.start()
        until_somebody_waits(db)
        assert not denied.is_set()
        with shop.engine.begin() as other:  # Others who only read the decisions are not held up.
            assert Permissions(other, hold=False).problem("archive", "store") is None
    waiting.join(10)
    assert denied.is_set() and "store" in found(shop)["not_permitted"].get("imported", "store")


def test_the_same_decision_at_the_same_time_is_recorded_once(shop, allow):
    reports = []
    waiting = threading.Thread(target=lambda: reports.append(allow("store")))
    with shop.engine.begin() as db:
        db.execute(text("INSERT INTO source_permissions (source, use, allowed, basis, decided_by) "
                        "VALUES ('archive', 'store', true, 'b', 'reviewer')"))
        waiting.start()
        until_somebody_waits(db)
    waiting.join(10)
    assert (reports[0]["recorded"], reports[0]["unchanged"]) == ([], ["store"])


def test_a_decision_is_dated_when_it_is_its_turn(shop, allow, deny):
    """It may have to wait for a write that began earlier. What that one wrote must not look newer than the decision."""
    allow("store")
    with shop.engine.begin() as db:
        Permissions(db).require("archive", "store")  # Holds the register until the end.
        thread = threading.Thread(target=deny, args=("store",))
        thread.start()
        time.sleep(0.3)
        written = db.scalar(text("SELECT clock_timestamp()"))
    thread.join(10)
    with shop.engine.connect() as db:
        denied = Permissions(db, hold=False).latest[("archive", "store")]
    assert not denied.allowed and denied.created_at > written


def test_what_was_there_before_the_register_is_reported_and_not_served(shop, allow):
    """The migration fills nothing in. An approval from before does not count without a decision about the source.

    It used to. Now an upgrade shows nothing of such a source until somebody has decided: source-permissions.md."""
    allow("store", "display")
    shop.publish(film(1))
    shop.sql("DELETE FROM source_permissions WHERE source = 'archive'", purge=True)
    assert shop.catalog().candidates("movie").items == []
    report = found(shop)
    assert report["uses"]["store"] == {"allowed": False, "reason": "nobody has decided about it"}
    assert report["not_permitted"] == {"imported": UNDECIDED.format("store"), "served": UNDECIDED.format("store")}
    with refused("store"):
        approve(shop.engine, source="archive", basis="b")
    allow("store", "display")  # Nothing has to be imported or approved again.
    assert len(shop.catalog().candidates("movie").items) == 1


def test_command_line(shop, monkeypatch, capsys, tmp_path):
    from app.db.__main__ import main
    monkeypatch.setenv("PRISM_DATABASE_URL", shop.url.render_as_string(hide_password=False))

    def run(*args):
        code = main(list(args))
        return code, json.loads(capsys.readouterr().out)

    path = tmp_path / "records.jsonl"
    path.write_text(json.dumps(film(1)), encoding="utf-8")
    with pytest.raises(SystemExit) as stopped:
        main(["import", str(path)])
    assert str(stopped.value) == (
        f"Nothing was written: {UNDECIDED.format('store')}. Once somebody has reviewed the terms, record the "
        "decision with `python -m app.db allow`.")
    decision = ["--source", "archive", "--basis", "read the terms", "--decided-by", "legal"]
    code, report = run("allow", *decision, "--use", "store", "display", "--terms-url", "https://example.org/terms",
                       "--terms-dated", "2026-01-02", "--valid-until", "2999-12-31")
    assert (code, report["recorded"], report["not_permitted"]) == (0, ["store", "display"], {})
    assert report["uses"]["display"] == {
        "allowed": True, "decided_at": report["uses"]["display"]["decided_at"], "basis": "read the terms",
        "decided_by": "legal", "terms_url": "https://example.org/terms", "terms_dated": "2026-01-02",
        "valid_until": "2999-12-31"}
    assert run("import", str(path), "--approve", "b")[0] == 0
    code, reports = run("permissions")
    assert code == 0 and [r["source"] for r in reports] == sorted(r["source"] for r in reports)
    assert next(r for r in reports if r["source"] == "archive")["in_use"]["served"] == 1
    code, report = run("deny", *decision, "--use", "display")
    assert (code, report["recorded"], set(report["not_permitted"])) == (0, ["display"], {"served"})
    assert run("permissions")[0] == 1  # Something is in use without permission.
    for wrong in (["allow", *decision], ["allow", *decision, "--use", "sell"], ["deny", "--source", "archive"],
                  ["deny", *decision, "--use", "store", "--max-age-days", "3"],
                  ["allow", *decision, "--use", "store", "--valid-until", "soon"],
                  ["allow", "--source", "archive", "--use", "store", "--basis", " ", "--decided-by", "r"]):
        with pytest.raises(SystemExit) as stopped:
            main(wrong)
        assert stopped.value.code == 2
    with pytest.raises(SystemExit, match="Nothing was written: movielens is licensed for research only"):
        main(["allow", "--source", "movielens", "--use", "store", "--basis", "b", "--decided-by", "r"])
