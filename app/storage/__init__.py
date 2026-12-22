"""Where sessions live. Chosen with PRISM_STORAGE."""
from __future__ import annotations

from app.config import Settings
from app.storage.base import Loaded, RequestKey, SessionStore, Write
from app.storage.memory import InMemorySessionStore

__all__ = ["InMemorySessionStore", "Loaded", "RequestKey", "SessionStore", "Write", "make_store"]


def make_store(settings: Settings) -> SessionStore:
    if settings.storage == "memory":
        return InMemorySessionStore()
    if settings.storage == "postgres":
        if not settings.database_url:
            raise RuntimeError("PRISM_STORAGE=postgres requires PRISM_DATABASE_URL")
        # Imported here so that memory mode works without the database packages.
        from app.db import make_engine
        from app.storage.postgres import PostgreSQLSessionStore
        return PostgreSQLSessionStore(make_engine(settings.database_url))
    raise RuntimeError(f"Unknown PRISM_STORAGE: {settings.storage!r}")
