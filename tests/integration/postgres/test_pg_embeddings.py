"""Storing and comparing synthetic vectors. No model is chosen, so the sizes are arbitrary."""
import math

import pytest
from sqlalchemy.exc import DBAPIError, IntegrityError

from app.db.embeddings import EmbeddingSpace, nearest, register, save

OLD = EmbeddingSpace("synthetic", "1", 3)
NEW = EmbeddingSpace("synthetic", "2", 4)
SAME_SIZE = EmbeddingSpace("another", "1", 3)
KEYS = ["movie:vec:1", "movie:vec:2", "anime:vec:1"]


@pytest.fixture
def db(database):
    """A transaction that is always rolled back."""
    from app.db import make_engine
    engine = make_engine(database)
    with engine.connect() as connection:
        for key in KEYS:
            connection.exec_driver_sql(
                "INSERT INTO media_items (item_key, domain, source, external_id, title, provenance, schema_version) "
                "VALUES (%s, split_part(%s, ':', 1), 'vec', split_part(%s, ':', 3), '合成作品', '{}', 1)", (key,) * 3)
        yield connection
        connection.rollback()
    engine.dispose()


def fill(db, space, vectors):
    register(db, space)
    for key, vector in zip(KEYS, vectors):
        save(db, space, key, "hash", vector)


def test_cosine_similarity_orders_by_direction_not_length(db):
    fill(db, OLD, [[10, 0, 0], [1, 1, 0], [-1, 0, 0]])
    found = nearest(db, OLD, [0.5, 0, 0], limit=3)
    assert [key for key, _ in found] == KEYS
    assert [s for _, s in found] == pytest.approx([1, 1 / math.sqrt(2), -1])
    assert len(nearest(db, OLD, [0.5, 0, 0], limit=1)) == 1


def test_model_versions_live_side_by_side_without_mixing(db):
    fill(db, OLD, [[1, 0, 0], [0, 1, 0], [0, 0, 1]])
    fill(db, NEW, [[0, 0, 0, 1], [1, 0, 0, 0], [0, 1, 0, 0]])
    fill(db, SAME_SIZE, [[0, 1, 0], [0, 0, 1], [1, 0, 0]])
    assert nearest(db, OLD, [1, 0, 0], limit=1) == [("movie:vec:1", pytest.approx(1))]
    assert nearest(db, NEW, [1, 0, 0, 0], limit=1) == [("movie:vec:2", pytest.approx(1))]
    # Equal dimensions, so only the space keeps these two models apart.
    assert nearest(db, SAME_SIZE, [1, 0, 0], limit=1) == [("anime:vec:1", pytest.approx(1))]
    assert all(len(nearest(db, space, [1] * space.dimension, limit=99)) == 3 for space in (OLD, NEW, SAME_SIZE))


def test_wrong_dimensions_are_refused(db):
    register(db, OLD)
    register(db, OLD)
    with pytest.raises(ValueError, match="needs 3 dimensions, got 4"):
        save(db, OLD, KEYS[0], "hash", [1, 0, 0, 0])
    with pytest.raises(ValueError, match="needs 3 dimensions, got 2"):
        nearest(db, OLD, [1, 0], limit=1)
    with pytest.raises(ValueError, match="has 3 dimensions, not 5"):
        register(db, EmbeddingSpace("synthetic", "1", 5))


@pytest.mark.parametrize("dimension, vector", [(3, "[1,0,0,0]"), (4, "[1,0,0,0]"), (3, "[0,0,0]")])
def test_the_database_refuses_them_too(db, dimension, vector):
    register(db, OLD)
    with pytest.raises(IntegrityError):
        db.exec_driver_sql(
            "INSERT INTO media_embeddings (item_key, embedding_model, model_version, embedding_dimension, "
            "content_hash, embedding) VALUES (%s, 'synthetic', '1', %s, 'hash', %s)", (KEYS[0], dimension, vector))


def test_not_a_number_is_refused(db):
    register(db, OLD)
    with pytest.raises(DBAPIError):
        save(db, OLD, KEYS[0], "hash", [math.nan, 0, 0])


def test_saving_again_replaces_the_vector_and_its_content_hash(db):
    fill(db, OLD, [[1, 0, 0]])
    save(db, OLD, KEYS[0], "newer", [0, 1, 0])
    assert nearest(db, OLD, [0, 1, 0], limit=9) == [(KEYS[0], pytest.approx(1))]
    assert db.exec_driver_sql("SELECT content_hash FROM media_embeddings").all() == [("newer",)]


def test_the_documented_index_serves_the_query(db):
    """docs/agent/database.md: one partial index per space, added once a model is chosen."""
    fill(db, OLD, [[1, 0, 0], [1, 1, 0], [0, 0, 1]])
    fill(db, NEW, [[1, 0, 0, 0]])
    db.exec_driver_sql("CREATE INDEX synthetic_1 ON media_embeddings USING hnsw ((embedding::vector(3)) "
                       "vector_cosine_ops) WHERE embedding_model = 'synthetic' AND model_version = '1'")
    db.exec_driver_sql("SET LOCAL enable_seqscan = off")
    query = ("SELECT item_key FROM media_embeddings WHERE embedding_model = 'synthetic' AND model_version = '1' "
             "ORDER BY embedding::vector(3) <=> '[1,0,0]' LIMIT 2")
    assert "synthetic_1" in "\n".join(r[0] for r in db.exec_driver_sql("EXPLAIN " + query))
    assert [r[0] for r in db.exec_driver_sql(query)] == KEYS[:2]
