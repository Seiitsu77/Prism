"""Finds the approved items whose text is closest to a query vector.

Internal, and not used by any endpoint. It neither computes the query vector nor ranks what to
recommend: it returns cosine similarities, and what they are worth is for the recommendation module
to decide. docs/agent/semantic-retrieval.md describes the design.
"""
from __future__ import annotations

from collections.abc import Collection, Sequence
from dataclasses import dataclass, field
from math import hypot
from typing import Any

from backend.domains.media import Media
from sqlalchemy import ARRAY, Connection, Engine, Row, Text, any_, func, literal, select, text

from app.catalog import rights
from app.catalog.permissions import NEEDS
from app.catalog.serving import VERSION, PostgresCatalog, not_from, qualifying, served
from app.db.connection import available
from app.db.embeddings import (
    EmbeddingSpace,
    belongs_to,
    check_dimension,
    check_vector,
    index_name,
    indexed,
    registered_dimension,
)
from app.db.tables import catalog_entries, catalog_revisions, media_embeddings
from app.schemas import parse_filters

MAX_LIMIT = 1000
# The most items whose neighbours are looked for at a time. Each of them is a search of its own.
MAX_INTERESTS = 5


@dataclass(frozen=True)
class Approximate:
    """Allows the HNSW index. Higher numbers find more of the true neighbours and take longer."""
    ef_search: int = 200  # How many neighbours the index considers at a time. Never less than the limit.
    max_scan_tuples: int = 20_000  # How many it looks at before it gives up on a filter.
    # With this many items or fewer, all of them are compared: that is exact and takes about as long.
    few: int = 2000

    def __post_init__(self) -> None:
        if not 1 <= self.ef_search <= 1000 or self.max_scan_tuples < 1 or self.few < 0:
            raise ValueError("ef_search must be from 1 to 1000, max_scan_tuples positive and few not negative")


@dataclass(frozen=True)
class Match:
    item: Media
    similarity: float  # Cosine, from -1 to 1. Only comparable within one embedding space.


@dataclass(frozen=True)
class Matches:
    revision: int  # Of the catalogue they were found in.
    exact: bool  # False if the index was used, so that a closer item may be missing.
    items: list[Match]  # The most similar first, and equally similar ones by key.


@dataclass(frozen=True)
class Neighbours:
    revision: int  # Of the catalogue they were found in.
    interests: int = 0  # How many of the given items had a usable vector and were searched for.
    exact: bool = True
    similarity: dict[str, float] = field(default_factory=dict)  # To the closest of them, by item key.


class SemanticRetrieval:
    def __init__(self, engine: Engine, catalog: PostgresCatalog) -> None:
        self._engine = engine
        self._catalog = catalog

    def knows(self, space: EmbeddingSpace) -> bool:
        """Whether anybody has stored vectors in it. Raises ValueError if they have another dimension."""
        with available(), self._engine.begin() as db:
            dimension = db.scalar(select(registered_dimension(space)))
        if dimension is not None:
            check_dimension(space, dimension)
        return dimension is not None

    def search(self, space: EmbeddingSpace, query: Sequence[float], filters: dict[str, Any], *, limit: int,
               excluded: Collection[str] = (), revision: int | None = None,
               approximate: Approximate | None = None) -> Matches:
        """Up to `limit` items that pass `filters`, which look the same as for the engine.

        An item without a vector of its approved text in this space cannot be found, and neither can one whose
        source may not be shown or embedded now. Fewer than
        `limit` are only returned if there are no more. `revision` searches the catalogue as it was
        then, and leaves out items whose text has been embedded anew since.

        Exact unless `approximate` is given, and even then if the index cannot help.
        """
        wanted = parse_filters(filters)
        check_vector(space, query)
        if not 1 <= limit <= MAX_LIMIT:
            raise ValueError(f"limit must be from 1 to {MAX_LIMIT}")
        conditions = qualifying(wanted.domain, themes=wanted.themes, maximum=wanted.length_limit,
                                excluded=excluded, revision=revision)
        # All reads see the same moment, so a withdrawal or import counts entirely or not at all.
        moment = self._engine.execution_options(isolation_level="REPEATABLE READ")
        with available():
            with moment.begin() as db:
                current, dimension, has_index = db.execute(select(
                    select(func.max(catalog_revisions.c.revision)).scalar_subquery(), registered_dimension(space),
                    func.to_regclass(index_name(space, wanted.domain)).is_not(None))).one()
                check_dimension(space, dimension)
                conditions += self._not_blocked(db, current, wanted.domain)
                if not (approximate and has_index and _more_than(db, approximate.few, conditions)):
                    approximate = None
                rows, exact = _nearest(db, space, wanted.domain, query, conditions, limit, approximate)
            items = {media.item_key: media for media in self._catalog.records([row.version for row in rows])}
        return Matches(current if revision is None else revision, exact,
                       [Match(items[row.item_key], row.similarity) for row in rows])

    def _not_blocked(self, db: Connection, current: int, domain: str) -> list[Any]:
        """Vectors only count while their source may be shown and also be embedded."""
        return not_from(domain, self._catalog.blocked(
            db, current, rights.current(self._engine, db), *NEEDS["served"], *NEEDS["vectors"]))

    def neighbours(self, space: EmbeddingSpace, items: Sequence[str], filters: dict[str, Any], *, limit: int,
                   excluded: Collection[str] = (), avoided: Sequence[str] = (), revision: int | None = None,
                   approximate: Approximate | None = None) -> Neighbours:
        """What is similar to at least one of `items`: up to `limit` for each, and none of them themselves.

        Only the first MAX_INTERESTS of `items` that have a vector of their approved text count, and
        only those from the domain of `filters`. If there are none, or nobody ever stored a vector in
        this space, nothing is found. The same goes for what may not be embedded any more. The rest is as for `search`.
        """
        wanted = parse_filters(filters)
        if not 1 <= limit <= MAX_LIMIT:
            raise ValueError(f"limit must be from 1 to {MAX_LIMIT}")
        conditions = qualifying(wanted.domain, themes=wanted.themes, maximum=wanted.length_limit,
                                excluded=[*excluded, *items], avoided=avoided, revision=revision)
        names, vector = literal(list(items), ARRAY(Text)), media_embeddings.c
        moment = self._engine.execution_options(isolation_level="REPEATABLE READ")
        best: dict[str, float] = {}
        exact = True
        with available(), moment.begin() as db:
            current, has_index = db.execute(select(
                select(func.max(catalog_revisions.c.revision)).scalar_subquery(),
                func.to_regclass(index_name(space, wanted.domain)).is_not(None))).one()
            conditions += (allowed := self._not_blocked(db, current, wanted.domain))
            # The filters are about what is looked for, not about what the user liked.
            usable = _approved(select(vector.embedding), space, wanted.domain,
                               [vector.item_key == any_(names), *served(revision), *allowed]).order_by(
                func.array_position(names, vector.item_key)).limit(MAX_INTERESTS)
            queries = db.execute(usable).scalars().all() if items else []
            if not (queries and approximate and has_index and _more_than(db, approximate.few, conditions)):
                approximate = None
            for query in queries:
                rows, complete = _nearest(db, space, wanted.domain, query, conditions, limit, approximate)
                exact = exact and complete
                for row in rows:
                    best[row.item_key] = max(best.get(row.item_key, -1.0), row.similarity)
        return Neighbours(current if revision is None else revision, len(queries), exact, best)


def _nearest(db: Connection, space: EmbeddingSpace, domain: str, query: Sequence[float], conditions: Sequence[Any],
             limit: int, approximate: Approximate | None) -> tuple[Sequence[Row[Any]], bool]:
    """The closest items, and whether that is certain."""
    if approximate:
        rows = nearest_by_index(db, space, domain, query, conditions, limit, approximate)
        if len(rows) == limit:
            return rows, False
        # The index gave up too early, or there really are no more.
    return nearest_exactly(db, space, domain, query, conditions, limit), True


def nearest_exactly(db: Connection, space: EmbeddingSpace, domain: str, query: Sequence[float],
                    conditions: Sequence[Any], limit: int) -> Sequence[Row[Any]]:
    """Compares every item. It orders by an expression that no index has, so this can never be approximate."""
    distance = media_embeddings.c.embedding.cosine_distance(list(query))
    # Keys in code point order, as Python and the contract sort them, whatever the server's locale is.
    return db.execute(_eligible(space, domain, distance, conditions).order_by(
        distance, media_embeddings.c.item_key.collate("C")).limit(limit)).all()


def nearest_by_index(db: Connection, space: EmbeddingSpace, domain: str, query: Sequence[float],
                     conditions: Sequence[Any], limit: int, settings: Approximate,
                     *, iterative: bool = True) -> list[Row[Any]]:
    """What the HNSW index finds. May be fewer than `limit` even though there are more.

    The settings apply until the end of the transaction, except that sorting is allowed again.
    """
    _set(db, {
        # Conditions are checked after the index. If too few items pass, it goes on and looks further.
        "hnsw.iterative_scan": "relaxed_order" if iterative else "off",
        "hnsw.ef_search": str(min(1000, max(settings.ef_search, limit))),
        "hnsw.max_scan_tuples": str(settings.max_scan_tuples),
        # A partial index can only be chosen if the plan is made for these very values.
        "plan_cache_mode": "force_custom_plan",
        # PostgreSQL multiplies the odds of equal keys and equal hashes, expects a single row and so
        # would rather sort them all.
        "enable_sort": "off"})
    length = hypot(*query)
    distance = media_embeddings.c.embedding.cosine_distance(list(query))
    rows = db.execute(_eligible(space, domain, distance, conditions).order_by(
        indexed(space).cosine_distance([value / length for value in query])).limit(limit)).all()
    _set(db, {"enable_sort": "on"})
    # The index works with rounded numbers and not quite in order.
    return sorted(rows, key=lambda row: (-row.similarity, row.item_key))


def _eligible(space: EmbeddingSpace, domain: str, distance: Any, conditions: Sequence[Any]) -> Any:
    return _approved(select(media_embeddings.c.item_key, VERSION.label("version"), (1 - distance).label("similarity")),
                     space, domain, conditions)


def _approved(columns: Any, space: EmbeddingSpace, domain: str, conditions: Sequence[Any]) -> Any:
    """Only vectors of exactly the text that is approved. Every search has to start from here."""
    vector, entry = media_embeddings.c, catalog_entries.c
    return columns.join_from(
        media_embeddings, catalog_entries,
        (entry.item_key == vector.item_key) & (entry.semantic_hash == vector.content_hash)
    ).where(*belongs_to(space), vector.domain == domain, *conditions)


def _more_than(db: Connection, few: int, conditions: Sequence[Any]) -> bool:
    """Stops counting as soon as the answer is known."""
    some = select(literal(1)).select_from(catalog_entries).where(*conditions).limit(few + 1).subquery()
    return db.scalar(select(func.count()).select_from(some)) > few


def _set(db: Connection, settings: dict[str, str]) -> None:
    """Until the end of this transaction."""
    calls = ", ".join(f"set_config('{name}', :v{n}, true)" for n, name in enumerate(settings))
    db.execute(text(f"SELECT {calls}"), {f"v{n}": value for n, value in enumerate(settings.values())})
