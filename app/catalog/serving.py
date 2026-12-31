"""Reads candidates from the approved catalogue. docs/agent/model-serving.md describes the design.

PostgreSQL decides on every request which items qualify, so a change is visible to the next request.
Only converted records are kept in memory, by version. An approved version never changes, so a kept
record is never out of date. At worst, nobody asks for it any more.
"""
from __future__ import annotations

import logging
import threading
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass, field
from itertools import islice
from typing import Any

from backend.domains.media import Media, clean
from sqlalchemy import ARRAY, BigInteger, ColumnElement, Connection, Engine, Text, all_, any_, cast, func, literal, not_, null, or_, select

from app.catalog import rights
from app.catalog.display import POLICY, NameBook, Names
from app.catalog.media import to_media
from app.catalog.permissions import NEEDS, Permissions
from app.db.connection import available, check_ready
from app.db.tables import catalog_entries, catalog_revisions, title_revisions
from app.errors import StorageUnavailable
from app.schemas import LENGTH_FIELD, Locale
from app.session import Display

logger = logging.getLogger("prism.catalog")

# The most converted records kept in memory, at about 2 KB each.
MAX_KEPT = 200_000


@dataclass(frozen=True)
class Candidates:
    revision: int  # Of the catalogue they were read from.
    items: list[Media]
    named: list[Media] = field(default_factory=list)  # The ones asked for by name, whatever their domain.
    # Only if a language was asked for: what that was, and for films all titles in it by item key.
    display: Display | None = None
    titles: Mapping[str, str] | None = None
    names: Names | None = None

    def titled(self, items: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """A finished list with the titles that people see. Its order does not depend on them."""
        return items if self.titles is None else [item | {"title": self.titles[item["item_key"]]} for item in items]


@dataclass(frozen=True)
class Known:
    """A few items, as they were approved at some revision, and what may be said about them now."""
    records: dict[str, Media]  # Only from sources that are permitted now.
    # The title by item key, for what is still approved and permitted. None if it has no name in this language.
    shown: dict[str, str | None]


# "3 movie:synthetic:7" is what revision 3 approved for that item. Neither part contains a space.
VERSION = cast(catalog_entries.c.from_revision, Text) + " " + catalog_entries.c.item_key


def _item_key(version: str) -> str:
    return version.partition(" ")[2]


def _versions(keys: Collection[str], revision: int | None = None) -> Any:
    """An array of the versions of these items that are approved now, or were at `revision`."""
    return select(func.array_agg(VERSION)).where(
        catalog_entries.c.item_key == any_(literal(list(keys), ARRAY(Text))), *served(revision)).scalar_subquery()


_REVISION = select(func.max(catalog_revisions.c.revision)).scalar_subquery()
_TITLES = select(func.max(title_revisions.c.revision)).scalar_subquery()


def served(revision: int | None = None) -> list[ColumnElement[bool]]:
    """Whether a version is approved now, or was at `revision`."""
    entry = catalog_entries.c
    if revision is None:
        return [entry.to_revision.is_(None)]
    return [entry.from_revision <= revision, or_(entry.to_revision.is_(None), entry.to_revision > revision)]


def qualifying(domain: str, *, themes: Sequence[str] = (), maximum: int | None = None,
               excluded: Collection[str] = (), avoided: Sequence[str] = (), revision: int | None = None
               ) -> list[ColumnElement[bool]]:
    """The conditions on catalog_entries that every kind of retrieval has in common.

    They only save work where the engine repeats them. It knows nothing of `avoided`, so there they decide.
    `revision` looks at the catalogue as it was then.
    """
    entry = catalog_entries.c
    conditions = [entry.domain == domain, *served(revision)]
    if themes:
        conditions.append(entry.labels.op("&&")(literal([clean(t) for t in themes], ARRAY(Text))))
    if maximum is not None:
        conditions.append(entry[LENGTH_FIELD[domain]] <= maximum)  # Never true if the length is unknown.
    if avoided:
        # An item without any label may be anything, so like an unknown length it does not qualify.
        conditions += [entry.labels != literal([], ARRAY(Text)),
                       not_(entry.labels.bool_op("&&")(literal([clean(t) for t in avoided], ARRAY(Text))))]
    if excluded:
        conditions.append(entry.item_key != all_(literal(list(excluded), ARRAY(Text))))
    return conditions


def not_from(domain: str, sources: Collection[str]) -> list[ColumnElement[bool]]:
    """Leaves out what comes from these. By the beginning of the key, because PostgreSQL can estimate how many that are."""
    return [~catalog_entries.c.item_key.startswith(f"{domain}:{source}:", autoescape=True) for source in sources]


def _permitted(names: Names, permissions: Permissions) -> list[str]:
    return [source for source in names.sources if not permissions.problem(source, *NEEDS["titles"])]


class PostgresCatalog:
    def __init__(self, engine: Engine, *, max_kept: int = MAX_KEPT) -> None:
        if max_kept < 0:
            raise ValueError("max_kept must not be negative")
        self._engine = engine
        self._max_kept = max_kept
        # By version, written as in VERSION. Read without the lock and changed only while holding it.
        self._kept: dict[str, Media] = {}
        self._loading = threading.Lock()
        self.book = NameBook(engine)
        self._sources: tuple[int, frozenset[str]] = (-1, frozenset())  # All that the catalogue ever had, up to a revision.

    def blocked(self, db: Connection, current: int, permissions: Permissions, *uses: str) -> list[str]:
        """The sources of the catalogue that may not be used in all of these ways now, whatever the reason.

        Normally there are none, and then nothing is added to a query. Only a new revision looks for sources.
        """
        known, sources = self._sources
        if known != current:
            sources = frozenset(db.scalars(select(func.split_part(catalog_entries.c.item_key, ":", 2)).distinct()))
            self._sources = current, sources
        return sorted(source for source in sources if permissions.problem(source, *uses))

    def candidates(self, domain: str, *, themes: Sequence[str] = (), maximum: int | None = None,
                   excluded: Collection[str] = (), avoided: Sequence[str] = (), revision: int | None = None,
                   named: Collection[str] = (), locale: Locale | None = None,
                   title_revision: int | None = None) -> Candidates:
        """Every item that can pass the engine's own checks, in no particular order.

        Nothing is cut off here, because that would mean ranking before the engine does. `named` are
        read in addition, as far as they are approved, and need not qualify. The source of all of them has to be
        permitted now, also if an earlier `revision` is asked for.

        With a `locale`, films that cannot be shown in it are no candidates: app/catalog/display.py decides, and
        the source of the name has to be permitted as well. `title_revision` looks at the names as they were then.
        """
        # A single array, because a row for each candidate would be thousands of objects per request.
        wanted = select(func.array_agg(VERSION)).where(
            *qualifying(domain, themes=themes, maximum=maximum, excluded=excluded, avoided=avoided, revision=revision))
        columns = [_REVISION, _versions(named, revision) if named else null(), _TITLES if locale else null()]
        # All reads see the same moment, so the revisions are the ones that the items belong to.
        moment = self._engine.execution_options(isolation_level="REPEATABLE READ")
        with available():
            with moment.begin() as db:
                current, also, titles_now = db.execute(select(*columns)).one()
                permissions = rights.current(self._engine, db)
                blocked = self.blocked(db, current, permissions, *NEEDS["served"])
                versions = db.execute(wanted.where(*not_from(domain, blocked))).scalar_one() or []  # Null if there are none.
                also = [version for version in also or [] if version.split(":", 2)[1] not in blocked]
            shown: dict[str, Any] = {}
            if locale:
                names = self.book.at(titles_now if title_revision is None else title_revision)
                shown = {"display": Display(locale, POLICY, names.revision)}
                if domain == "movie":
                    titles = names.titles(locale, _permitted(names, permissions))
                    versions = [version for version in versions if _item_key(version) in titles]
                    shown |= {"titles": titles, "names": names}
            return Candidates(current if revision is None else revision, self.records(versions),
                              self.records(also), **shown)

    def known(self, keys: Collection[str], revision: int, locale: Locale | None = None) -> Known:
        """These items as they were approved at `revision`, and which of them may still be shown."""
        moment = self._engine.execution_options(isolation_level="REPEATABLE READ")
        with available():
            with moment.begin() as db:
                then, now, titles_now = db.execute(select(
                    _versions(keys, revision), _versions(keys), _TITLES if locale else null())).one()
                permissions = rights.current(self._engine, db)
            permitted = {key for key in keys if not permissions.problem(key.split(":", 2)[1], *NEEDS["served"])}
            records = {media.item_key: media for media in self.records(then or []) if media.item_key in permitted}
            titles = None
            if locale:
                names = self.book.at(titles_now)
                titles = names.titles(locale, _permitted(names, permissions))
            shown = {media.item_key: titles.get(media.item_key) if titles is not None and media.domain == "movie"
                     else media.title for media in self.records(now or []) if media.item_key in permitted}
            return Known(records, shown)

    def check(self) -> None:
        check_ready(self._engine)

    def warn_if_empty(self) -> None:
        """An empty catalogue is valid, but usually somebody imported records and did not approve them. Or nobody has
        decided about a source, whose works were shown before there was such a decision."""
        try:
            with self._engine.begin() as db:
                sources = db.scalars(select(func.split_part(catalog_entries.c.item_key, ":", 2)).where(
                    catalog_entries.c.to_revision.is_(None)).distinct()).all()
                permissions = rights.read(self._engine, db)
        except StorageUnavailable:
            return  # Logged already. Every request asks again, and gets an error for as long as nobody can tell.
        if not sources:
            logger.warning("No approved records in the catalogue. Run: python -m app.db approve --help")
        elif barred := sum(1 for source in sources if permissions.problem(source, *NEEDS["served"])):
            logger.warning("%s of the %s sources in the catalogue may not be shown, so nothing of them is. "
                           "Run: python -m app.db permissions", barred, len(sources))

    def preload(self) -> None:
        """Reads what is approved now and its names, so that nobody's first request has to wait for it.

        This only saves time. Every request still asks which versions to serve, and reads what is missing
        here. So a failure stops nothing: whoever needs these records gets them, or an error, as before.
        """
        for domain in LENGTH_FIELD:
            try:
                self.candidates(domain)
            except Exception as exc:
                # Type only: the message may quote a record.
                logger.warning("Could not read the %s catalogue in advance (%s)", domain, type(exc).__name__)
        try:
            with self._engine.begin() as db:
                current = db.scalar(select(_TITLES))
            self.book.at(current)
        except Exception as exc:
            logger.warning("Could not read the names of films in advance (%s)", type(exc).__name__)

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
