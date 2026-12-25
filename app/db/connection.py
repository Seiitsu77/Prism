"""Opening the database and deciding whether it is fit to serve."""
from __future__ import annotations

import logging
from collections.abc import Iterator
from contextlib import contextmanager
from functools import cache
from pathlib import Path
from time import perf_counter
from typing import Any

import psycopg
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import URL, Connection, Engine, create_engine, event, make_url, text
from sqlalchemy.exc import InterfaceError, OperationalError, SQLAlchemyError
from sqlalchemy.exc import TimeoutError as PoolTimeout
from sqlalchemy.pool import PoolProxiedConnection, QueuePool

from app import telemetry
from app.errors import StorageUnavailable

logger = logging.getLogger("prism.database")

ALEMBIC_INI = Path(__file__).parents[1] / "alembic.ini"

# Server-side limits. The last one ends any transaction left open while something else is awaited.
_LIMITS = {"lock_timeout": "5s", "statement_timeout": "10s", "idle_in_transaction_session_timeout": "15s"}


class DatabaseNotReady(RuntimeError):
    """Unreachable, or not at the schema revision this code was written for."""


def database_url(url: str | URL) -> URL:
    """Accepts the usual postgresql:// form and always uses psycopg 3."""
    parsed = make_url(url)
    if parsed.get_backend_name() != "postgresql":
        raise ValueError("PRISM_DATABASE_URL must be a postgresql:// URL")
    return parsed.set(drivername="postgresql+psycopg")


class _Pool(QueuePool):
    """`pool_ms` is how long a request waits for a connection, including to open or to check it."""

    def connect(self) -> PoolProxiedConnection:
        with telemetry.timed("pool_ms"):
            return super().connect()


class _Connection(psycopg.Connection):
    def commit(self) -> None:
        with telemetry.timed("commit_ms"):
            super().commit()


def make_engine(url: str | URL) -> Engine:
    """Connects lazily, so creating an engine never fails because the database is down."""
    engine = create_engine(
        database_url(url), poolclass=_Pool, pool_size=10, max_overflow=10, pool_timeout=5, pool_pre_ping=True,
        hide_parameters=True,  # Errors end up in logs, and parameters say what somebody watched.
        connect_args={"connect_timeout": 5, "options": " ".join(f"-c {k}={v}" for k, v in _LIMITS.items())},
    )

    # `db_ms` and `commit_ms` last until the request goes on after it has asked the database: the time that the database
    # needs, the way there and back, and then the time until this thread has its turn to compute again.
    @event.listens_for(engine, "do_connect")
    def connect(_dialect: Any, _record: Any, args: list[Any], options: dict[str, Any]) -> _Connection:
        return _Connection.connect(*args, **options)

    @event.listens_for(engine, "before_cursor_execute")
    def asked(db: Connection, *_: Any) -> None:
        db.info["asked"] = perf_counter()

    @event.listens_for(engine, "after_cursor_execute")
    def answered(db: Connection, *_: Any) -> None:
        telemetry.took("db_ms", db.info["asked"])

    return engine


@contextmanager
def available() -> Iterator[None]:
    """Connection loss, lock waits and timeouts are outages. Anything else is a bug and stays one."""
    try:
        yield
    except (OperationalError, InterfaceError, PoolTimeout) as exc:
        # Type only: driver messages can include the statement and its values.
        logger.error("PostgreSQL unavailable: %s", type(getattr(exc, "orig", None) or exc).__name__)
        telemetry.count_database_failure()
        raise StorageUnavailable() from None


@contextmanager
def reading(engine: Engine) -> Iterator[Connection]:
    """For reports on the whole catalogue: all from one moment, unable to write, and without a time limit."""
    moment = engine.execution_options(isolation_level="REPEATABLE READ", postgresql_readonly=True)
    with moment.begin() as db:
        db.execute(text("SET LOCAL statement_timeout = 0"))
        yield db


def alembic_config(url: str | URL) -> Config:
    config = Config(ALEMBIC_INI)
    config.attributes["url"] = database_url(url)
    return config


@cache
def _expected_revision() -> str | None:
    return ScriptDirectory.from_config(Config(ALEMBIC_INI)).get_current_head()


def check_ready(engine: Engine) -> None:
    """Never migrates by itself: changing a schema is a deliberate step."""
    expected = _expected_revision()
    try:
        with engine.connect() as connection:
            actual = MigrationContext.configure(connection).get_current_revision()
    except SQLAlchemyError as exc:
        raise DatabaseNotReady(f"PostgreSQL is unreachable ({type(exc).__name__})") from None
    if actual != expected:
        raise DatabaseNotReady(f"Database schema is at {actual}, expected {expected}. "
                               "Run: python -m alembic -c app/alembic.ini upgrade head")
