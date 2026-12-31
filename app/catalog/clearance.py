"""Which titles of a session a language model may be given. Being shown to somebody is no leave for that.

app/catalog/model_use.py keeps the decisions: for one source, one snapshot of it and one provider, and about titles only.
Whatever has no such decision is left out, and so is everything if the file cannot be read. Nothing here runs a model.
Years, tags and lengths have no decisions at all so far, so no model gets them: app/agent/telling.py.

This is asked at the last moment, and both kinds of decisions are read anew each time: what the request has seen when it
came in says nothing any more, and to look afterwards is too late.
"""
from __future__ import annotations

import logging
from collections.abc import Callable, Iterable

from sqlalchemy import Engine, text

from app.catalog.model_use import ModelUses
from app.catalog.shown import ASKED, THEN, Shown, look
from app.db.connection import available
from app.errors import Ended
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
    def __init__(self, engine: Engine, shown: Shown, uses: Callable[[], ModelUses] | None = None) -> None:
        """`shown` knows what may be shown. `uses` reads the decisions about models. Without it there are none, which means no."""
        self._engine, self._shown, self._uses = engine, shown, uses

    def __call__(self, references: Iterable[Reference], provider: str, model: str) -> frozenset[Reference]:
        """The ones among these whose titles this model may have now.

        Raises Ended if one of them may not be shown any more: the request goes by it, so it has to start over, and the
        model had better not be asked before that. The transaction is over when this returns, so nothing is held while a
        model thinks.
        """
        references = list(references)
        ours = frozenset(one for one in references if one.origin.catalog is None)  # Made up for this application.
        asked = [one for one in references if one not in ours]
        if not asked:
            return ours
        uses = self._decisions()
        with available(), self._engine.begin() as db:
            if self._shown.hidden(asked, db):
                raise Ended()
            rows = look(self._engine, _FROM, asked, db) if uses else ()
        return ours | {asked[row.place - 1] for row in rows if not uses.problem(row.source, row.snapshot, provider, model)}

    def _decisions(self) -> ModelUses | None:
        if not self._uses:
            return None
        try:
            return self._uses()
        except (OSError, ValueError) as exc:
            logger.error("The decisions about models cannot be read (%s)", type(exc).__name__)
            return None
