"""Alembic entry point, for the command line and for app.db.alembic_config."""
import os
from logging.config import fileConfig

from alembic import context
from sqlalchemy import create_engine, pool

from app.db.connection import database_url
from app.db.tables import metadata

config = context.config
url = config.attributes.get("url")
if url is None:
    fileConfig(config.config_file_name, disable_existing_loggers=False)
    if not os.environ.get("PRISM_DATABASE_URL"):
        raise SystemExit("Set PRISM_DATABASE_URL first. See app/infra/.env.example.")
    url = database_url(os.environ["PRISM_DATABASE_URL"])
if context.is_offline_mode():
    raise SystemExit("Offline SQL generation is not supported.")

engine = create_engine(url, poolclass=pool.NullPool, connect_args={"connect_timeout": 5})
with engine.connect() as connection:
    context.configure(connection=connection, target_metadata=metadata)
    # One transaction: a migration that fails leaves the schema as it was.
    with context.begin_transaction():
        context.run_migrations()
