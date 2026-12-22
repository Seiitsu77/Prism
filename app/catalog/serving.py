"""Reads candidates from the approved catalogue. docs/agent/model-serving.md describes the design.

PostgreSQL decides on every request which items qualify, so a change is visible to the next request.
Only converted records are kept in memory, by version. An approved version never changes, so a kept
record is never out of date. At worst, nobody asks for it any more.
"""
from __future__ import annotations

import logging
import threading
from collections.abc import Collection, Sequence
from dataclasses import dataclass
from itertools import islice

from backend.domains.media import Media, clean
from sqlalchemy import ARRAY, BigInteger, ColumnElement, Engine, Text, all_, cast, func, literal, or_, select

from app.catalog.media import to_media
from app.db.connection import available, check_ready
from app.db.tables import catalog_entries, catalog_revisions
from app.schemas import LENGTH_FIELD

logger = logging.getLogger("prism.catalog")

# The most converted records kept in memory, at about 2 KB each.
MAX_KEPT = 200_000


@dataclass(frozen=True)
class Candidates:
    revision: int  # Of the catalogue they were read from.
    items: list[Media]


# "3 movie:synthetic:7" is what revision 3 approved for that item. Neither part contains a space.
VERSION = cast(catalog_entries.c.from_revision, Text) + " " + catalog_entries.c.item_key


def _item_key(version: str) -> str:
    return version.partition(" ")[2]


def qualifying(domain: str, *, themes: Sequence[str] = (), maximum: int | None = None,
               excluded: Collection[str] = (), revision: int | None = None) -> list[ColumnElement[bool]]:
    """The conditions on catalog_entries that every kind of retrieval has in common.

    They only save work where the engine repeats them. `revision` looks at the catalogue as it was then.
    """
    entry = catalog_entries.c
    conditions = [entry.domain == domain]
    if revision is None:
        conditions.append(entry.to_revision.is_(None))
    else:
        conditions += [entry.from_revision <= revision, or_(entry.to_revision.is_(None), entry.to_revision > revision)]
    if themes:
        conditions.append(entry.labels.op("&&")(literal([clean(t) for t in themes], ARRAY(Text))))
    if maximum is not None:
        conditions.append(entry[LENGTH_FIELD[domain]] <= maximum)  # Never true if the length is unknown.
    if excluded:
        conditions.append(entry.item_key != all_(literal(list(excluded), ARRAY(Text))))
    return conditions


class PostgresCatalog:
    def __init__(self, engine: Engine, *, max_kept: int = MAX_KEPT) -> None:
        if max_kept < 0:
            raise ValueError("max_kept must not be negative")
        self._engine = engine
        self._max_kept = max_kept
        # By version, written as in VERSION. Read without the lock and changed only while holding it.
        self._kept: dict[str, Media] = {}
        self._loading = threading.Lock()

    def candidates(self, domain: str, *, themes: Sequence[str] = (), maximum: int | None = None,
                   excluded: Collection[str] = (), revision: int | None = None) -> Candidates:
        """Every item that can pass the engine's own checks, in no particular order.

        Nothing is cut off here, because that would mean ranking before the engine does.
        """
        # A single array, because a row for each candidate would be thousands of objects per request.
        wanted = select(func.array_agg(VERSION)).where(
            *qualifying(domain, themes=themes, maximum=maximum, excluded=excluded, revision=revision))
        # Both reads see the same moment, so the revision is the one that the items belong to.
        moment = self._engine.execution_options(isolation_level="REPEATABLE READ")
        with available():
            with moment.begin() as db:
                current = db.execute(select(func.max(catalog_revisions.c.revision))).scalar_one()
                versions = db.execute(wanted).scalar_one() or []  # Null if there are none.
            return Candidates(current if revision is None else revision, self.records(versions))

    def check(self) -> None:
        check_ready(self._engine)

    def warn_if_empty(self) -> None:
        """An empty catalogue is valid, but usually somebody imported records and did not approve them."""
        with self._engine.begin() as db:
            if not db.scalar(select(select(catalog_entries).where(catalog_entries.c.to_revision.is_(None)).exists())):
                logger.warning("No approved records in the catalogue. Run: python -m app.db approve --help")

    def records(self, wanted: list[str]) -> list[Media]:
        """What was approved, for versions written as in VERSION. In no particular order."""
        found = list(map(self._kept.get, wanted))
        if all(found):
            return found
        # One request loads, and the others that need the same records find them afterwards.
        with self._loading:
            found = {version: media for version in wanted if (media := self._kept.get(version))}
            if missing := [version for version in wanted if version not in found]:
                loaded = self._load(missing)
                self._keep(loaded, found)
                found |= loaded
        return list(found.values())

    def _keep(self, loaded: dict[str, Media], used: Collection[str]) -> None:
        """Makes room for `loaded`, or for the part that fits. `used` are kept records that are in use."""
        replaced = {_item_key(version) for version in loaded}
        for version in [version for version in self._kept if _item_key(version) in replaced]:
            del self._kept[version]
        excess = len(self._kept) + len(loaded) - self._max_kept
        if excess > 0:
            # Oldest first, but what this request uses stays: the next one like it needs all of it.
            for version in [version for version in self._kept if version not in used][:excess]:
                del self._kept[version]
        self._kept.update(islice(loaded.items(), self._max_kept - len(self._kept)))

    def _load(self, wanted: Sequence[str]) -> dict[str, Media]:
        entry = catalog_entries.c
        revisions, keys = zip(*(version.split(" ") for version in wanted))
        asked = func.unnest(literal(list(keys), ARRAY(Text)), literal([int(r) for r in revisions], ARRAY(BigInteger))
                            ).table_valued("item_key", "from_revision").render_derived(name="asked")
        with self._engine.begin() as db:
            rows = db.execute(select(VERSION, entry.record, entry.semantic_fields).join(
                asked, (entry.item_key == asked.c.item_key) & (entry.from_revision == asked.c.from_revision))).all()
        if len(rows) != len(wanted):
            raise RuntimeError("approved records were deleted while they were being read")
        return {version: to_media(record, fields) for version, record, fields in rows}
