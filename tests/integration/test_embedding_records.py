"""The format for vectors, and the invented data that stands in for them. Needs no database."""
import json
import math

import pytest

from app.catalog.embeddings import EmbeddingRecord, import_embeddings, parse
from app.db.embeddings import EmbeddingSpace, check_vector
from app.synthetic import SEMANTIC_FIELDS, Vectors, content_hash, embeddings, main, queries, records

SPACE = EmbeddingSpace("synthetic", "1", 2)
RECORD = {"schema_version": "1.0", "item_key": "movie:synthetic:101", "embedding_model": "synthetic",
          "model_version": "1", "dimension": 2, "content_hash": "0" * 64, "embedding": [0.01, 0.02]}
OMIT = object()


def read(space=SPACE, **changes):
    record = {k: v for k, v in {**RECORD, **changes}.items() if v is not OMIT}
    return parse(1, json.dumps(record).encode(), space)


def test_the_agreed_format_is_accepted():
    assert isinstance(read(), EmbeddingRecord)
    assert read(embedding=[1, -2]).embedding == [1.0, -2.0]
    assert isinstance(parse(1, b"\xef\xbb\xbf" + json.dumps(RECORD).encode() + b"\r\n", SPACE), EmbeddingRecord)


@pytest.mark.parametrize("changes, reason", [
    *(({name: OMIT}, "invalid") for name in RECORD),
    *(({name: None}, "invalid") for name in RECORD),
    ({"schema_version": "1.1"}, "invalid"), ({"schema_version": 1.0}, "invalid"), ({"unexpected": 1}, "invalid"),
    ({"item_key": "movie:1"}, "invalid"), ({"item_key": "book:synthetic:1"}, "invalid"),
    ({"item_key": "movie:synthetic:a\x00"}, "invalid"), ({"content_hash": "A" * 64}, "invalid"),
    ({"content_hash": "0" * 63}, "invalid"), ({"dimension": "2"}, "invalid"), ({"dimension": 2.5}, "invalid"),
    # A vector has to be as long as it says, finite, and usable for cosines in single precision.
    ({"embedding": [0.01]}, "invalid"), ({"embedding": [0.01, 0.02, 0.03]}, "invalid"), ({"embedding": []}, "invalid"),
    ({"embedding": [0, 0]}, "invalid"), ({"embedding": [0.0, -0.0]}, "invalid"), ({"embedding": [1e-30, 0]}, "invalid"),
    ({"embedding": [1e30, 0]}, "invalid"), ({"embedding": [math.nan, 1]}, "invalid"),
    ({"embedding": [math.inf, 1]}, "invalid"), ({"embedding": ["0.1", 0.2]}, "invalid"),
    ({"embedding": [True, 0.2]}, "invalid"), ({"embedding": [None, 0.2]}, "invalid"),
    ({"embedding": "[0.1,0.2]"}, "invalid"), ({"embedding": [[0.1, 0.2]]}, "invalid"),
    # Another space, even one of the same size, is not what was asked for.
    ({"embedding_model": "other"}, "other_space"), ({"model_version": "2"}, "other_space"),
    ({"dimension": 3, "embedding": [1, 2, 3]}, "other_space"),
    ({"item_key": "movie:movielens:1"}, "research_only"), ({"item_key": "anime:mal:5114"}, "research_only"),
    ({"research_only": True}, "research_only"), ({"provenance": {"dataset": "MovieLens 32M"}}, "research_only"),
])
def test_anything_else_is_rejected(changes, reason):
    result = read(**changes)
    assert not isinstance(result, EmbeddingRecord) and result.reason == reason, result


@pytest.mark.parametrize("line", [b"", b"{", b"\xff", b"[" * 100_000, b"[]", b"1",
                                  json.dumps(RECORD).replace("0.01", "1e999").encode(),
                                  json.dumps(RECORD).replace("101", "\\ud800").encode()],
                         ids=["empty", "cut off", "not UTF-8", "nested too deeply", "list", "number", "infinite",
                              "half a character"])
def test_unreadable_lines_are_reported(line):
    assert parse(7, line, SPACE).number == 7


def test_problems_never_repeat_the_data():
    for changes in ({"embedding": [123.456]}, {"embedding": ["123.456", 1]}, {"content_hash": "123.456"}):
        assert "123.456" not in read(**changes).problem


@pytest.mark.parametrize("space", [
    EmbeddingSpace("synthetic", "latest", 2), EmbeddingSpace("synthetic", "Main", 2), EmbeddingSpace("synthetic", "", 2),
    EmbeddingSpace(" synthetic", "1", 2), EmbeddingSpace("m" * 201, "1", 2), EmbeddingSpace("movielens-als", "1", 2),
    EmbeddingSpace("anime-compass", "1", 2)])
def test_a_space_needs_a_lasting_name_and_no_research_model(space):
    with pytest.raises(ValueError):
        import_embeddings(None, [], space)  # Refused before the database is needed.


def test_the_hash_is_of_exactly_the_cleared_text():
    import hashlib
    record = {**json.loads(next(records(1))), "title": "  光之\u3000匣  "}
    expected = hashlib.sha256("title: 光之 匣".encode()).hexdigest()
    assert content_hash(record, ["title"]) == expected
    assert content_hash(record, ["title", "tags"]) != expected
    with pytest.raises(ValueError, match="no text"):
        content_hash(record, [])


def test_the_invented_data_is_always_the_same(tmp_path):
    space = EmbeddingSpace("synthetic", "1", 16)
    lines = list(embeddings(space, records(50)))
    assert lines == list(embeddings(space, records(50)))
    assert queries(space, 5) == queries(space, 5)
    assert all(isinstance(parse(n, line, space), EmbeddingRecord) for n, line in enumerate(lines))
    # Every space has directions of its own, like real models.
    assert lines != list(embeddings(EmbeddingSpace("synthetic", "2", 16), records(50)))
    main([str(tmp_path / "new"), "--size", "50", "--dimension", "16"])
    written = {p.name: p.read_text("utf-8").splitlines() for p in (tmp_path / "new").iterdir()}
    assert written["embeddings.jsonl"] == lines and written["catalog.jsonl"] == list(records(50))
    assert [json.loads(q) for q in written["queries.jsonl"]] == queries(space, 20)


def test_works_that_share_labels_are_closer_than_others():
    space = EmbeddingSpace("synthetic", "1", 64)
    vectors = Vectors(space)
    a, b, c = (vectors.of(labels, seed) for labels, seed in (
        (["标签001", "标签002"], "a"), (["标签001", "标签002"], "b"), (["标签003", "标签004"], "c")))
    check_vector(space, a)
    assert sum(map(float.__mul__, a, b)) > sum(map(float.__mul__, a, c)) + 0.2
    assert len(SEMANTIC_FIELDS) == 4
