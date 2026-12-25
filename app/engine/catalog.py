"""The recommendation module's ranking over the approved catalogue in PostgreSQL.

Nothing about ranking is decided here. The catalogue supplies candidates, and backend.domains
applies its own constraints, matching, scoring and order to them.
"""
from __future__ import annotations

from typing import Any

from backend.domains import recommend_from

from app.catalog.serving import PostgresCatalog
from app.engine.adapter import Ranking
from app.schemas import LIMIT_FIELD, Locale
from app.telemetry import note, timed


class CatalogEngine:
    def __init__(self, catalog: PostgresCatalog) -> None:
        self._catalog = catalog

    def __call__(self, *, filters: dict[str, Any], limit: int, excluded: list[str],
                 avoided: tuple[str, ...] = (), locale: Locale | None = None, revision: int | None = None,
                 title_revision: int | None = None) -> Ranking:
        """The revisions rank an earlier state of the catalogue and its names, to compute a past list again."""
        with timed("catalog_ms"):
            found = self._catalog.candidates(
                filters["domain"], themes=filters["themes"], maximum=filters.get(LIMIT_FIELD[filters["domain"]]),
                excluded=excluded, avoided=avoided, revision=revision, locale=locale, title_revision=title_revision)
        note(candidates=len(found.items))
        with timed("rank_ms"):
            items = recommend_from(catalog=lambda: found.items, filters=filters, limit=limit, excluded=excluded)
        return Ranking(found.titled(items), found.revision, display=found.display)
