"""Imports vectors that were computed elsewhere. docs/agent/semantic-retrieval.md describes the rules.

A vector is only stored for an approved item, and only if it was computed from exactly the text that
the reviewer cleared. Nothing here computes a vector or loads a model.
"""
from __future__ import annotations

from collections import Counter
from collections.abc import Iterable, Iterator, Sequence
from dataclasses import dataclass, field
from itertools import islice
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, ValidationError
from pydantic_core import from_json
from sqlalchemy import Connection, Engine, text

from app.catalog.permissions import NEEDS, Permissions
from app.catalog.records import ItemKey, research_only
from app.db.connection import reading
from app.db.embeddings import EmbeddingSpace, check_vector, register

_BATCH = 250
# Two runs of one model on one text can differ in the last digits. More than this is another model.
_SAME = 1e-4
# Names that point to something else tomorrow, so they do not say which model it was.
MOVING_NAMES = {"latest", "main", "master", "head", "newest", "current"}

Reason = Literal["invalid_json", "invalid", "research_only", "other_space", "duplicate", "not_approved",
                 "not_permitted", "no_semantic_text", "other_text", "other_vector"]


class EmbeddingRecord(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)

    schema_version: Literal["1.0"]
    item_key: ItemKey
    embedding_model: str
    model_version: str
    dimension: int
    content_hash: Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]
    embedding: list[Annotated[float, Field(allow_inf_nan=False)]]


@dataclass(frozen=True)
class Rejected:
    number: int  # Position in the file, from 1.
    item_key: str | None
    reason: Reason
    problem: str


@dataclass
class EmbeddingReport:
    space: EmbeddingSpace
    written: bool
    total: int = 0
    inserted: int = 0
    updated: int = 0
    unchanged: int = 0
    rejected: list[Rejected] = field(default_factory=list)

    @property
    def reasons(self) -> dict[str, int]:
        return dict(Counter(r.reason for r in self.rejected))


@dataclass(frozen=True)
class Coverage:
    """How many approved items can be found, and how many vectors are of no use any more.

    approved = current + stale + missing + without_text, and stored = current + stale + revoked.
    """
    space: EmbeddingSpace
    domain: str
    source: str
    approved: int
    current: int
    stale: int  # There is a vector, but of another text than the approved one.
    missing: int
    without_text: int  # No text was cleared for semantic use.
    revoked: int  # Vectors of items that were withdrawn, or whose text is not cleared any more.


def import_embeddings(engine: Engine, lines: Iterable[str | bytes], space: EmbeddingSpace, *,
                      strict: bool = False, dry_run: bool = False) -> EmbeddingReport:
    """Stores the vectors that pass every check, a batch at a time. Repeating an import changes nothing.

    With `strict`, all batches are one transaction and a single rejected record means that nothing is
    stored. With `dry_run` nothing is stored in any case, and the report says what would have been.
    Every record has to belong to `space`: a wrong file should not quietly open a space of its own.
    """
    _check_space(space)
    report, seen, numbered = EmbeddingReport(space, written=not dry_run), {}, enumerate(lines, 1)
    with engine.connect() as db:
        register(db, space)  # Complains at once if the dimension is wrong.
        db.rollback()
        while batch := list(islice(numbered, _BATCH)):
            report.total += len(batch)
            accepted = list(_accept(batch, space, seen, report.rejected))
            _store(db, space, accepted, report, write=not dry_run and not (strict and report.rejected))
            if not strict:
                db.commit()
        if strict and report.rejected:
            db.rollback()
            report.written, report.inserted, report.updated, report.unchanged = False, 0, 0, 0
        db.commit()
    report.rejected.sort(key=lambda r: r.number)
    return report


def coverage(engine: Engine) -> list[Coverage]:
    """For every space, domain and source, as of now."""
    with reading(engine) as db:
        return coverage_in(db)


def coverage_in(db: Connection) -> list[Coverage]:
    rows = db.execute(text("""
        SELECT s.embedding_model, s.model_version, s.embedding_dimension,
               split_part(i.item_key, ':', 1) AS domain, split_part(i.item_key, ':', 2) AS source,
               count(*) FILTER (WHERE i.approved) AS approved,
               count(*) FILTER (WHERE i.content_hash = i.semantic_hash) AS current,
               count(*) FILTER (WHERE i.content_hash <> i.semantic_hash) AS stale,
               count(*) FILTER (WHERE i.content_hash IS NULL AND i.semantic_hash IS NOT NULL) AS missing,
               count(*) FILTER (WHERE i.approved AND i.semantic_hash IS NULL) AS without_text,
               count(*) FILTER (WHERE i.content_hash IS NOT NULL AND i.semantic_hash IS NULL) AS revoked
          FROM embedding_spaces s CROSS JOIN LATERAL (
               SELECT item_key, e.approved IS NOT NULL AS approved, e.semantic_hash, v.content_hash
                 FROM (SELECT item_key, semantic_hash, true AS approved FROM catalog_entries
                        WHERE to_revision IS NULL) e
                 FULL JOIN (SELECT m.item_key, m.content_hash FROM media_embeddings m
                             WHERE m.embedding_model = s.embedding_model AND m.model_version = s.model_version) v
                USING (item_key)) i
         GROUP BY s.embedding_model, s.model_version, s.embedding_dimension, domain, source
         ORDER BY s.embedding_model, s.model_version, domain, source"""))
    return [Coverage(EmbeddingSpace(*row[:3]), *row[3:]) for row in rows]


def _check_space(space: EmbeddingSpace) -> None:
    if not all(name.strip() == name != "" and len(name) <= 200 for name in (space.model, space.version)):
        raise ValueError("model and version must be names of 1 to 200 characters")
    if space.version.casefold() in MOVING_NAMES:
        raise ValueError(f"{space.version!r} can mean another model tomorrow. Give the exact version")
    if research_only({"source": space.model}, None):
        raise ValueError("models made from research data must not be used here")


def _accept(batch: Sequence[tuple[int, str | bytes]], space: EmbeddingSpace, seen: dict[str, int],
            rejected: list[Rejected]) -> Iterator[tuple[int, EmbeddingRecord]]:
    """Everything that can be said without the database. Of several valid records for an item, the first counts."""
    for number, line in batch:
        record = parse(number, line, space)
        if isinstance(record, EmbeddingRecord):
            first = seen.setdefault(record.item_key, number)
            if first == number:
                yield number, record
                continue
            record = Rejected(number, record.item_key, "duplicate", f"same item as record {first}")
        rejected.append(record)


def parse(number: int, line: str | bytes, space: EmbeddingSpace) -> EmbeddingRecord | Rejected:
    try:
        # Unlike the json module, this one refuses text that cannot be stored as UTF-8.
        data = from_json(line.removeprefix(b"\xef\xbb\xbf") if isinstance(line, bytes) else line)
    except ValueError as exc:
        return Rejected(number, None, "invalid_json", f"not valid UTF-8 JSON ({type(exc).__name__})")
    if not isinstance(data, dict):
        return Rejected(number, None, "invalid", "expected a JSON object")
    key = data.get("item_key")
    key = key[:128] if isinstance(key, str) else None
    if problem := research_only(data, key):
        return Rejected(number, key, "research_only", problem)
    if key and "\x00" in key:
        return Rejected(number, None, "invalid", "item_key: contains a NUL character")
    try:
        record = EmbeddingRecord.model_validate(data)
    except ValidationError as exc:
        # Names the field and the rule, never the value.
        first = exc.errors(include_url=False, include_context=False, include_input=False)[0]
        return Rejected(number, key, "invalid", f"{'.'.join(map(str, first['loc']))}: {first['msg']}")
    if (record.embedding_model, record.model_version, record.dimension) != (space.model, space.version, space.dimension):
        return Rejected(number, key, "other_space", "model, version or dimension is not the one being imported")
    try:
        check_vector(space, record.embedding)
    except ValueError as exc:
        return Rejected(number, key, "invalid", str(exc))
    return record


def _store(db: Connection, space: EmbeddingSpace, accepted: Sequence[tuple[int, EmbeddingRecord]],
           report: EmbeddingReport, *, write: bool) -> None:
    named, permissions = {"model": space.model, "version": space.version}, Permissions(db)
    # Vectors are looked up one by one. In a join, PostgreSQL would compare each with all others until
    # it has statistics about them, and that is not yet the case when an import is repeated at once.
    approved = {row.item_key: row for row in db.execute(text("""
        SELECT e.item_key, e.semantic_fields, e.semantic_hash, (
               SELECT v.content_hash FROM media_embeddings v
                WHERE v.item_key = e.item_key AND v.embedding_model = :model AND v.model_version = :version) AS stored
          FROM catalog_entries e
         WHERE e.to_revision IS NULL AND e.item_key = ANY(:keys)"""),
        named | {"keys": [record.item_key for _, record in accepted]})}
    new, known = [], []
    for number, record in accepted:
        entry = approved.get(record.item_key)
        if problem := _refuse(entry, record, permissions):
            report.rejected.append(Rejected(number, record.item_key, *problem))
        elif entry.stored == record.content_hash:
            known.append((number, record))
        else:
            new.append(record)
    # The text and the model are the same, so the vector has to be the same as well.
    different = set(db.scalars(text("""
        SELECT n.item_key FROM unnest(CAST(:keys AS text[]), CAST(:vectors AS text[])) AS n (item_key, embedding)
         WHERE CAST(n.embedding AS vector) <=> (
               SELECT v.embedding FROM media_embeddings v
                WHERE v.item_key = n.item_key AND v.embedding_model = :model AND v.model_version = :version) > :same"""),
        named | _columns([record for _, record in known]) | {"same": _SAME})) if known else set()
    for number, record in known:
        if record.item_key in different:
            report.rejected.append(Rejected(number, record.item_key, "other_vector",
                                            "this version already has another vector for this text"))
    report.unchanged += len(known) - len(different)
    updated = sum(approved[record.item_key].stored is not None for record in new)
    report.updated += updated
    report.inserted += len(new) - updated
    if not (new and write):
        return
    register(db, space)
    new.sort(key=lambda record: record.item_key)  # One order for everybody, so that two imports cannot deadlock.
    db.execute(text("""
        INSERT INTO media_embeddings (item_key, embedding_model, model_version, embedding_dimension, content_hash,
                                      embedding)
        SELECT n.item_key, :model, :version, :dimension, n.content_hash, CAST(n.embedding AS vector)
          FROM unnest(CAST(:keys AS text[]), CAST(:hashes AS text[]), CAST(:vectors AS text[]))
               AS n (item_key, content_hash, embedding)
        ON CONFLICT ON CONSTRAINT pk_media_embeddings DO UPDATE
           SET content_hash = excluded.content_hash, embedding = excluded.embedding, created_at = now()
         WHERE media_embeddings.content_hash <> excluded.content_hash"""),
        named | _columns(new) | {"dimension": space.dimension, "hashes": [record.content_hash for record in new]})


def _refuse(entry: Any, record: EmbeddingRecord, permissions: Permissions) -> tuple[Reason, str] | None:
    if entry is None:
        return "not_approved", "the item is not in the approved catalogue"
    if problem := permissions.problem(record.item_key.split(":")[1], *NEEDS["vectors"]):
        return "not_permitted", problem
    if entry.semantic_hash is None:
        return "no_semantic_text", ("the cleared fields are empty" if entry.semantic_fields
                                    else "no field was cleared for semantic use")
    if entry.semantic_hash != record.content_hash:
        return "other_text", "content_hash does not match the approved text"
    return None


def _columns(records: Sequence[EmbeddingRecord]) -> dict[str, list[str]]:
    return {"keys": [record.item_key for record in records],
            "vectors": [str(record.embedding) for record in records]}
