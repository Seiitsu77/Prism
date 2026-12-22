"""How approved texts are identified, and the parts of the export and report that need no database."""
import hashlib
import json

import pytest

from app.catalog import media as mapping
from app.catalog.media import REPRESENTATION, check_representation, content_hash
from app.catalog.quality import FIELDS, _distribution, render
from app.catalog.texts import export_texts
from app.db.embeddings import EmbeddingSpace
from app.db.tables import media_items
from app.synthetic import SEMANTIC_FIELDS, embed, embeddings, main, records
from backend.domains import media as shared
from backend.domains.media import TEXT_FIELDS, Media, Provenance

SPACE = EmbeddingSpace("synthetic", "1", 16)


def test_texts_are_written_as_the_version_says():
    """If this fails, vectors made from now on do not fit the old ones: see REPRESENTATION."""
    assert REPRESENTATION == "semantic-text-1"
    check_representation()


@pytest.mark.parametrize("change", [
    lambda text: text.replace(": ", "："), lambda text: text.replace(" | ", ", "), lambda text: text + "\n",
    lambda text: text.lower(), lambda text: "\n".join(reversed(text.split("\n"))), lambda text: text.partition("\n")[0],
    lambda text: None], ids=["label", "separator", "ending", "case", "order", "fields", "nothing"])
def test_another_way_of_writing_is_noticed(monkeypatch, tmp_path, change):
    write = shared.build_semantic_text
    monkeypatch.setattr(shared, "build_semantic_text", lambda item: change(write(item) or "") or None)
    with pytest.raises(ValueError, match="no longer written as in semantic-text-1"):
        check_representation()
    with pytest.raises(ValueError, match="approve the items again"):
        export_texts(None, tmp_path / "texts.jsonl")  # Refused before the database is needed.
    assert list(tmp_path.iterdir()) == []


def test_writing_empty_fields_is_noticed(monkeypatch):
    write = shared.build_semantic_text
    monkeypatch.setattr(shared, "build_semantic_text",
                        lambda item: (write(item) or "") + ("" if item.themes else "\nthemes: "))
    with pytest.raises(ValueError):
        check_representation()


def test_a_further_field_alone_is_no_other_way_of_writing(monkeypatch):
    """Texts without it stay the same, so their vectors stay usable."""
    monkeypatch.setattr(shared, "TEXT_FIELDS", (*TEXT_FIELDS, "studios"))
    check_representation()


def test_an_existing_file_is_never_replaced(tmp_path):
    path = tmp_path / "texts.jsonl"
    path.write_text("precious")
    with pytest.raises(FileExistsError):
        export_texts(None, path)
    assert path.read_text() == "precious" and list(tmp_path.iterdir()) == [path]


def exported(record, fields=SEMANTIC_FIELDS):
    media = Media(item_key=record["item_key"], provenance=Provenance("s", tuple(fields)),
                  **{name: record[name] for name in TEXT_FIELDS if record.get(name)})
    return json.dumps({"item_key": media.item_key, "semantic_text": media.semantic_text, "content_hash": content_hash(media)},
                      ensure_ascii=False)


def test_the_stand_in_encoder_gives_the_same_vectors_from_texts_as_from_records(tmp_path):
    catalogue = list(records(40))
    lines = [exported(json.loads(line)) for line in catalogue]
    assert list(embed(SPACE, lines)) == list(embeddings(SPACE, catalogue))
    texts = tmp_path / "texts.jsonl"
    texts.write_text("\n".join(lines) + "\n", "utf-8")
    main([str(tmp_path / "new"), "--texts", str(texts), "--dimension", "16"])
    assert [p.name for p in (tmp_path / "new").iterdir()] == ["embeddings.jsonl"]
    assert (tmp_path / "new" / "embeddings.jsonl").read_text("utf-8").splitlines() == list(embeddings(SPACE, catalogue))


def test_the_stand_in_encoder_works_for_any_text_and_checks_it():
    record = {"item_key": "movie:synthetic:1", "title": "光之匣: 一", "themes": ["自创标签"]}
    [line] = embed(SPACE, [exported(record)])
    assert [line] == list(embed(SPACE, [exported(record)])) and len(json.loads(line)["embedding"]) == 16
    assert json.loads(line)["content_hash"] == hashlib.sha256("title: 光之匣: 一\nthemes: 自创标签".encode()).hexdigest()
    assert list(embed(SPACE, [exported(record, ["title"])])) != [line]
    with pytest.raises(ValueError, match="movie:synthetic:1: the text does not match"):
        list(embed(SPACE, [exported(record).replace("光之匣", "别的")]))


def test_every_column_of_the_catalogue_is_in_the_report_or_no_metadata():
    identity = {"item_key", "domain", "source", "external_id", "provenance", "schema_version", "created_at", "updated_at"}
    assert {column.name for column in media_items.columns} == {*FIELDS, *identity} - {"relations"}
    assert FIELDS[:len(TEXT_FIELDS)] == TEXT_FIELDS and len(set(FIELDS)) == len(FIELDS)


@pytest.mark.parametrize("lengths, expected", [
    ([], None), ([7], dict(min=7, max=7, p10=7, p50=7, p90=7, p99=7)),
    ([3, 1, 2], dict(min=1, max=3, p10=1, p50=2, p90=3, p99=3)),
    (range(200, 0, -1), dict(min=1, max=200, p10=20, p50=100, p90=180, p99=198))])
def test_lengths_are_summed_up_by_values_that_really_occur(lengths, expected):
    assert _distribution(lengths) == expected


def test_the_report_for_people_is_plain_ascii_even_without_any_items():
    texts = dict.fromkeys(("usable", "no_field_cleared", "empty", "outdated_approval", "research_only", "exportable",
                           "names_only", "insufficient", "duplicates"), 0) | {"characters": None}
    report = {"catalog_revision": 0, "representation_version": REPRESENTATION, "representation_is_current": False,
              "total": {"imported": 0, "approved": 0, "texts": texts}, "groups": [],
              "vectors": [{"space": {"model": "模型", "version": "1", "dimension": 3}, "domain": "movie", "source": "s",
                           "approved": 0, "current": 0, "stale": 0, "missing": 0, "without_text": 0, "revoked": 2}]}
    shown = render(report)
    assert shown.isascii() and "2 revoked" in shown and "WARNING: the code writes texts in another way" in shown


def test_the_hash_is_that_of_the_whole_text():
    media = Media(item_key="movie:s:1", title="片", tags=("乙", "甲"), provenance=Provenance("s", ("title", "tags")))
    assert mapping.content_hash(media) == hashlib.sha256("title: 片\ntags: 乙 | 甲".encode()).hexdigest()
