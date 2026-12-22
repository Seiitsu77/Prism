"""Settings from environment variables."""
from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass, field


@dataclass(frozen=True)
class Settings:
    engine: str = "fake"
    storage: str = "memory"
    # Holds a password, so it stays out of reprs and logs.
    database_url: str | None = field(default=None, repr=False)
    # Must be on wherever the site is served over HTTPS. Off by default for local HTTP.
    cookie_secure: bool = False

    @classmethod
    def from_env(cls, env: Mapping[str, str] = os.environ) -> Settings:
        return cls(
            engine=env.get("PRISM_ENGINE", cls.engine),
            storage=env.get("PRISM_STORAGE", cls.storage),
            database_url=env.get("PRISM_DATABASE_URL"),
            cookie_secure=env.get("PRISM_COOKIE_SECURE", "0") == "1",
        )
