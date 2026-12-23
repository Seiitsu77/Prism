"""What people are shown about an item, kept apart from what recommendations are computed from.

It never gets into a score, a text or a vector. Every source has rows of its own, so all that came from
one of them can be removed at once. No endpoint returns any of this yet.
docs/agent/source-permissions.md describes the format.
"""
from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Annotated

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, StringConstraints, model_validator
from sqlalchemy import Engine, delete, func

from app.catalog.approval import not_imported
from app.catalog.importer import upsert
from app.catalog.permissions import NEEDS, Permissions
from app.catalog.records import ItemKey, Provenance, Rejected, Text, parse
from app.db.tables import media_presentations

# The parts of BCP 47 that a language of a work takes, such as en, zh-CN or zh-Hant.
Language = Annotated[str, StringConstraints(pattern=r"^[a-z]{2,3}(-[A-Z][a-z]{3})?(-([A-Z]{2}|[0-9]{3}))?$")]


class DatedProvenance(Provenance):
    retrieved_at: AwareDatetime


class PresentationRecord(BaseModel):
    """null, or leaving a field out, means unknown."""
    model_config = ConfigDict(extra="forbid", strict=True)

    schema_version: Annotated[int, Field(ge=1, le=1)]
    item_key: ItemKey
    # Where this comes from, which need not be the source in the item's key.
    source: Annotated[str, StringConstraints(max_length=64, pattern=r"^[a-z0-9_-]+$")]
    original_title: Annotated[Text, StringConstraints(max_length=300)] | None = None
    original_language: Language | None = None
    release_year: Annotated[int, Field(ge=1870)] | None = None
    provenance: DatedProvenance

    @model_validator(mode="after")
    def _says_something(self) -> PresentationRecord:
        if self.original_title is self.original_language is self.release_year is None:
            raise ValueError("there is nothing to show")
        if self.release_year is not None and self.release_year > datetime.now(timezone.utc).year + 1:
            raise ValueError("release_year is too far in the future")
        return self


@dataclass(frozen=True)
class PresentationReport:
    total: int
    written: bool
    inserted: int = 0
    updated: int = 0
    unchanged: int = 0
    rejected: tuple[Rejected, ...] = ()


def import_presentations(engine: Engine, lines: Iterable[str | bytes], *, strict: bool = False) -> PresentationReport:
    """Stores the valid records in a single transaction. One replaces what its source said about the item before.

    Raises NotPermitted, and stores nothing, if one of the sources may not be stored or shown. With
    `strict`, a single rejected record also means that nothing is stored.
    """
    accepted, rejected = parse(lines, PresentationRecord, lambda record: (record.item_key, record.source))
    total = len(accepted) + len(rejected)
    accepted.sort(key=lambda record: (record.media.item_key, record.media.source))
    with engine.begin() as db:
        permissions = Permissions(db)
        for source in sorted({record.media.source for record in accepted}):
            permissions.require(source, *NEEDS["presentations"])
        unknown = set(not_imported(db, [record.media.item_key for record in accepted]))
        rejected += [Rejected(record.number, record.media.item_key, "not_imported", ("there is no such item",))
                     for record in accepted if record.media.item_key in unknown]
        rejected.sort(key=lambda record: record.number)
        if strict and rejected:
            return PresentationReport(total, False, rejected=tuple(rejected))
        rows = [{**record.media.model_dump(exclude={"schema_version"}), "provenance": record.provenance,
                 "retrieved_at": record.media.provenance.retrieved_at}
                for record in accepted if record.media.item_key not in unknown]
        table = media_presentations.c
        changed = upsert(db, media_presentations, rows, (table.created_at == table.updated_at).label("is_new"),
                         updated_at=func.now())
    inserted = sum(row.is_new for row in changed)
    return PresentationReport(total, True, inserted, len(changed) - inserted, len(rows) - len(changed), tuple(rejected))


def remove_presentations(engine: Engine, source: str) -> int:
    """Deletes everything that this source contributed to what is shown. Backups are not touched."""
    with engine.begin() as db:
        return db.execute(delete(media_presentations).where(media_presentations.c.source == source)).rowcount
