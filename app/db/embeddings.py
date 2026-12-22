"""Versioned item vectors. Every call names its space, so vectors of two models are never compared.

Storage only: producing embeddings and ranking with them belong to the recommendation module.
"""
from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from sqlalchemy import Connection, func, select
from sqlalchemy.dialects.postgresql import insert

from app.db.tables import embedding_spaces, media_embeddings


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
    known = db.execute(select(embedding_spaces.c.embedding_dimension).where(
        embedding_spaces.c.embedding_model == space.model,
        embedding_spaces.c.model_version == space.version)).scalar_one()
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
    """(item_key, cosine similarity), most similar first."""
    _check(space, query)
    distance = media_embeddings.c.embedding.cosine_distance(list(query))
    rows = db.execute(select(media_embeddings.c.item_key, (1 - distance).label("similarity")).where(
        media_embeddings.c.embedding_model == space.model, media_embeddings.c.model_version == space.version,
    ).order_by(distance, media_embeddings.c.item_key).limit(limit))
    return [(row.item_key, row.similarity) for row in rows]


def _check(space: EmbeddingSpace, vector: Sequence[float]) -> None:
    if len(vector) != space.dimension:
        raise ValueError(f"{space.model} {space.version} needs {space.dimension} dimensions, got {len(vector)}")
