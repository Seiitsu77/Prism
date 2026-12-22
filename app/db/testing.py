"""A disposable database for tests."""
from __future__ import annotations

import secrets
from collections.abc import Iterator
from contextlib import contextmanager

from alembic import command
from sqlalchemy import URL, create_engine, pool

from app.db.connection import alembic_config, database_url


@contextmanager
def temporary_database(server: str, *, migrate: bool = True) -> Iterator[URL]:
    """Creates a database with a random name and drops that one afterwards. Touches no other."""
    url, name = database_url(server), f"prism_test_{secrets.token_hex(8)}"
    admin = create_engine(url, isolation_level="AUTOCOMMIT", poolclass=pool.NullPool,
                          connect_args={"connect_timeout": 5})
    with admin.connect() as db:
        db.exec_driver_sql(f"CREATE DATABASE {name} TEMPLATE template0 ENCODING 'UTF8'")
    try:
        if migrate:
            command.upgrade(alembic_config(url.set(database=name)), "head")
        yield url.set(database=name)
    finally:
        with admin.connect() as db:
            db.exec_driver_sql(f"DROP DATABASE {name} WITH (FORCE)")
