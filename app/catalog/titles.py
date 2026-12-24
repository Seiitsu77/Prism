"""The names of films in simplified Chinese (mainland China) and in English.

They are looked up by key, and only to be shown. No list, score, text or vector is made from them, and
nothing here guesses or translates a name. docs/agent/bilingual-titles.md describes the format and the rules.
"""
from __future__ import annotations

import logging
import threading
from collections import Counter
from collections.abc import Collection, Iterable, Sequence
from dataclasses import dataclass
from typing import Annotated, Any, Literal

from psycopg.errors import UndefinedTable
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, ValidationError, field_validator
from sqlalchemy import ARRAY, Connection, Engine, Text, any_, delete, func, inspect, literal, select, text
from sqlalchemy.exc import ProgrammingError

from app.catalog.importer import upsert
from app.catalog.permissions import NEEDS, Permissions
from app.catalog.serving import served
from app.db.connection import available
from app.db.tables import catalog_entries, localized_titles
from app.errors import StorageUnavailable
from app.schemas import MovieKey

logger = logging.getLogger("prism.titles")

MAX_ITEMS = 5000
# Names are an extra. They must not take the time or the connections that recommendations need.
MAX_LOOKUPS = 5
LOOKUP_SECONDS = 2

# As people read it: not blank, no space around it and no control character in it.
Name = Annotated[str, StringConstraints(max_length=300, pattern=r"^[^\s\p{Cc}]([^\p{Cc}]*[^\s\p{Cc}])?$")]


class LocalizedTitle(BaseModel):
    """null means that somebody looked and there is no such name. So both fields have to be there."""
    model_config = ConfigDict(extra="forbid", strict=True)

    item_key: MovieKey
    title_zh_cn: Name | None
    title_en: Name | None


class TitleFile(BaseModel):
    """The names for one snapshot of the approved catalogue, all of them at once."""
    model_config = ConfigDict(extra="forbid", strict=True)

    schema_version: Annotated[int, Field(ge=1, le=1)]
    source: Literal["wikidata"]
    snapshot: Name
    items: Annotated[list[LocalizedTitle], Field(min_length=1, max_length=MAX_ITEMS)]

    @field_validator("items")
    @classmethod
    def _once_each(cls, items: list[LocalizedTitle]) -> list[LocalizedTitle]:
        repeated = [key for key, count in Counter(item.item_key for item in items).items() if count > 1]
        if repeated:
            raise ValueError(f"more than once: {_some(repeated)}")
        return items


@dataclass(frozen=True)
class TitleReport:
    source: str
    snapshot: str
    total: int
    inserted: int
    updated: int
    unchanged: int
    # What the file has for its films.
    both: int
    cn_only: int
    en_only: int
    missing: int


def parse_titles(content: bytes) -> TitleFile:
    """Raises ValueError. It says which entry breaks which rule, and never what the entry says."""
    try:
        return TitleFile.model_validate_json(content.decode("utf-8-sig"))
    except UnicodeDecodeError:
        raise ValueError("the file is not UTF-8") from None
    except ValidationError as exc:
        errors = exc.errors(include_url=False, include_context=False, include_input=False)
        problems = [": ".join(filter(None, (".".join(map(str, e["loc"])), e["msg"]))) for e in errors[:10]]
        more = [f"and {len(errors) - 10} more"] if len(errors) > 10 else []
        raise ValueError("; ".join(problems + more)) from None


def import_titles(engine: Engine, content: bytes) -> TitleReport:
    """Stores the names of all approved films that came from the file's snapshot, or none of them.

    The file has to name exactly these films, so it can neither bring in one that nobody approved nor
    leave one out unnoticed. Running it again changes nothing, and a corrected file replaces the names.

    Raises ValueError if the file or its films are not right, and NotPermitted if the source may not be
    stored or shown. Nothing is stored then.
    """
    file = parse_titles(content)
    names = Counter((item.title_zh_cn is not None, item.title_en is not None) for item in file.items)
    # One order for everybody, so that two imports at once wait for each other instead of deadlocking.
    rows = [{"source": file.source, "snapshot": file.snapshot, **item.model_dump()}
            for item in sorted(file.items, key=lambda item: item.item_key)]
    with engine.begin() as db:
        Permissions(db).require(file.source, *NEEDS["titles"])
        _same_films({row["item_key"] for row in rows}, _approved(db, file.source, file.snapshot), file)
        table = localized_titles.c
        changed = upsert(db, localized_titles, rows, (table.created_at == table.updated_at).label("is_new"),
                         updated_at=func.now())
    inserted = sum(row.is_new for row in changed)
    return TitleReport(file.source, file.snapshot, len(rows), inserted, len(changed) - inserted,
                       len(rows) - len(changed), names[True, True], names[True, False], names[False, True],
                       names[False, False])


def _approved(db: Connection, source: str, snapshot: str) -> set[str]:
    """The films of this source that are served now, if what was approved of them came from this snapshot."""
    entry = catalog_entries.c
    return set(db.scalars(select(entry.item_key).where(
        *served(), entry.domain == "movie", func.split_part(entry.item_key, ":", 2) == source,
        entry.record["provenance"]["snapshot"].astext == snapshot)))


def _same_films(named: set[str], approved: set[str], file: TitleFile) -> None:
    if not approved:
        raise ValueError(f"no approved film of {file.source} came from the snapshot {file.snapshot!r}")
    problems = [f"{len(keys)} {what}: {_some(keys)}" for what, keys in (
        ("in the file are not approved in this snapshot", named - approved),
        ("approved in this snapshot are not in the file", approved - named)) if keys]
    if problems:
        raise ValueError("the films are not the same; " + "; ".join(problems))


def _some(keys: Collection[str]) -> str:
    return ", ".join(sorted(keys)[:5]) + (" ..." if len(keys) > 5 else "")


def remove_titles(engine: Engine, source: str) -> int:
    """Deletes all names that came from this source. Needs no permission. Backups are not touched."""
    with engine.begin() as db:
        return db.execute(delete(localized_titles).where(localized_titles.c.source == source)).rowcount


class Titles:
    """What the service reads. It checks approval and permission every time, so taking either back works at once."""

    def __init__(self, engine: Engine) -> None:
        self._engine = engine
        self._slots = threading.BoundedSemaphore(MAX_LOOKUPS)

    def lookup(self, item_keys: Iterable[str]) -> list[dict[str, Any]]:
        """The names of these films in the order they were first asked for, read all at once.

        A film that is unknown, not approved (any more), without names, or whose source may not be
        stored and shown, is left out. The caller cannot tell which of these it is.
        """
        wanted = list(dict.fromkeys(item_keys))
        if not self._slots.acquire(timeout=LOOKUP_SECONDS):
            raise StorageUnavailable()
        try:
            found = {row.item_key: row for row in self._read(wanted)}
        finally:
            self._slots.release()
        return [{name: getattr(found[key], name) for name in LocalizedTitle.model_fields} for key in wanted if key in found]

    def _read(self, wanted: Sequence[str]) -> list[Any]:
        title = localized_titles.c
        rows = select(title.source, title.item_key, title.title_zh_cn, title.title_en).join(
            catalog_entries, catalog_entries.c.item_key == title.item_key).where(
            title.item_key == any_(literal(wanted, ARRAY(Text))), *served())
        # One moment for both reads: a name is never shown on the strength of a decision that it came after.
        moment = self._engine.execution_options(isolation_level="REPEATABLE READ", postgresql_readonly=True)
        try:
            with available(), moment.begin() as db:
                db.execute(text(f"SET LOCAL statement_timeout = '{LOOKUP_SECONDS}s'"))
                permissions = Permissions(db, hold=False)
                return [row for row in db.execute(rows) if not permissions.problem(row.source, *NEEDS["titles"])]
        except ProgrammingError as exc:
            if not isinstance(exc.orig, UndefinedTable):
                raise
            raise StorageUnavailable() from None  # SERVABLE in app/db/connection.py says why this can happen.

    def warn_if_missing(self) -> None:
        if not inspect(self._engine).has_table(localized_titles.name):
            logger.warning("The database is from before localized titles, so looking them up answers 503. "
                           "Run: python -m alembic -c app/alembic.ini upgrade head")
