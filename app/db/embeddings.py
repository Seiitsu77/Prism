"""Versioned item vectors. Every call names its space, so vectors of two models are never compared.

Storage only: producing embeddings and ranking with them belong to the recommendation module. What
may be stored is decided in app/catalog/embeddings.py, and what may be found in app/catalog/semantic.py.
"""
from __future__ import annotations

import hashlib
import json
from collections.abc import Sequence
from dataclasses import dataclass
from math import hypot, isfinite

from pgvector.sqlalchemy import HALFVEC
from sqlalchemy import ColumnElement, Connection, Engine, cast, func, select, text
from sqlalchemy.dialects.postgresql import insert

from app.db.connection import DatabaseNotReady
from app.db.tables import embedding_spaces, media_embeddings

# pgvector computes cosines in single precision. Beyond these lengths the squares do not fit.
SHORTEST, LONGEST = 1e-9, 1e9
# The most that pgvector can index, with two bytes per number. Longer vectors are searched exactly.
MAX_INDEXED = 4000


@dataclass(frozen=True)
class EmbeddingSpace:
    model: str
    version: str
    dimension: int


def register(db: Connection, space: EmbeddingSpace) -> None:
    """Safe to repeat. A new dimension needs a new version."""
    db.execute(insert(embedding_spaces).values(
        embedding_model=space.model, model_version=space.version, embedding_dimension=space.dimension,
    ).on_conflict_do_nothing())
    check_dimension(space, db.scalar(select(registered_dimension(space))))


def registered_dimension(space: EmbeddingSpace) -> ColumnElement[int | None]:
    """For use in a query. Null if the space is unknown."""
    return select(embedding_spaces.c.embedding_dimension).where(
        embedding_spaces.c.embedding_model == space.model,
        embedding_spaces.c.model_version == space.version).scalar_subquery()


def check_dimension(space: EmbeddingSpace, known: int | None) -> None:
    if known is None:
        raise ValueError(f"unknown embedding space: {space.model} {space.version}")
    if known != space.dimension:
        raise ValueError(f"{space.model} {space.version} has {known} dimensions, not {space.dimension}")


def save(db: Connection, space: EmbeddingSpace, item_key: str, content_hash: str, vector: Sequence[float]) -> None:
    """Add or replace one item's vector. `content_hash` identifies the text it was computed from."""
    _check(space, vector)
    new = {"embedding_dimension": space.dimension, "content_hash": content_hash, "embedding": list(vector)}
    db.execute(insert(media_embeddings).values(
        item_key=item_key, embedding_model=space.model, model_version=space.version, **new,
    ).on_conflict_do_update(constraint="pk_media_embeddings", set_=new | {"created_at": func.now()}))


def nearest(db: Connection, space: EmbeddingSpace, query: Sequence[float], limit: int) -> list[tuple[str, float]]:
    """(item_key, cosine similarity), most similar first.

    Everything that is stored, approved or not. Anything meant for users goes through SemanticRetrieval.
    """
    _check(space, query)
    distance = media_embeddings.c.embedding.cosine_distance(list(query))
    rows = db.execute(select(media_embeddings.c.item_key, (1 - distance).label("similarity")).where(
        *belongs_to(space)).order_by(distance, media_embeddings.c.item_key).limit(limit))
    return [(row.item_key, row.similarity) for row in rows]


def belongs_to(space: EmbeddingSpace) -> tuple[ColumnElement[bool], ...]:
    """The dimension follows from the others. It is here because the index has it as a condition as well."""
    vector = media_embeddings.c
    return (vector.embedding_model == space.model, vector.model_version == space.version,
            vector.embedding_dimension == space.dimension)


def _check(space: EmbeddingSpace, vector: Sequence[float]) -> None:
    if len(vector) != space.dimension:
        raise ValueError(f"{space.model} {space.version} needs {space.dimension} dimensions, got {len(vector)}")


def check_vector(space: EmbeddingSpace, vector: Sequence[float]) -> None:
    """Can cosines be computed with it? Messages never contain the numbers."""
    _check(space, vector)
    if not all(map(isfinite, vector)):
        raise ValueError("a vector must consist of finite numbers")
    if not SHORTEST <= hypot(*vector) <= LONGEST:
        raise ValueError("a vector must not be zero, or too short or long to compare")


# HNSW indexes: one for each space and domain, because a search is always within one of each. They
# hold unit vectors in half precision, which is a third of the size and finds the same neighbours.


def indexed(space: EmbeddingSpace) -> ColumnElement[Sequence[float]]:
    """The indexed expression. Only a query that orders by exactly this can use the index."""
    return cast(func.l2_normalize(media_embeddings.c.embedding), HALFVEC(space.dimension))


def index_name(space: EmbeddingSpace, domain: str) -> str:
    identity = json.dumps([space.model, space.version, space.dimension, domain])
    return "hnsw_" + hashlib.sha256(identity.encode()).hexdigest()[:16]


def build_index(engine: Engine, space: EmbeddingSpace, domain: str, *, memory: str = "256MB") -> bool:
    """False if there is one already. Searches continue meanwhile, and imports of vectors wait.

    `memory` is for this one operation. If the index does not fit, building it takes much longer.
    """
    if space.dimension > MAX_INDEXED:
        raise ValueError(f"vectors of more than {MAX_INDEXED} dimensions cannot be indexed, only searched exactly")
    name = index_name(space, domain)
    with engine.begin() as db:
        check_dimension(space, db.scalar(select(registered_dimension(space))))
        installed = db.scalar(text("SELECT extversion FROM pg_extension WHERE extname = 'vector'"))
        if tuple(map(int, installed.split(".")[:2])) < (0, 8):
            raise DatabaseNotReady(f"pgvector {installed} cannot search a filtered index reliably, 0.8 or later can")
        db.execute(text("SELECT set_config('statement_timeout', '0', true), "
                        "set_config('maintenance_work_mem', :memory, true)"), {"memory": memory})
        # Two builds take turns, and reading goes on.
        db.execute(text("LOCK TABLE media_embeddings IN SHARE ROW EXCLUSIVE MODE"))
        if db.scalar(select(func.to_regclass(name))) is not None:
            return False
        # Indexes cannot take parameters, so PostgreSQL does the quoting. The dimension is a condition
        # because an index is also built over deleted rows that somebody may still be reading.
        create = db.scalar(text("""
            SELECT format('CREATE INDEX %I ON media_embeddings '
                          'USING hnsw ((l2_normalize(embedding)::halfvec(%s)) halfvec_cosine_ops) '
                          'WHERE embedding_model = %L AND model_version = %L AND embedding_dimension = %s '
                          'AND domain = %L',
                          CAST(:name AS text), CAST(:dimension AS int), CAST(:model AS text),
                          CAST(:version AS text), CAST(:dimension AS int), CAST(:domain AS text))"""),
            {"name": name, "dimension": space.dimension, "model": space.model, "version": space.version,
             "domain": domain})
        with db.connection.cursor() as cursor:  # SQLAlchemy would take a % in a name for a placeholder.
            cursor.execute(create)
        db.execute(text("ANALYZE media_embeddings"))
    return True
