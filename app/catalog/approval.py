"""Decides what may be recommended. docs/agent/model-serving.md explains the policy.

Importing a record never makes it eligible, whatever the record says about itself. A reviewer
approves items with a stated basis, and exactly the content that was reviewed is served until a
newer version is approved or the item is withdrawn.
"""
from __future__ import annotations

from collections.abc import Collection, Iterator, Sequence
from dataclasses import dataclass
from typing import Any

from backend.domains.ranking import features
from sqlalchemy import ARRAY, Connection, Engine, Text, any_, exists, func, insert, literal, select, text, update

from app.catalog.media import content_hash, to_media
from app.catalog.permissions import NEEDS, Permissions
from app.catalog.records import not_cleared, research_only
from app.db.tables import catalog_entries, catalog_revisions

_BATCH = 1000

# One statement per batch, so that an import committing meanwhile is seen as a whole or not at all.
_REVIEW = """
    SELECT m.item_key,
           to_jsonb(m) - ARRAY['created_at', 'updated_at'] || jsonb_build_object('relations', ARRAY(
               SELECT jsonb_build_object('relation', r.relation, 'item_key', r.to_item_key)
                 FROM media_relations r WHERE r.from_item_key = m.item_key ORDER BY r.to_item_key, r.relation
           )) AS record,
           served.record AS served_record, served.semantic_fields AS served_fields,
           served.semantic_hash AS served_hash, served.semantic_export AS served_export,
           EXISTS (SELECT FROM catalog_entries e WHERE e.item_key = m.item_key) AS known
      FROM media_items m
      LEFT JOIN catalog_entries served ON served.item_key = m.item_key AND served.to_revision IS NULL
     WHERE {selected}
     ORDER BY m.item_key
     LIMIT :batch
"""


@dataclass(frozen=True)
class Refused:
    item_key: str
    reason: str


@dataclass(frozen=True)
class ApprovalReport:
    revision: int  # The one that is served afterwards. It stays the same if nothing changed.
    added: int = 0
    updated: int = 0
    unchanged: int = 0
    refused: tuple[Refused, ...] = ()


@dataclass(frozen=True)
class WithdrawalReport:
    revision: int
    withdrawn: int


def approve(engine: Engine, *, basis: str, source: str | None = None, snapshot: str | None = None,
            items: Collection[str] | None = None, semantic_fields: Sequence[str] = (),
            allow_export: bool = False) -> ApprovalReport:
    """Approves the current content of the selected items, all in one revision.

    Every approval decides anew what the texts may be used for. By default neither for semantic
    search nor, with `allow_export`, by a program outside that computes vectors from them.

    Items that cannot be served are refused one by one. So are items that were withdrawn earlier, and
    those that their source marks for a closer look (`review` in the provenance), unless they are named
    in `items`: approving a whole source must neither undo a takedown nor pass over such a mark.

    Raises NotPermitted, and approves nothing, if a source may not be used in the way that is asked for.
    """
    _require_selection(source, items)
    with engine.begin() as db:
        return approve_in(db, basis=basis, source=source, snapshot=snapshot, items=items,
                          semantic_fields=semantic_fields, allow_export=allow_export, restore=items is not None)


def approve_in(db: Connection, *, basis: str, source: str | None = None, snapshot: str | None = None,
               items: Collection[str] | None = None, semantic_fields: Sequence[str] = (),
               allow_export: bool = False, restore: bool = False) -> ApprovalReport:
    """`approve` as part of a larger transaction."""
    fields = sorted(set(semantic_fields))
    if allow_export and not fields:
        raise ValueError("name the fields that may be exported")
    needed = [*NEEDS["served"], *(NEEDS["semantic"] if fields else ()), *(NEEDS["exportable"] if allow_export else ())]
    permissions = Permissions(db)  # Before the other lock, in the same order as an import that approves.
    current = _lock(db)
    revision, added, updated, unchanged = None, 0, 0, 0
    refused = [Refused(key, "not imported") for key in not_imported(db, items)]
    for rows in _batches(db, source, snapshot, items):
        entries, replaced = [], []
        for row in rows:
            if row.served_record is None and row.known and not restore:
                refused.append(Refused(row.item_key, "withdrawn earlier; name it to approve it again"))
                continue
            try:
                entry = _entry(row.record, fields, allow_export)
            except ValueError as exc:
                refused.append(Refused(row.item_key, str(exc)))
                continue
            permissions.require(row.record["source"], *needed)
            # The hash also differs if the recommendation module now builds the text in another way.
            if (row.served_record, row.served_fields, row.served_hash, row.served_export) == (
                    row.record, fields, entry["semantic_hash"], allow_export):
                unchanged += 1
                continue
            if not restore and (marks := (row.record["provenance"] or {}).get("review")):
                reasons = "; ".join(map(str, marks)) if isinstance(marks, list) else str(marks)
                refused.append(Refused(row.item_key, f"to be looked at first ({reasons[:200]}); name it to approve it"))
                continue
            entries.append(entry)
            if row.served_record is not None:
                replaced.append(row.item_key)
        if entries:
            revision = revision or _new_revision(db, current + 1, "approve", basis)
            _close(db, revision, catalog_entries.c.item_key == _any(replaced))
            db.execute(insert(catalog_entries), [entry | {"from_revision": revision} for entry in entries])
            added += len(entries) - len(replaced)
            updated += len(replaced)
    return ApprovalReport(revision or current, added, updated, unchanged, tuple(refused))


def _batches(db: Connection, source: str | None, snapshot: str | None,
             items: Collection[str] | None) -> Iterator[Sequence[Any]]:
    conditions, values = [], {"source": source, "snapshot": snapshot, "batch": _BATCH}
    if source is not None:
        conditions.append("m.source = :source")
    if snapshot is not None:
        conditions.append("m.provenance ->> 'snapshot' = :snapshot")
    if items is not None:
        # Never all keys at once: comparing every row with a long list takes minutes for a large import.
        review = text(_REVIEW.format(selected=" AND ".join([*conditions, "m.item_key = ANY(:items)"])))
        keys = sorted(set(items))
        for start in range(0, len(keys), _BATCH):
            yield db.execute(review, values | {"items": keys[start:start + _BATCH]}).all()
        return
    review, after = text(_REVIEW.format(selected=" AND ".join([*conditions, "m.item_key > :after"]))), ""
    while rows := db.execute(review, values | {"after": after}).all():
        after = rows[-1].item_key
        yield rows


def withdraw(engine: Engine, *, basis: str, source: str | None = None,
             items: Collection[str] | None = None) -> WithdrawalReport:
    """Stops serving the selected items from the next request on. Past lists stay as they were."""
    _require_selection(source, items)
    entry = catalog_entries.c
    selected = [entry.to_revision.is_(None)]
    if source is not None:
        selected.append(entry.record["source"].astext == source)
    if items is not None:
        selected.append(entry.item_key == _any(items))
    with engine.begin() as db:
        current = _lock(db)
        if not db.scalar(select(select(entry.item_key).where(*selected).exists())):
            return WithdrawalReport(current, 0)
        revision = _new_revision(db, current + 1, "withdraw", basis)
        return WithdrawalReport(revision, _close(db, revision, *selected))


def withdrawn_in(engine: Engine, revision: int) -> list[str]:
    """What this withdrawal stopped serving and nobody has approved since. Approving these by name undoes it.

    Items that were withdrawn at another time are not among them, so an earlier takedown stays one.
    """
    entry, later = catalog_entries.c, catalog_entries.alias("later")
    with engine.begin() as db:
        found = list(db.scalars(select(entry.item_key).join(
            catalog_revisions, catalog_revisions.c.revision == entry.to_revision).where(
            entry.to_revision == revision, catalog_revisions.c.action == "withdraw",
            ~exists().where(later.c.item_key == entry.item_key, later.c.from_revision > revision),
        ).order_by(entry.item_key)))
    if not found:
        raise ValueError(f"revision {revision} withdrew nothing that is still withdrawn")
    return found


def overview(engine: Engine) -> dict[str, Any]:
    """The current revision, and for each source how much is imported and how much is served."""
    with engine.begin() as db:
        latest = db.execute(select(catalog_revisions).order_by(catalog_revisions.c.revision.desc()).limit(1)).one()
        sources = db.execute(text("""
            SELECT m.domain, m.source, count(*) AS imported, count(e.item_key) AS served
              FROM media_items m LEFT JOIN catalog_entries e ON e.item_key = m.item_key AND e.to_revision IS NULL
             GROUP BY m.domain, m.source ORDER BY m.domain, m.source"""))
        return {"revision": latest.revision, "action": latest.action, "basis": latest.basis,
                "created_at": latest.created_at.isoformat(), "sources": [dict(row._mapping) for row in sources]}


def _entry(record: dict[str, Any], semantic_fields: list[str], allow_export: bool) -> dict[str, Any]:
    if problem := research_only(record, record["item_key"]):
        raise ValueError(problem)
    if problem := not_cleared(record):  # It may have been imported before there was such a check.
        raise ValueError(f"not cleared: {problem}")
    media = to_media(record, semantic_fields)
    return {"item_key": media.item_key, "domain": media.domain, "labels": sorted(features(media)),
            "episodes": media.episodes, "minutes": media.minutes, "semantic_fields": semantic_fields,
            "semantic_hash": content_hash(media), "semantic_export": allow_export, "record": record}


def _require_selection(source: str | None, items: Collection[str] | None) -> None:
    if source is None and items is None:
        raise ValueError("select a source or items")


def _lock(db: Connection) -> int:
    """Lets one change through at a time, so that revisions are committed in order. Readers never wait."""
    db.execute(text("LOCK TABLE catalog_revisions IN SHARE ROW EXCLUSIVE MODE"))
    return db.execute(select(func.max(catalog_revisions.c.revision))).scalar_one()


def _new_revision(db: Connection, revision: int, action: str, basis: str) -> int:
    db.execute(insert(catalog_revisions).values(revision=revision, action=action, basis=basis))
    return revision


def _close(db: Connection, revision: int, *selected: Any) -> int:
    return db.execute(update(catalog_entries).where(catalog_entries.c.to_revision.is_(None), *selected)
                      .values(to_revision=revision)).rowcount


def not_imported(db: Connection, items: Collection[str] | None) -> list[str]:
    if items is None:
        return []
    return list(db.scalars(text("SELECT k FROM unnest(CAST(:items AS text[])) k EXCEPT SELECT item_key FROM media_items "
                                "ORDER BY k"), {"items": list(items)}))


def _any(values: Collection[str]) -> Any:
    return any_(literal(list(values), ARRAY(Text)))
