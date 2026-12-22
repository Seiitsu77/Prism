"""Reads candidates from the approved catalogue. docs/agent/model-serving.md describes the design.

PostgreSQL decides on every request which items qualify, so a change is visible to the next request.
Only the converted records are kept in memory. An approved version never changes, so a kept record
is either the right version or not used.
"""
from __future__ import annotations

import gc
import logging
import threading
from collections.abc import Collection, Sequence
from dataclasses import dataclass
from typing import Any

from backend.domains.media import Media, clean
from sqlalchemy import ARRAY, BigInteger, Engine, Text, all_, func, literal, or_, select

from app.catalog.media import to_media
from app.db.connection import available, check_ready
from app.db.tables import catalog_entries, catalog_revisions
from app.schemas import LENGTH_FIELD

logger = logging.getLogger("prism.catalog")

# Converted records kept in memory. When this is reached, all are dropped and loaded again as needed.
MAX_KEPT = 200_000
# From this many new records on, the garbage collector is told to leave them alone.
_MANY = 1000


@dataclass(frozen=True)
class Candidates:
    revision: int  # Of the catalogue they were read from.
    items: list[Media]


class PostgresCatalog:
    def __init__(self, engine: Engine, *, max_kept: int = MAX_KEPT) -> None:
        self._engine = engine
        self._max_kept = max_kept
        self._kept: dict[str, tuple[int, Media]] = {}
        self._loading = threading.Lock()

    def candidates(self, domain: str, *, themes: Sequence[str] = (), maximum: int | None = None,
                   excluded: Collection[str] = (), revision: int | None = None) -> Candidates:
        """Every item that can pass the engine's own checks, in no particular order.

        The conditions only save work: the engine repeats them. Nothing is cut off here, because that
        would mean ranking before the engine does. `revision` looks at the catalogue as it was then.
        """
        entry = catalog_entries.c
        wanted = select(entry.item_key, entry.from_revision).where(entry.domain == domain)
        if revision is None:
            wanted = wanted.where(entry.to_revision.is_(None))
        else:
            wanted = wanted.where(entry.from_revision <= revision,
                                  or_(entry.to_revision.is_(None), entry.to_revision > revision))
        if themes:
            wanted = wanted.where(entry.labels.op("&&")(literal([clean(t) for t in themes], ARRAY(Text))))
        if maximum is not None:
            wanted = wanted.where(entry[LENGTH_FIELD[domain]] <= maximum)  # Never true if the length is unknown.
        if excluded:
            wanted = wanted.where(entry.item_key != all_(literal(list(excluded), ARRAY(Text))))
        # Both reads see the same moment, so the revision is the one that the items belong to.
        moment = self._engine.execution_options(isolation_level="REPEATABLE READ")
        with available():
            with moment.begin() as db:
                current = db.execute(select(func.max(catalog_revisions.c.revision))).scalar_one()
                rows = db.execute(wanted).all()
            return Candidates(current if revision is None else revision, self._records(rows))

    def check(self) -> None:
        check_ready(self._engine)

    def warn_if_empty(self) -> None:
        """An empty catalogue is valid, but usually somebody imported records and did not approve them."""
        with self._engine.begin() as db:
            if not db.scalar(select(select(catalog_entries).where(catalog_entries.c.to_revision.is_(None)).exists())):
                logger.warning("No approved records in the catalogue. Run: python -m app.db approve --help")

    def _records(self, wanted: Sequence[Any]) -> list[Media]:
        found, missing = self._look_up(wanted)
        if missing:
            # One request loads, and the others that need the same records find them afterwards.
            with self._loading:
                late, missing = self._look_up(missing)
                found += late + (self._load(missing) if missing else [])
        return found

    def _look_up(self, wanted: Sequence[Any]) -> tuple[list[Media], list[Any]]:
        found, missing, kept = [], [], self._kept
        for row in wanted:
            key, version = row
            known = kept.get(key)
            if known and known[0] == version:
                found.append(known[1])
            else:
                missing.append(row)
        return found, missing

    def _load(self, wanted: Sequence[Any]) -> list[Media]:
        entry = catalog_entries.c
        asked = func.unnest(literal([key for key, _ in wanted], ARRAY(Text)),
                            literal([version for _, version in wanted], ARRAY(BigInteger))
                            ).table_valued("item_key", "from_revision", name="asked").render_derived()
        with self._engine.begin() as db:
            rows = db.execute(select(entry.item_key, entry.from_revision, entry.record, entry.semantic_fields).join(
                asked, (entry.item_key == asked.c.item_key) & (entry.from_revision == asked.c.from_revision))).all()
        if len(rows) != len(wanted):
            raise RuntimeError("approved records were deleted while they were being read")
        loaded = {key: (version, to_media(record, fields)) for key, version, record, fields in rows}
        if len(self._kept) + len(loaded) > self._max_kept:
            self._kept.clear()
        self._kept.update(loaded)
        if len(loaded) >= _MANY:
            # Every full collection would look through all of them again, and stop the whole process
            # meanwhile. They contain no cycles, so they are still freed as soon as they are dropped.
            gc.unfreeze()
            gc.collect()
            gc.freeze()
        return [media for _, media in loaded.values()]
