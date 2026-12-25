"""Which texts may leave the database, and in what form. Every record here is invented."""
import hashlib
import json

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError, IntegrityError

from app.catalog import texts
from app.catalog.approval import approve, withdraw
from app.catalog.embeddings import coverage
from app.catalog.texts import approved_texts, export_texts
from app.db.connection import reading
from backend.domains import media as shared

SECRET = "未放行的内容"


@pytest.fixture(autouse=True)
def small_batches(monkeypatch):
    monkeypatch.setattr(texts, "_BATCH", 3)


@pytest.fixture
def export(library, tmp_path):
    """Returns the report and the lines, and removes the file, so that it can be repeated."""
    def run(**options):
        path = tmp_path / "texts.jsonl"
        report = export_texts(library.engine, path, **options)
        assert report.written == path.exists() and [p for p in tmp_path.iterdir() if p != path] == []
        content = path.read_bytes() if report.written else b""
        path.unlink(missing_ok=True)
        assert report.sha256 == (hashlib.sha256(content).hexdigest() if report.written else None)
        lines = [json.loads(line) for line in content.decode("utf-8").splitlines()]
        assert len(lines) == report.exported
        return report, lines
    return run


def keys(lines):
    return [line["item_key"].rpartition(":")[2] for line in lines]


def test_an_exported_line_has_the_text_its_origin_and_nothing_else(library, export):
    film = library.record("m1", title="  光之\u3000匣 ", tags=["b", "a"], description=SECRET, creators=["作者"],
                          metadata_json={"note": SECRET}, provenance={"snapshot": "fixture-1", "url": "https://example.org"})
    library.publish(film, allow_export=True)
    report, [line] = export()
    assert line == {
        "schema_version": "1.0", "item_key": "movie:synthetic:m1", "domain": "movie", "source": "synthetic",
        "snapshot": "fixture-1", "approved_revision": 1, "approved_fields": ["tags", "title"],
        "representation_version": "semantic-text-1", "semantic_text": "title: 光之 匣\ntags: a | b",
        "content_hash": hashlib.sha256("title: 光之 匣\ntags: a | b".encode()).hexdigest()}
    assert (report.revision, report.representation_version, report.skipped) == (1, "semantic-text-1", {})
    # The same text that vectors are checked against.
    assert library.shop.sql("SELECT semantic_hash FROM catalog_entries") == [(line["content_hash"],)]


def test_nothing_is_exported_unless_the_reviewer_said_so(library, export):
    library.shop.load(library.record("m1"))
    assert export()[0].skipped == {}  # Imported, but not approved.
    for fields, reason in ((("title",), "export_not_allowed"), ((), "no_field_cleared"), (("description",), "empty")):
        library.publish(library.record("m1"), fields=fields)
        report, lines = export()
        assert (lines, report.written, report.skipped) == ([], False, {reason: 1})
    library.publish(library.record("m1"), fields=("title",), allow_export=True)
    assert keys(export()[1]) == ["m1"]
    # The next approval decides anew, and by default the answer is no.
    library.publish(library.record("m1"), fields=("title",))
    assert export()[0].skipped == {"export_not_allowed": 1}
    library.shop.load(library.record("m1"), approve="weekly update")
    assert export()[0].skipped == {"no_field_cleared": 1}


def test_a_record_cannot_allow_its_own_export(library, export):
    claims = {"semantic_fields": ["title", "description"], "semantic_export": True, "allow_export": True,
              "approved_fields": ["description"], "license": "CC0-1.0"}
    film = library.record("m1", description=SECRET, metadata_json=claims, provenance={"snapshot": "s", **claims})
    library.publish(film, fields=())
    assert export()[0].skipped == {"no_field_cleared": 1}
    library.publish(film, fields=("title",))
    assert export()[0].skipped == {"export_not_allowed": 1}
    library.publish(film, fields=("title",), allow_export=True)
    [line] = export()[1]
    assert (line["semantic_text"], line["approved_fields"]) == ("title: 片m1", ["title"])
    assert SECRET not in json.dumps(line, ensure_ascii=False)
    from app.catalog.importer import import_records
    for name in ("semantic_export", "allow_export", "semantic_fields", "semantic_text"):
        report = import_records(library.engine, [json.dumps(library.record("m2", **{name: True}))])
        assert report.rejected[0].reason == "invalid"


def test_exporting_takes_fields_to_export(library):
    library.shop.load(library.record("m1"))
    with pytest.raises(ValueError, match="name the fields"):
        approve(library.engine, source="synthetic", basis="b", allow_export=True)
    library.publish(library.record("m1"), fields=())
    # Not even with plain SQL.
    with pytest.raises(IntegrityError, match="ck_catalog_entries_semantic_export"):
        library.shop.sql("INSERT INTO catalog_entries (item_key, from_revision, domain, labels, minutes, record, "
                         "semantic_export) SELECT item_key, 0, domain, labels, minutes, record, true FROM catalog_entries")
    library.publish(library.record("m1"))
    with pytest.raises(DBAPIError, match="approved versions never change"):
        library.shop.sql("UPDATE catalog_entries SET semantic_export = true")


def test_the_same_catalogue_gives_the_same_file(library, export):
    # Written in another order than the keys have, and more than one batch.
    names = ["mb", "mB", "ma", "m_", "mé", "m1", "a1", "m2", "a2", "m3"]
    for name in names:
        library.publish(library.record(name, tags=["标签"]), allow_export=True)
    first, lines = export()
    assert keys(lines) == ["a1", "a2", "m1", "m2", "m3", "mB", "m_", "ma", "mb", "mé"]
    second, _ = export()
    assert second == first and first.sha256
    library.shop.load(library.record("m1", title="未审核的新标题"))
    assert export()[0].sha256 == first.sha256
    # Approving the new title changes one line, and the others stay as they were.
    library.publish(library.record("m1", title="新标题"), allow_export=True)
    changed = [(new["item_key"], new["approved_revision"], old["approved_revision"])
               for new, old in zip(export()[1], lines) if new != old]
    assert changed == [("movie:synthetic:m1", 11, 6)]


def test_what_was_withdrawn_is_gone_from_the_next_export(library, export):
    library.publish(library.record("m1"), library.record("m2"), allow_export=True)
    withdraw(library.engine, items=["movie:synthetic:m1"], basis="licence ended")
    report, lines = export()
    assert (keys(lines), report.skipped, report.revision) == (["m2"], {}, 2)
    withdraw(library.engine, source="synthetic", basis="licence ended")
    assert not export()[0].written


def test_only_the_selected_domain_and_source(library, export):
    library.publish(library.record("m1"), library.record("a1"), library.record("m9", item_key="movie:test:9"), allow_export=True)
    assert keys(export()[1]) == ["a1", "m1", "9"]
    assert keys(export(domain="movie")[1]) == ["m1", "9"]
    assert keys(export(source="synthetic")[1]) == ["a1", "m1"]
    assert keys(export(domain="movie", source="test")[1]) == ["9"]
    assert keys(export(domain="game")[1]) == keys(export(source="synth")[1]) == []


def test_a_text_that_cannot_be_built_again_is_not_exported(library, export, monkeypatch):
    """As if the recommendation module had changed how descriptions are written, and nothing else."""
    library.publish(library.record("m1", description="简介"), library.record("m2"), fields=("title", "description"),
                    allow_export=True)
    write = shared.build_semantic_text
    monkeypatch.setattr(shared, "build_semantic_text", lambda item: (write(item) or "").replace("简介", "简介。") or None)
    report, lines = export()
    assert (keys(lines), report.skipped) == (["m2"], {"outdated_approval": 1})
    assert report.examples == {"outdated_approval": ["movie:synthetic:m1"]}
    # Approving it again is enough, and shows that the old vector is no longer good.
    report = approve(library.engine, source="synthetic", basis="b", semantic_fields=["title", "description"], allow_export=True)
    assert (report.updated, report.unchanged) == (1, 1)
    assert [line["semantic_text"] for line in export()[1]] == ["title: 片m1\ndescription: 简介。", "title: 片m2"]


def test_an_approval_from_before_hashes_were_stored_is_not_enough(library, export):
    library.publish(library.record("m1"), allow_export=True)
    library.shop.sql("ALTER TABLE catalog_entries DISABLE TRIGGER close_only")
    try:
        library.shop.sql("UPDATE catalog_entries SET semantic_hash = NULL")
    finally:
        library.shop.sql("ALTER TABLE catalog_entries ENABLE TRIGGER close_only")
    assert export()[0].skipped == {"outdated_approval": 1}


@pytest.mark.parametrize("change, status", [
    ("jsonb_set(record, '{provenance,dataset}', '\"MAL export\"')", "research_only"),
    ("jsonb_set(record, '{provenance,research_only}', 'true')", "research_only"),
    ("jsonb_set(record, '{provenance,page}', '\"https://pictures.example.invalid/a.jpg\"')", "outdated_approval")])
def test_what_is_refused_today_stays_even_if_it_was_approved_once(library, export, change, status):
    """The list of research sources has grown before, and older approvals do not know about it."""
    library.publish(library.record("m1"), library.record("m2"), allow_export=True)
    library.shop.sql("ALTER TABLE catalog_entries DISABLE TRIGGER close_only")
    try:
        library.shop.sql(f"UPDATE catalog_entries SET record = {change} WHERE item_key = 'movie:synthetic:m1'")
    finally:
        library.shop.sql("ALTER TABLE catalog_entries ENABLE TRIGGER close_only")
    report, lines = export()
    assert (keys(lines), report.skipped) == (["m2"], {status: 1})


def test_a_record_that_can_no_longer_be_read_does_not_stop_the_others(library, export, monkeypatch):
    library.publish(library.record("m1"), library.record("m2"), allow_export=True)
    read = texts.to_media

    def stricter(record, fields):
        if record["item_key"].endswith("m1"):
            raise ValueError("a new rule")
        return read(record, fields)

    monkeypatch.setattr(texts, "to_media", stricter)
    report, lines = export()
    assert (keys(lines), report.skipped) == (["m2"], {"outdated_approval": 1})


def test_a_failure_leaves_no_file(library, tmp_path, monkeypatch):
    library.publish(*(library.record(f"m{n}") for n in range(8)), allow_export=True)
    write, written = texts._line, []

    def failing(found):
        written.append(found)
        if len(written) == 5:
            raise OSError("disk full")
        return write(found)

    monkeypatch.setattr(texts, "_line", failing)
    with pytest.raises(OSError):
        export_texts(library.engine, tmp_path / "texts.jsonl")
    assert len(written) == 5 and list(tmp_path.iterdir()) == []


def test_an_export_sees_one_moment(library, tmp_path, monkeypatch):
    """A withdrawal in the middle counts for the next one, and the revision says which catalogue it was."""
    library.publish(*(library.record(f"m{n}") for n in range(8)), allow_export=True)
    read, write, left = texts.approved_texts, texts._line, list(range(1, 8))

    def meanwhile(function):
        def run(*args, **options):
            if left:
                withdraw(library.engine, items=[f"movie:synthetic:m{left.pop()}"], basis="meanwhile")
            return function(*args, **options)
        return run

    # Both after the revision was read and while the lines are written.
    monkeypatch.setattr(texts, "approved_texts", meanwhile(read))
    monkeypatch.setattr(texts, "_line", meanwhile(write))
    report = export_texts(library.engine, tmp_path / "before.jsonl")
    assert (report.revision, report.exported, left) == (1, 8, [])
    report = export_texts(library.engine, tmp_path / "after.jsonl")
    assert (report.revision, report.exported) == (8, 1)


def test_reports_cannot_write(library):
    with pytest.raises(DBAPIError, match="read-only transaction"):
        with reading(library.engine) as db:
            db.execute(text("INSERT INTO catalog_revisions VALUES (99, 'approve', 'x')"))
    with reading(library.engine) as db:
        assert db.scalar(text("SHOW statement_timeout")) == "0"
    with library.engine.begin() as db:  # And the connection is as usual afterwards.
        assert db.scalar(text("SHOW statement_timeout")) == "10s"
        db.execute(text("INSERT INTO embedding_spaces VALUES ('synthetic', '1', 3)"))


def test_allowing_the_export_does_not_touch_the_vectors(library):
    film = library.record("m1")
    library.publish(film)
    library.embed((film, [1, 0, 0]))
    library.publish(film, allow_export=True)
    assert [c.current for c in coverage(library.engine)] == [1]
    with reading(library.engine) as db:
        [found] = approved_texts(db)
    assert (found.revision, found.status, found.exportable) == (2, "usable", True)


def test_command_line(library, monkeypatch, capsys, tmp_path):
    from app.db.__main__ import main
    monkeypatch.setenv("PRISM_DATABASE_URL", library.shop.url.render_as_string(hide_password=False))
    path = tmp_path / "texts.jsonl"

    def run(*arguments):
        code = main([*map(str, arguments)])
        return code, json.loads(capsys.readouterr().out)

    library.shop.load(library.record("m1", description=SECRET), library.record("a1"))
    approving = ["approve", "--source", "synthetic", "--basis", "b", "--semantic-fields", "title"]
    assert run(*approving)[1]["added"] == 2
    code, report = run("export-texts", path)
    assert (code, report["written"], report["skipped"]) == (1, False, {"export_not_allowed": 2})
    assert run(*approving, "--allow-export")[1]["updated"] == 2
    code, report = run("export-texts", path, "--domain", "movie", "--source", "synthetic")
    assert (code, report["exported"], report["sha256"]) == (0, 1, hashlib.sha256(path.read_bytes()).hexdigest())
    assert SECRET not in path.read_text("utf-8")
    for wrong, message in ((("export-texts", path), "Cannot write .*exist"),
                           (("export-texts", tmp_path / "no" / "texts.jsonl"), "Cannot write"),
                           (("approve", "--source", "synthetic", "--basis", "b", "--allow-export"), "name the fields")):
        with pytest.raises(SystemExit, match=message):
            main([*map(str, wrong)])
    with monkeypatch.context() as patch:
        patch.setattr(texts.os, "link", lambda *args: (_ for _ in ()).throw(PermissionError(1, "Not permitted")))
        with pytest.raises(SystemExit, match="Cannot write .*Not permitted .*hard links"):
            main(["export-texts", str(tmp_path / "other.jsonl")])
    assert [found.name for found in tmp_path.iterdir()] == [path.name]
    with pytest.raises(SystemExit) as stopped:
        main(["export-texts", str(path), "--domain", "book"])
    assert stopped.value.code == 2
    # Something to look into: an approval that no longer holds. The rest is still written.
    monkeypatch.setattr(texts, "to_media", lambda record, fields, read=texts.to_media: read(
        record, fields if record["domain"] == "movie" else [*fields, "tags", "themes"][1:]))
    code, report = run("export-texts", tmp_path / "rest.jsonl")
    assert (code, report["exported"], report["skipped"]) == (1, 1, {"outdated_approval": 1})
