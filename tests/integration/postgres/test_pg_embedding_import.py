"""Which vectors get into the database. Every record and vector here is invented."""
import json

import pytest
from sqlalchemy import event
from sqlalchemy.exc import IntegrityError

from app.catalog import embeddings
from app.catalog.approval import approve, withdraw
from app.catalog.embeddings import coverage, import_embeddings
from app.db.embeddings import EmbeddingSpace
from app.synthetic import content_hash


@pytest.fixture(autouse=True)
def small_batches(monkeypatch):
    monkeypatch.setattr(embeddings, "_BATCH", 3)


@pytest.fixture
def load(library):
    return lambda *lines, **options: import_embeddings(library.engine, lines, library.space, **options)


def outcome(report):
    return report.inserted, report.updated, report.unchanged, report.reasons


def spaces(library):
    return library.shop.sql("SELECT embedding_model, model_version, embedding_dimension FROM embedding_spaces")


def test_the_approved_text_is_hashed_as_the_recommendation_module_builds_it(library):
    import hashlib
    record = library.record("m1", title="  光之\u3000匣 ", tags=["b", "a"], description="不放行的简介")
    library.publish(record)
    media, = library.shop.catalog().candidates("movie").items
    assert media.semantic_text == "title: 光之 匣\ntags: a | b"
    expected = hashlib.sha256(media.semantic_text.encode("utf-8")).hexdigest()
    assert library.shop.sql("SELECT semantic_hash FROM catalog_entries") == [(expected,)]
    assert content_hash(record, ("title", "tags")) == expected


def test_importing_twice_changes_nothing(library, load):
    films = [library.record(f"m{n}") for n in range(10)]
    library.publish(*films)
    lines = [library.line(film, [n + 1, 1, 0]) for n, film in enumerate(films)]
    assert outcome(load(*lines)) == (10, 0, 0, {})
    before = library.stored()
    assert len(before) == 10 and outcome(load(*reversed(lines))) == (0, 0, 10, {})
    # Not even the time of writing changes, so the rows were not touched.
    assert library.stored() == before


def test_repeating_an_import_at_once_reads_each_vector_only_a_few_times(library, load, monkeypatch):
    """PostgreSQL knows nothing about new rows at first. It used to compare all of them with every batch."""
    monkeypatch.setattr(embeddings, "_BATCH", 100)
    library.shop.sql("ALTER TABLE media_embeddings SET (autovacuum_enabled = off)")
    films, read = [library.record(f"m{n}") for n in range(1000)], []
    library.publish(*films)
    lines = [library.line(film, [n + 1, 1, 0]) for n, film in enumerate(films)]
    load(*lines)

    def count(connection):
        with connection.connection.cursor() as cursor:
            read.append(cursor.execute("SELECT seq_tup_read + idx_tup_fetch FROM pg_stat_xact_user_tables "
                                       "WHERE relname = 'media_embeddings'").fetchone()[0])

    event.listen(library.engine, "commit", count)
    try:
        assert outcome(load(*lines, strict=True)) == (0, 0, 1000, {})
    finally:
        event.remove(library.engine, "commit", count)
        library.shop.sql("ALTER TABLE media_embeddings RESET (autovacuum_enabled)")
    assert len(read) == 1 and 1000 <= read[0] <= 3000


def test_only_the_approved_text_of_approved_items_is_accepted(library, load):
    names = ("served", "withdrawn", "imported", "uncleared", "empty", "changed")
    films = {name: library.record(f"m-{name}") for name in names}
    library.publish(films["served"], films["withdrawn"], films["changed"])
    library.publish(films["uncleared"], fields=())
    library.publish(films["empty"], fields=("description",))
    library.shop.load(films["imported"])
    withdraw(library.engine, items=[films["withdrawn"]["item_key"]], basis="test")
    library.shop.load(library.record("m-changed", title="未审核的新标题"))

    # What was imported later has not been reviewed, so the vector has to be of the approved text.
    assert load(library.line(library.record("m-changed", title="未审核的新标题"), [1, 0, 0])).reasons == {"other_text": 1}
    report = load(*(library.line(film, [1, 0, 0]) for film in films.values()))
    assert [key for key, *_ in library.stored()] == ["movie:synthetic:m-changed", "movie:synthetic:m-served"]
    assert {r.item_key.rpartition("m-")[2]: r.reason for r in report.rejected} == {
        "withdrawn": "not_approved", "imported": "not_approved", "uncleared": "no_semantic_text",
        "empty": "no_semantic_text"}


def test_clearing_fewer_fields_makes_the_old_vector_unusable(library, load):
    film = library.record("m1", tags=["标签"])
    library.publish(film)
    library.embed((film, [1, 0, 0]))
    assert approve(library.engine, items=[film["item_key"]], basis="tags withdrawn", semantic_fields=["title"]).updated == 1
    assert load(library.line(film, [1, 0, 0])).reasons == {"other_text": 1}
    assert [(c.current, c.stale) for c in coverage(library.engine)] == [(0, 1)]
    assert outcome(load(library.line(film, [0, 1, 0], fields=("title",)))) == (0, 1, 0, {})
    assert [(c.current, c.stale) for c in coverage(library.engine)] == [(1, 0)]


def test_only_what_changed_is_written_again(library, load):
    films = [library.record(f"m{n}") for n in range(7)]
    library.publish(*films)
    library.embed(*((film, [1, n, 0]) for n, film in enumerate(films)))
    before = library.stored()
    # A new text needs a new vector. Another length does not change the text.
    films[2], films[4] = library.record("m2", title="改名"), library.record("m4", minutes=10)
    library.publish(*films)
    films.append(library.record("m7"))
    library.publish(films[-1])
    assert outcome(load(*(library.line(film, [1, n, 0]) for n, film in enumerate(films)))) == (1, 1, 6, {})
    after = library.stored()
    assert [key for (key, *_), old in zip(after, before) if (key, *_) != tuple(old)] == ["movie:synthetic:m2"]


def test_a_model_version_never_gives_two_vectors_for_one_text(library, load):
    film = library.record("m1")
    library.publish(film)
    library.embed((film, [1, 0, 0]))
    before = library.stored()
    # The last digits depend on the hardware, and the length does not matter for cosines.
    assert outcome(load(library.line(film, [2.000001, 0.000001, 0]))) == (0, 0, 1, {})
    assert outcome(load(library.line(film, [1, 0.1, 0]))) == (0, 0, 0, {"other_vector": 1})
    assert library.stored() == before


def test_versions_live_side_by_side(library, load):
    film = library.record("m1")
    library.publish(film)
    newer = EmbeddingSpace("synthetic", "2", 4)
    library.embed((film, [1, 0, 0]))
    library.embed((film, [0, 0, 0, 1]), space=newer)
    assert [(key, version) for key, version, *_ in library.stored()] == [(film["item_key"], "1"), (film["item_key"], "2")]
    assert {(c.space, c.current) for c in coverage(library.engine)} == {(library.space, 1), (newer, 1)}


def test_records_of_another_space_do_not_open_it(library, load):
    film = library.record("m1")
    library.publish(film)
    for other in (EmbeddingSpace("synthetic", "2", 3), EmbeddingSpace("other", "1", 3), EmbeddingSpace("synthetic", "1", 2)):
        report = load(library.line(film, [1] * other.dimension, space=other))
        assert outcome(report) == (0, 0, 0, {"other_space": 1})
    assert spaces(library) == [] and library.stored() == []
    library.embed((film, [1, 0, 0]))
    with pytest.raises(ValueError, match="has 3 dimensions, not 2"):
        import_embeddings(library.engine, [], EmbeddingSpace("synthetic", "1", 2))


@pytest.mark.parametrize("position", [0, 4, 7])
def test_strict_stores_everything_or_nothing(library, load, position):
    """Wherever the bad record is: batches before it are taken back, and those after it still get checked."""
    films = [library.record(f"m{n}") for n in range(8)]
    library.publish(*films)
    lines = [library.line(film, [1, n, 0]) for n, film in enumerate(films)]
    broken = [*lines]
    broken[position] = library.line(films[position], [0, 0, 0])
    report = load(*broken, strict=True)
    assert (report.written, outcome(report), report.total) == (False, (0, 0, 0, {"invalid": 1}), 8)
    assert report.rejected[0].number == position + 1
    assert library.stored() == [] and spaces(library) == []
    assert outcome(load(*broken)) == (7, 0, 0, {"invalid": 1})
    report = load(*lines, strict=True)
    assert report.written and outcome(report) == (1, 0, 7, {})


def test_a_dry_run_reports_the_same_and_stores_nothing(library, load):
    films = [library.record(f"m{n}") for n in range(8)]
    library.publish(*films)
    lines = [library.line(film, [1, n, 0]) for n, film in enumerate(films)] + ["{", library.line(films[0], [1, 0, 0])]
    planned = load(*lines, dry_run=True)
    assert not planned.written and library.stored() == [] and spaces(library) == []
    done = load(*lines)
    assert done.written and outcome(done) == outcome(planned) == (8, 0, 0, {"invalid_json": 1, "duplicate": 1})
    assert done.rejected == planned.rejected


def test_after_an_interruption_the_rest_can_be_added(library, load, monkeypatch):
    films = [library.record(f"m{n}") for n in range(8)]
    library.publish(*films)
    lines = [library.line(film, [1, n, 0]) for n, film in enumerate(films)]

    def interrupted():
        yield from lines[:5]
        raise OSError("disk gone")

    for strict, kept in ((True, 0), (False, 3)):
        with pytest.raises(OSError):
            import_embeddings(library.engine, interrupted(), library.space, strict=strict)
        assert len(library.stored()) == kept
    assert outcome(load(*lines)) == (5, 0, 3, {})


@pytest.mark.parametrize("key", ["movie:movielens-32m:1", "anime:mal:1", "anime:MyAnimeList:1", "anime:anime_compass:1"])
def test_the_database_itself_refuses_vectors_of_research_records(library, key):
    library.shop.sql("INSERT INTO media_items (item_key, domain, source, external_id, title, provenance, schema_version) "
                     "VALUES (:k, split_part(:k, ':', 1), split_part(:k, ':', 2), '1', 't', '{}', 1)", k=key)
    library.shop.sql("INSERT INTO embedding_spaces VALUES ('synthetic', '1', 3)")
    with pytest.raises(IntegrityError, match="ck_media_embeddings_research"):
        library.shop.sql("INSERT INTO media_embeddings (item_key, embedding_model, model_version, embedding_dimension, "
                         "content_hash, embedding) VALUES (:k, 'synthetic', '1', 3, 'x', '[1,0,0]')", k=key)


def test_the_approved_hash_cannot_be_made_up(library):
    library.publish(library.record("m1"), fields=())
    for value in ("0" * 64, "short"):
        with pytest.raises(IntegrityError, match="ck_catalog_entries_semantic_hash"):
            library.shop.sql("INSERT INTO catalog_entries (item_key, from_revision, domain, labels, minutes, record, "
                             "semantic_hash) SELECT item_key, 0, domain, labels, minutes, record, :h "
                             "FROM catalog_entries", h=value)


def test_one_index_for_each_domain_however_many_sources_it_has(library):
    from app.db.__main__ import _index_embeddings
    films = [library.record("m1"), library.record("m2", item_key="movie:test:2"), library.record("a1")]
    library.publish(*films)
    library.embed(*((film, [1, 0, 0]) for film in films))
    assert [(c.domain, c.source) for c in coverage(library.engine)] == [
        ("anime", "synthetic"), ("movie", "synthetic"), ("movie", "test")]
    built = _index_embeddings(library.engine, library.space, "64MB")
    assert {domain: message.split()[0] for domain, message in built.items()} == {"anime": "built", "movie": "built"}


def test_command_line(library, monkeypatch, capsys, tmp_path):
    from app.db.__main__ import main
    monkeypatch.setenv("PRISM_DATABASE_URL", library.shop.url.render_as_string(hide_password=False))
    film, path = library.record("m1"), tmp_path / "embeddings.jsonl"
    library.publish(film, library.record("a1"))
    space = ["--model", "synthetic", "--model-version", "1", "--dimension", "3"]

    def run(*arguments):
        code = main([*map(str, arguments)])
        return code, json.loads(capsys.readouterr().out)

    path.write_text(library.line(film, [1, 0, 0]) + "\n" + library.line(film, [0, 1, 0]), "utf-8")
    code, printed = run("import-embeddings", path, *space, "--strict")
    assert (code, printed["written"], printed["rejected"], printed["examples"][0]["number"]) == (1, False, {"duplicate": 1}, 2)
    path.write_text(library.line(film, [1, 0, 0]), "utf-8")
    assert run("import-embeddings", path, *space, "--dry-run")[1]["inserted"] == 1 and library.stored() == []
    code, printed = run("import-embeddings", path, *space)
    assert (code, printed["inserted"], printed["rejected"], printed["examples"]) == (0, 1, {}, [])
    # Only for domains that have vectors, and only once.
    assert [{domain: message.split()[0] for domain, message in run("index-embeddings", *space)[1].items()}
            for _ in range(2)] == [{"movie": "built"}, {"movie": "exists"}]
    rows = run("embeddings")[1]
    assert [(r["domain"], r["approved"], r["current"], r["missing"]) for r in rows] == [("anime", 1, 0, 1), ("movie", 1, 1, 0)]
    for arguments, message in ((("import-embeddings", tmp_path / "no.jsonl", *space), "Cannot read"),
                               (("import-embeddings", path, *space[:-1], 4), "has 3 dimensions, not 4"),
                               (("index-embeddings", *space[:3], "2", *space[4:]), "no usable vectors")):
        with pytest.raises(SystemExit, match=message):
            main([*map(str, arguments)])
