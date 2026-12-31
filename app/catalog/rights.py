"""The register of permissions as a request goes by it: one reading for all that the request does.

Every request reads it anew, and nothing of it is kept for the next one. If a request takes longer than a moment, because
a model thinks, it is read again, and whatever is written is checked with a reading of its own in the same transaction:
app/past.py. If it cannot be read, nothing may be used. docs/agent/source-permissions.md
"""
from __future__ import annotations

import logging
import time
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import Connection, Engine
from sqlalchemy.exc import SQLAlchemyError

from app import telemetry
from app.catalog.permissions import Permissions
from app.db.connection import available
from app.errors import StorageUnavailable

logger = logging.getLogger("prism.permissions")

# For so many seconds a request goes by what it has read.
FRESH = 1.0


@dataclass
class _Reading:
    """What one request has read last."""
    engine: Engine | None = None
    permissions: Permissions | None = None
    read: float = 0.0
    db: Connection | None = None
    began: datetime | None = None


_request: ContextVar[_Reading | None] = ContextVar("prism_rights", default=None)


@contextmanager
def request() -> Iterator[None]:
    """Everything in here is one request. Without it, every use reads the register for itself."""
    token = _request.set(_Reading())
    try:
        yield
    finally:
        _request.reset(token)


def began() -> datetime | None:
    """When this request has first read the register, by the clock of the database. Nothing that it uses is older."""
    mine = _request.get()
    return mine and mine.began


def current(engine: Engine, db: Connection | None = None) -> Permissions:
    """What may be used now. `db` is a transaction to read it in, if there is one already."""
    mine = _request.get()
    if mine and mine.permissions and mine.engine is engine and time.monotonic() - mine.read < FRESH:
        return mine.permissions
    if db is not None:
        return read(engine, db)
    with available(), engine.begin() as own:
        return read(engine, own)


def read(engine: Engine, db: Connection, *, hold: bool = False) -> Permissions:
    """The same, and always as of now. Only what this very transaction has read already is not read again.

    With `hold`, nobody can decide otherwise before the transaction ends.
    """
    mine = _request.get()
    if mine and mine.permissions and mine.db is db and not hold:
        return mine.permissions
    started = time.monotonic()
    try:
        permissions = Permissions(db, hold=hold)
    except SQLAlchemyError as exc:
        # Whatever the reason is. A register that is missing or locked says no more than one that is out of reach. Only
        # the type is logged: messages quote the statement.
        logger.error("The register of permissions cannot be read (%s)", type(getattr(exc, "orig", None) or exc).__name__)
        telemetry.count_database_failure()
        raise StorageUnavailable() from None
    if mine is not None:
        mine.engine, mine.permissions, mine.read, mine.db = engine, permissions, started, db
        mine.began = mine.began or permissions.at
    return permissions
