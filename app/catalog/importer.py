"""Stores catalogue records in PostgreSQL. docs/agent/catalog-import.md describes the rules."""
from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any, Literal

from sqlalchemy import ARRAY, Connection, Engine, Table, Text, any_, delete, func, literal, or_, select, tuple_
from sqlalchemy.dialects.postgresql import insert

from app.catalog.approval import ApprovalReport, approve_in
from app.catalog.permissions import NEEDS, Permissions
from app.catalog.records import RELATION_TYPES, Accepted, Rejected, Relation, parse_records
from app.db.tables import media_items, media_relations, media_sources


@dataclass(frozen=True)
class SkippedRelation:
    number: int
    item_key: str
    relation: str | None
    target: str
    reason: Literal["no_type", "unknown_type", "unknown_target", "self"]


@dataclass(frozen=True)
class ImportReport:
    total: int
    written: bool
    inserted: int = 0
    updated: int = 0
    unchanged: int = 0
    relations_added: int = 0
    relations_removed: int = 0
    rejected: tuple[Rejected, ...] = ()
    skipped_relations: tuple[SkippedRelation, ...] = ()
    approval: ApprovalReport | None = None


def import_records(engine: Engine, lines: Iterable[str | bytes], *, strict: bool = False,
                   approve: str | None = None) -> ImportReport:
    """Checks JSON records, then stores the valid ones in a single transaction.

    A record replaces what its item had before, so a field it leaves out becomes unknown again. Items
    that are not mentioned stay as they are. If the database refuses anything, nothing is stored and
    the error is raised. With `strict`, a single rejected record also means that nothing is stored.

    Imported records are not recommended until they are approved. `approve` does both at once: it is
    the reviewer's basis for approving everything that this call stores.

    Raises NotPermitted, and stores nothing, if one of the sources may not be stored.
    """
    accepted, rejected = parse_records(lines)
    total = len(accepted) + len(rejected)
    if strict and rejected:
        return ImportReport(total, False, rejected=tuple(rejected))
    # One order for everybody, so that two imports at once wait for each other instead of deadlocking.
    accepted.sort(key=lambda record: record.media.item_key)
    with engine.begin() as db:
        permissions = Permissions(db)
        for source in sorted({record.media.source for record in accepted}):
            permissions.require(source, *NEEDS["imported"])
        changed = upsert(db, media_items, [_item(r) for r in accepted],
                         (media_items.c.created_at == media_items.c.updated_at).label("is_new"),
                         updated_at=func.now())
        _store_sources(db, accepted)
        added, removed, skipped = _store_relations(db, accepted)
        approval = None if approve is None else approve_in(
            db, basis=approve, items=[r.media.item_key for r in accepted])
    inserted = sum(row.is_new for row in changed)
    return ImportReport(total, True, inserted, len(changed) - inserted, len(accepted) - len(changed),
                        added, removed, tuple(rejected), tuple(skipped), approval)


def _item(record: Accepted) -> dict[str, Any]:
    return {**record.media.model_dump(exclude={"relations", "research_only"}), "provenance": record.provenance}


def upsert(db: Connection, table: Table, rows: list[dict[str, Any]], *returning: Any, **also_set: Any) -> list[Any]:
    """Returns only the rows that are new or different. The others are not written at all."""
    if not rows:
        return []
    statement = insert(table)
    keys = table.primary_key.columns
    values = {name: statement.excluded[name] for name in rows[0] if name not in keys}
    statement = statement.on_conflict_do_update(
        index_elements=list(keys), set_={**values, **also_set},
        where=or_(*(table.c[name].is_distinct_from(value) for name, value in values.items())),
    ).returning(*(returning or keys))
    return list(db.execute(statement, rows))


def _store_sources(db: Connection, accepted: list[Accepted]) -> None:
    """The time of retrieval is required there. Without one, the item's provenance is the only record."""
    dated, undated = [], []
    for record in accepted:
        media, origin = record.media, record.media.provenance
        key = (media.item_key, media.source, media.external_id)
        if origin.retrieved_at:
            dated.append(dict(zip(("item_key", "source", "external_id"), key), url=origin.url, license=origin.license,
                              content_hash=origin.content_hash, retrieved_at=origin.retrieved_at))
        else:
            undated.append(media.item_key)
    upsert(db, media_sources, dated)
    # What an earlier snapshot said about its retrieval does not apply to this one.
    own = media_sources.join(media_items)
    stale = select(*media_sources.primary_key.columns).select_from(own).where(
        _among(media_sources.c.item_key, undated),
        media_sources.c.source == media_items.c.source, media_sources.c.external_id == media_items.c.external_id)
    db.execute(delete(media_sources).where(tuple_(*media_sources.primary_key.columns).in_(stale)))


def _store_relations(db: Connection, accepted: list[Accepted]) -> tuple[int, int, list[SkippedRelation]]:
    """Stores relations whose type and target are both known, and reports the others."""
    stated = [(r, *_unpack(relation)) for r in accepted for relation in r.media.relations]
    table = media_relations.c
    known = set(db.scalars(select(media_items.c.item_key).where(
        _among(media_items.c.item_key, sorted({target for _, _, target in stated})))))
    wanted, skipped = {}, []
    for record, relation, target in stated:
        media = record.media
        if reason := _why_skip(media.item_key, relation, target, known):
            skipped.append(SkippedRelation(record.number, media.item_key, relation, target, reason))
        else:
            wanted[media.item_key, target, relation] = media.source
    # Relations from another source than the item's own are not this import's to remove.
    current = db.execute(
        select(table.from_item_key, table.to_item_key, table.relation).join(
            media_items, media_items.c.item_key == table.from_item_key
        ).where(_among(table.from_item_key, [r.media.item_key for r in accepted]), table.source == media_items.c.source))
    obsolete = [row for row in map(tuple, current) if row not in wanted]
    for row in obsolete:
        db.execute(delete(media_relations).where(
            tuple_(table.from_item_key, table.to_item_key, table.relation) == row))
    added = db.execute(
        insert(media_relations).on_conflict_do_nothing().returning(table.relation),
        [{"from_item_key": a, "to_item_key": b, "relation": relation, "source": source}
         for (a, b, relation), source in sorted(wanted.items())],
    ).all() if wanted else []
    return len(added), len(obsolete), sorted(skipped, key=lambda s: s.number)


def _unpack(relation: Relation | str) -> tuple[str | None, str]:
    return (None, relation) if isinstance(relation, str) else (relation.relation, relation.item_key)


def _why_skip(item_key: str, relation: str | None, target: str, known: set[str]) -> str | None:
    if relation is None:
        return "no_type"
    if relation not in RELATION_TYPES:
        return "unknown_type"
    if target == item_key:
        return "self"
    return None if target in known else "unknown_target"


def _among(column: Any, values: list[str]) -> Any:
    """Like IN, but a single parameter however many values there are."""
    return column == any_(literal(values, ARRAY(Text)))
