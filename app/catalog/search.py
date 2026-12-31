"""Finding a film by its name, in either language. docs/agent/phase4-api-proposal.md

It looks at exactly what a list in that language could show, by the same rules, and it ranks by the name alone. What
somebody typed goes no further than this module: it is neither stored nor logged.
"""
from __future__ import annotations

import base64
import hashlib
import json
from dataclasses import dataclass
from heapq import nsmallest
from typing import TYPE_CHECKING, Any

from sqlalchemy import Connection, Engine, select

from app.catalog import rights
from app.catalog.display import Name, folded, title_of
from app.catalog.permissions import NEEDS
from app.catalog.serving import PostgresCatalog, served
from app.db.connection import available
from app.db.tables import catalog_entries, localized_titles
from app.errors import InvalidRequest, ItemUnavailable
from app.schemas import LENGTH_FIELD, Locale, Refinement
from app.session import Display

if TYPE_CHECKING:
    from backend.domains.media import Media

EXACT, STARTS, CONTAINS = range(3)


@dataclass(frozen=True)
class Page:
    items: list[dict[str, Any]]
    display: Display
    catalog_revision: int
    next_cursor: str | None
    facets: dict[str, Any] | None = None


class TitleSearch:
    def __init__(self, engine: Engine, catalog: PostgresCatalog) -> None:
        self._engine, self._catalog = engine, catalog

    def find(self, query: str, domain: str, locale: Locale, limit: int, cursor: str | None = None,
             refine: Refinement | None = None) -> Page:
        """The best matches first: the whole name, then its beginning, then any part of it. Ties go by item key.

        `refine` narrows down what the name has found. The facets are of everything that it has found, so that each of
        them can be chosen in place of another.
        """
        wanted = folded(query)
        scope = [wanted, domain, locale, *([refine.model_dump()] if refine else [])]
        asked = hashlib.sha256(json.dumps(scope).encode()).hexdigest()[:16]
        after = _read(cursor, asked) if cursor else None
        found = self._catalog.candidates(domain, locale=locale)
        names = found.names.folded() if found.names else None
        places, themes, years, total = [], set(), set(), 0
        for media in found.items:
            how = _match(wanted, names[media.item_key] if names else (folded(media.title),))
            if how is None:
                continue
            if refine:
                themes.update(media.genres if domain == "movie" else media.themes)
                years.add(media.release_year)
                if not _fits(media, refine):
                    continue
            total += 1
            if after is None or (how, media.item_key) > after:
                places.append((how, media.item_key, media))
        best = nsmallest(limit + 1, places, key=lambda place: place[:2])
        length = LENGTH_FIELD[domain]
        items = [{"item_key": key, "title": found.titles[key] if found.titles else media.title,
                  "release_year": media.release_year, length: getattr(media, length) or None}
                 for _, key, media in best[:limit]]
        more = _write(asked, *best[limit - 1][:2]) if len(best) > limit else None
        facets = {"themes": sorted(themes), "years": sorted(years - {None}, reverse=True), "total": total} if refine else None
        return Page(items, found.display, found.revision, more, facets)

    def confirm(self, item_key: str, locale: Locale, db: Connection | None = None) -> None:
        """Raises ItemUnavailable unless this can be shown now.

        In a transaction of the caller's (`db`) it stays that way until the end of it: a withdrawal waits.
        """
        with available():
            if db is not None:
                return self._confirm(db, item_key, locale, hold=True)
            with self._engine.begin() as own:
                self._confirm(own, item_key, locale, hold=False)

    def _confirm(self, db: Connection, item_key: str, locale: Locale, *, hold: bool) -> None:
        # In the order in which an import and an approval take these locks, so that nobody waits in a circle.
        permissions = rights.read(self._engine, db, hold=True) if hold else rights.current(self._engine, db)
        entry = select(catalog_entries.c.domain).where(catalog_entries.c.item_key == item_key, *served())
        title = localized_titles.c
        name = select(title.source, title.title_zh_cn, title.title_en).where(
            title.item_key == item_key, title.to_revision.is_(None))
        if hold:
            entry, name = entry.with_for_update(read=True), name.with_for_update(read=True)
        domain = db.scalar(entry)
        source = item_key.split(":")[1]
        if domain is None or permissions.problem(source, *NEEDS["served"]):
            raise ItemUnavailable()
        if domain == "movie":
            row = db.execute(name).one_or_none()
            if row is None or permissions.problem(row.source, *NEEDS["titles"]) or not title_of(Name(*row), locale):
                raise ItemUnavailable()


def _fits(media: Media, refine: Refinement) -> bool:
    length = getattr(media, LENGTH_FIELD[media.domain])
    return ((refine.theme is None or refine.theme in (media.genres if media.domain == "movie" else media.themes))
            and (refine.year is None or media.release_year == refine.year)
            and (refine.max_length is None or bool(length) and length <= refine.max_length))


def _match(wanted: str, names: tuple[str, ...]) -> int | None:
    found = [EXACT if name == wanted else STARTS if name.startswith(wanted) else CONTAINS
             for name in names if wanted and wanted in name]
    return min(found, default=None)


def _write(asked: str, how: int, item_key: str) -> str:
    return base64.urlsafe_b64encode(json.dumps([asked, how, item_key]).encode()).decode().rstrip("=")


def _read(cursor: str, asked: str) -> tuple[int, str]:
    """Where to go on. A cursor only fits the search that it came from. It proves nothing, so it needs no signature."""
    try:
        for_, how, item_key = json.loads(base64.urlsafe_b64decode(cursor + "=" * (-len(cursor) % 4)))
    except (ValueError, TypeError):
        raise InvalidRequest("参数不合法：cursor") from None
    if for_ != asked or how not in (EXACT, STARTS, CONTAINS) or not isinstance(item_key, str):
        raise InvalidRequest("参数不合法：cursor")
    return how, item_key
