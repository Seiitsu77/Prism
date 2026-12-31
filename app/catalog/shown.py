"""Whether something that somebody was shown may still be shown, whatever the catalogue has of it by now.

It goes by the item key and by where the title came from, and not by the sources of the catalogue: what a session has kept
may be all that is left of a source. Two questions for each work, of which the second one is rarely asked:

1. May the source of the work and that of its title be used now?
2. If either of them could not at some time since: is it still the very same work, under the same name?

Without an interruption nothing changes. A list keeps a work that was only withdrawn, and a title that was corrected.
docs/agent/past-lists-plan.md
"""
from __future__ import annotations

from collections.abc import Collection, Iterable
from contextlib import AbstractContextManager
from datetime import datetime
from typing import Any

from sqlalchemy import Connection, Engine, text

from app.catalog import rights
from app.catalog.display import NameBook
from app.catalog.permissions import NEEDS, Permissions
from app.db.connection import available
from app.session import Reference

ASKED = """
    unnest(CAST(:keys AS text[]), CAST(:catalogs AS bigint[]), CAST(:titles AS bigint[])) WITH ORDINALITY
        AS asked (item_key, catalog, titles, place)"""
THEN = "{0}.item_key = asked.item_key AND {0}.from_revision <= asked.{1} AND ({0}.to_revision IS NULL OR {0}.to_revision > asked.{1})"
_NAMES = text(f"SELECT asked.place, name.source FROM {ASKED} JOIN localized_titles name ON {THEN.format('name', 'titles')}")
# The record is all that was reviewed, down to the snapshot that it came from.
_SAME = text(f"""
    SELECT asked.place
      FROM {ASKED}
      JOIN catalog_entries old ON {THEN.format('old', 'catalog')}
      JOIN catalog_entries new ON new.item_key = asked.item_key AND new.to_revision IS NULL AND new.record = old.record
      LEFT JOIN localized_titles was ON {THEN.format('was', 'titles')}
      LEFT JOIN localized_titles name ON name.item_key = asked.item_key AND name.to_revision IS NULL
     WHERE asked.titles IS NULL
        OR (was.source, was.snapshot) = (name.source, name.snapshot)
           AND (was.title_zh_cn, was.title_en) IS NOT DISTINCT FROM (name.title_zh_cn, name.title_en)""")


class Shown:
    def __init__(self, engine: Engine, book: NameBook | None = None) -> None:
        """`book` has the names of now in memory. Without it, they are always read."""
        self._engine, self._book = engine, book

    def request(self) -> AbstractContextManager[None]:
        return rights.request()

    def began(self) -> datetime | None:
        return rights.began()

    def hidden(self, references: Iterable[Reference], db: Connection | None = None, *, again: bool = False) -> frozenset[Reference]:
        """The ones among these that may not be shown.

        `again` reads the register anew, and so does `db`, which is the transaction that something is written in.
        """
        asked = [one for one in dict.fromkeys(references) if one.origin.catalog is not None]
        if not asked:
            return frozenset()
        with available():
            if db is None and again:
                with self._engine.begin() as own:
                    permissions = rights.read(self._engine, own)
            else:
                permissions = rights.read(self._engine, db) if db is not None else rights.current(self._engine)
            names = self._names([one for one in asked if _named(one)], permissions, db)
            hidden, interrupted = set(), []
            for one in asked:
                sources = {one.item_key.split(":", 2)[1]: NEEDS["served"]} | (
                    {names.get(one): NEEDS["titles"]} if _named(one) else {})
                since = [source and permissions.since(source, *uses) for source, uses in sources.items()]
                if not all(since):
                    hidden.add(one)
                elif one.origin.at is None or max(since) > one.origin.at:
                    interrupted.append(one)
            if interrupted:
                hidden |= {*interrupted} - {interrupted[place - 1] for (place,) in look(self._engine, _SAME, interrupted, db)}
        return frozenset(hidden)

    def _names(self, asked: Collection[Reference], permissions: Permissions, db: Connection | None) -> dict[Reference, str]:
        """Where the titles came from. One that is missing is of a source whose names were removed, so nobody can tell."""
        # What is in memory only counts while nothing has been imported or removed since.
        kept = self._book.kept(permissions.title_revision) if self._book else None
        old = [one for one in asked if not kept or one.origin.titles != kept.revision]
        found = {old[place - 1]: source for place, source in look(self._engine, _NAMES, old, db)} if old else {}
        return found | {one: kept.by_key[one.item_key].source for one in asked
                        if kept and one.origin.titles == kept.revision and one.item_key in kept.by_key}


def look(engine: Engine, statement: Any, asked: Collection[Reference], db: Connection | None = None) -> list[Any]:
    """One question about all of these, however many there are. `place` in a row says which one it is about."""
    values = {"keys": [one.item_key for one in asked], "catalogs": [one.origin.catalog for one in asked],
              "titles": [one.origin.titles if _named(one) else None for one in asked]}
    if db is not None:
        return db.execute(statement, values).all()
    with engine.begin() as own:
        return own.execute(statement, values).all()


def _named(one: Reference) -> bool:
    """Only films have names of their own so far. Everything else goes by the title in the catalogue."""
    return one.origin.titles is not None and one.item_key.startswith("movie:")
