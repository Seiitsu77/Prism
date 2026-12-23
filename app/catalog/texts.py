"""The texts that a reviewer cleared, and their export for whoever computes vectors from them.

`approved_texts` is the only place that decides whether a text may be used. It builds each text again
from the approved record and compares it with what was approved, so nothing depends on what a record
says about itself. docs/agent/semantic-retrieval.md describes the export.
"""
from __future__ import annotations

import errno
import hashlib
import json
import logging
import os
import secrets
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

from backend.domains.media import Media
from sqlalchemy import Connection, Engine, Row, func, select

from app.catalog.media import REPRESENTATION, check_representation, content_hash, to_media
from app.catalog.permissions import NEEDS, Permissions
from app.catalog.records import research_only
from app.db.connection import reading
from app.db.tables import catalog_entries, catalog_revisions

logger = logging.getLogger("prism.catalog")

SCHEMA_VERSION = "1.0"
_BATCH = 1000
_EXAMPLES = 5

# outdated_approval: the text is no longer the one that was approved, because the code that writes it
# has changed, or because nobody recorded its hash. The item has to be approved again.
Status = Literal["usable", "research_only", "outdated_approval", "no_field_cleared", "empty"]


@dataclass(frozen=True)
class ApprovedText:
    item_key: str
    revision: int  # The one that approved it.
    status: Status
    exportable: bool  # What the reviewer decided. It takes a usable text as well.
    media: Media | None  # None if the record can no longer be read.
    content_hash: str | None


@dataclass
class ExportReport:
    revision: int  # Of the catalogue that was exported.
    representation_version: str = REPRESENTATION
    written: bool = False
    exported: int = 0
    sha256: str | None = None  # Of the file.
    skipped: dict[str, int] = field(default_factory=dict)  # How many for each reason.
    examples: dict[str, list[str]] = field(default_factory=dict)  # And a few of their keys.


def approved_texts(db: Connection, *, domain: str | None = None, source: str | None = None) -> Iterator[ApprovedText]:
    """One for every item of the current catalogue, in code point order of the keys."""
    entry = catalog_entries.c
    query = select(entry.item_key, entry.from_revision, entry.semantic_fields, entry.semantic_hash,
                   entry.semantic_export, entry.record).where(entry.to_revision.is_(None))
    if domain is not None:
        query = query.where(entry.domain == domain)
    if source is not None:
        query = query.where(func.split_part(entry.item_key, ":", 2) == source)
    rows = db.execute(query.order_by(entry.item_key.collate("C")).execution_options(yield_per=_BATCH))
    return map(_check, rows)


def _check(row: Row[Any]) -> ApprovedText:
    try:
        media = to_media(row.record, row.semantic_fields)
        built = content_hash(media)
    except ValueError:
        media = built = None
    # Looked at again, because the list of research sources can have grown since the approval.
    if research_only(row.record, row.item_key):
        status = "research_only"
    elif media is None or built != row.semantic_hash:
        status = "outdated_approval"
    elif not row.semantic_fields:
        status = "no_field_cleared"
    else:
        status = "empty" if built is None else "usable"
    return ApprovedText(row.item_key, row.from_revision, status, row.semantic_export, media, built)


def export_texts(engine: Engine, path: Path, *, domain: str | None = None, source: str | None = None) -> ExportReport:
    """Writes one line for every text whose export was allowed, and counts the others by reason.

    The same catalogue always gives the same file, byte for byte. An existing file is never replaced,
    a failure leaves none behind, and there is no file either if nothing may be exported.
    """
    check_representation()
    if os.path.lexists(path):  # Only saves the work: another program can still create it until `_publish`.
        raise FileExistsError(errno.EEXIST, os.strerror(errno.EEXIST), str(path))
    unfinished, digest = path.with_name(f"prism-export-{secrets.token_hex(8)}.partial"), hashlib.sha256()
    file = unfinished.open("xb")  # Fails if there is such a file, so from here on it is ours to delete.
    try:
        with file, reading(engine) as db:
            report = ExportReport(db.scalar(select(func.max(catalog_revisions.c.revision))))
            permissions = Permissions(db, hold=False)
            for found in approved_texts(db, domain=domain, source=source):
                reason = found.status
                if reason == "usable" and not found.exportable:
                    reason = "export_not_allowed"
                elif reason == "usable" and permissions.problem(found.media.source, *NEEDS["exportable"]):
                    reason = "source_not_permitted"  # The reviewer allowed it, but the source's terms do not (any more).
                if reason != "usable":
                    report.skipped[reason] = report.skipped.get(reason, 0) + 1
                    if len(keys := report.examples.setdefault(reason, [])) < _EXAMPLES:
                        keys.append(found.item_key)
                    continue
                line = json.dumps(_line(found), ensure_ascii=False).encode("utf-8") + b"\n"
                digest.update(line)
                file.write(line)
                report.exported += 1
            file.flush()
            os.fsync(file.fileno())  # Otherwise a power failure could leave an empty file under the final name.
        if report.exported:
            _publish(unfinished, path)
            report.written, report.sha256 = True, digest.hexdigest()
    finally:
        try:
            unfinished.unlink(missing_ok=True)
        except OSError as exc:  # It changes nothing about the export, and must not hide why that failed.
            logger.warning("Please delete %s, which this export could not: %s", unfinished, exc.strerror)
    return report


def _publish(unfinished: Path, path: Path) -> None:
    """Gives the finished file its name in a single step, which fails if anything has that name already.

    `rename` replaces an existing file on Linux, and a hard link does so nowhere. Some file systems have
    none, such as FAT. The export fails there, because every other way could cost somebody a file.
    """
    try:
        os.link(unfinished, path)
    except FileExistsError:
        raise FileExistsError(errno.EEXIST, os.strerror(errno.EEXIST), str(path)) from None
    except OSError as exc:
        raise OSError(exc.errno, f"{exc.strerror} (the file system has to support hard links)", str(path)) from exc


def _line(found: ApprovedText) -> dict[str, Any]:
    """Only what computing a vector takes, and where the text came from. Never the record itself."""
    media = found.media
    return {"schema_version": SCHEMA_VERSION, "item_key": found.item_key, "domain": media.domain, "source": media.source,
            "snapshot": media.provenance.snapshot, "approved_revision": found.revision,
            "approved_fields": list(media.provenance.semantic_fields), "representation_version": REPRESENTATION,
            "content_hash": found.content_hash, "semantic_text": media.semantic_text}
