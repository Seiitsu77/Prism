"""What the approved catalogue says about its works, for questions and not for lists.

Everything here only reads. A Work holds what may be shown to people, and no more than that: the names of creators
are left out, because nobody has recorded what each of them did.
"""
from __future__ import annotations

from collections.abc import Callable, Collection, Iterable, Mapping
from dataclasses import dataclass
from functools import partial
from typing import TYPE_CHECKING, Any, Protocol

from app.schemas import LENGTH_FIELD, Locale
from app.text import folded

if TYPE_CHECKING:
    from backend.domains.media import Media

    from app.catalog.serving import PostgresCatalog

_WHOLE, _STARTS, _CONTAINS = range(3)
# A single letter or character is in nearly every name.
SHORTEST = 2


@dataclass(frozen=True)
class Work:
    item_key: str
    title: str  # As the lists show it.
    domain: str
    year: int | None = None
    length: int | None = None  # In minutes for films, and in episodes for anime.
    genres: tuple[str, ...] = ()
    themes: tuple[str, ...] = ()
    synopsis: str | None = None  # Only if the approval covers it.
    credited: bool = False  # Whether there are names of creators, without what they did.

    @property
    def labels(self) -> tuple[str, ...]:
        return tuple(dict.fromkeys((*self.genres, *self.themes)))


@dataclass(frozen=True)
class Found:
    """Every work with the words in its name, the closest first. `whole` are those with exactly that name."""

    works: tuple[Work, ...] = ()
    whole: tuple[Work, ...] = ()


class Library(Protocol):
    def find(self, name: str, domain: str | None = None, locale: Locale | None = None) -> Found: ...

    def get(self, keys: Collection[str], locale: Locale | None = None) -> dict[str, Work]:
        """The ones among these that can be shown now."""
        ...


def work_of(media: Media, title: str | None = None) -> Work:
    cleared = "description" in media.provenance.semantic_fields
    return Work(media.item_key, title or media.title, media.domain, media.release_year,
                getattr(media, LENGTH_FIELD[media.domain]) or None, media.genres, media.themes,
                media.description if cleared else None, bool(media.creators))


def _matches(name: str, works: Iterable[tuple[Iterable[str], Callable[[], Work]]]) -> Found:
    """Each work with its names as `folded` writes them. Only what matches is made into a Work."""
    wanted = folded(name)
    if len(wanted) < SHORTEST:
        return Found()
    places = []
    for names, make in works:
        ways = [_WHOLE if known == wanted else _STARTS if known.startswith(wanted) else _CONTAINS
                for known in names if wanted in known]
        if ways:
            work = make()
            places.append((min(ways), work.item_key, work))
    places.sort(key=lambda place: place[:2])
    return Found(tuple(work for _, _, work in places), tuple(work for how, _, work in places if how == _WHOLE))


class MediaLibrary:
    """The records that come with an engine, or any others that fit into memory."""

    def __init__(self, records: Callable[[], Iterable[Media | Mapping[str, Any]]]) -> None:
        self._records = records

    def _all(self) -> list[Work]:
        return [_from_dict(r) if isinstance(r, Mapping) else work_of(r) for r in self._records()]

    def find(self, name: str, domain: str | None = None, locale: Locale | None = None) -> Found:
        return _matches(name, (((folded(work.title),), partial(_same, work)) for work in self._all()
                               if domain in (None, work.domain)))

    def get(self, keys: Collection[str], locale: Locale | None = None) -> dict[str, Work]:
        return {work.item_key: work for work in self._all() if work.item_key in keys}


def _same(work: Work) -> Work:
    return work


def _from_dict(record: Mapping[str, Any]) -> Work:
    domain = record["item_key"].partition(":")[0]
    return Work(record["item_key"], record["title"], domain, length=record.get(LENGTH_FIELD[domain]),
                themes=tuple(record.get("themes", ())))


class CatalogLibrary:
    """The approved catalogue in PostgreSQL, by the same rules as the lists: what no list could show is not in here."""

    def __init__(self, catalog: PostgresCatalog) -> None:
        self._catalog = catalog

    def _shown(self, domain: str, locale: Locale | None) -> Iterable[tuple[Media, str, tuple[str, ...]]]:
        found = self._catalog.candidates(domain, locale=locale)
        names = found.names.folded() if found.names else {}
        for media in found.items:
            yield media, found.titles[media.item_key] if found.titles else media.title, names.get(media.item_key, ())

    def find(self, name: str, domain: str | None = None, locale: Locale | None = None) -> Found:
        return _matches(name, (((folded(title), *names), partial(work_of, media, title))
                               for each in ([domain] if domain else LENGTH_FIELD)
                               for media, title, names in self._shown(each, locale)))

    def get(self, keys: Collection[str], locale: Locale | None = None) -> dict[str, Work]:
        domains = {key.partition(":")[0] for key in keys} & {*LENGTH_FIELD}
        return {media.item_key: work_of(media, title) for domain in domains
                for media, title, _ in self._shown(domain, locale) if media.item_key in keys}


def bundled(engine: str) -> MediaLibrary:
    """The works that come with an engine of its own catalogue."""
    if engine == "domains":
        from backend.domains.catalog import CATALOG
    else:
        from app.engine.fake import CATALOG
    return MediaLibrary(lambda: CATALOG)
