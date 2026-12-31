"""Which titles of a session a language model may be given. Being shown to somebody is no leave for that.

app/catalog/model_use.py keeps the decisions: for one source, one snapshot of it and one provider, and about titles only.
Whatever has no such decision is left out, and so is everything if the file cannot be read. Nothing here runs a model.
Years, tags and lengths have no decisions at all so far, so no model gets them: app/agent/telling.py.
"""
from __future__ import annotations

import logging
from collections.abc import Callable, Iterable

from sqlalchemy import Engine, text

from app.catalog.model_use import ModelUses
from app.catalog.shown import ASKED, THEN, look
from app.db.connection import available
from app.session import Reference

logger = logging.getLogger("prism.permissions")

# Where each title comes from: the names of a film have a source and a snapshot of their own.
_FROM = text(f"""
    SELECT asked.place, coalesce(name.source, split_part(asked.item_key, ':', 2)) AS source,
           coalesce(name.snapshot, old.record #>> '{{provenance,snapshot}}') AS snapshot
      FROM {ASKED}
      JOIN catalog_entries old ON {THEN.format('old', 'catalog')}
      LEFT JOIN localized_titles name ON {THEN.format('name', 'titles')}
     WHERE asked.titles IS NULL OR name.source IS NOT NULL""")


class Clearance:
    def __init__(self, engine: Engine, uses: Callable[[], ModelUses] | None = None) -> None:
        """`uses` reads the decisions, each time anew. Without it there are none, which means no."""
        self._engine, self._uses = engine, uses

    def __call__(self, references: Iterable[Reference], provider: str, model: str) -> frozenset[Reference]:
        """The ones among these whose titles this model may have."""
        references = list(references)
        ours = frozenset(one for one in references if one.origin.catalog is None)  # Made up for this application.
        asked = [one for one in references if one not in ours]
        if not asked or not self._uses:
            return ours
        try:
            uses = self._uses()
        except (OSError, ValueError) as exc:
            logger.error("The decisions about models cannot be read (%s)", type(exc).__name__)
            return ours
        with available():
            rows = look(self._engine, _FROM, asked)
        return ours | {asked[row.place - 1] for row in rows if not uses.problem(row.source, row.snapshot, provider, model)}
