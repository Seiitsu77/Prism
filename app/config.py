"""Settings from environment variables."""
from __future__ import annotations

import os
import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import timedelta


@dataclass(frozen=True)
class Settings:
    engine: str = "fake"
    storage: str = "memory"
    # `bundled` is whatever comes with the engine. `postgres` is the approved catalogue.
    catalog: str = "bundled"
    # Holds a password, so it stays out of reprs and logs.
    database_url: str | None = field(default=None, repr=False)
    # How long skipping an item hides it.
    skip_ttl: timedelta = timedelta(hours=24)
    # Must be on wherever the site is served over HTTPS. Off by default for local HTTP.
    cookie_secure: bool = False

    @classmethod
    def from_env(cls, env: Mapping[str, str] = os.environ) -> Settings:
        return cls(
            engine=env.get("PRISM_ENGINE", cls.engine),
            storage=env.get("PRISM_STORAGE", cls.storage),
            catalog=env.get("PRISM_CATALOG", cls.catalog),
            database_url=env.get("PRISM_DATABASE_URL"),
            skip_ttl=_hours("PRISM_SKIP_TTL_HOURS", env.get("PRISM_SKIP_TTL_HOURS", "24")),
            cookie_secure=env.get("PRISM_COOKIE_SECURE", "0") == "1",
        )

    @property
    def needs_database(self) -> bool:
        return "postgres" in (self.storage, self.catalog)

    def validate(self) -> None:
        """Names the first setting that is wrong. docs/agent/model-serving.md lists what goes together."""
        for name, value, allowed in (("PRISM_ENGINE", self.engine, ("fake", "domains")),
                                     ("PRISM_STORAGE", self.storage, ("memory", "postgres")),
                                     ("PRISM_CATALOG", self.catalog, ("bundled", "postgres"))):
            if value not in allowed:
                raise ValueError(f"Unknown {name}: {value!r}. Use {' or '.join(allowed)}")
        if self.catalog == "postgres" and self.engine != "domains":
            raise ValueError("PRISM_CATALOG=postgres requires PRISM_ENGINE=domains: "
                             "the fake engine only knows its own three works")
        if self.needs_database and not self.database_url:
            name = "PRISM_STORAGE" if self.storage == "postgres" else "PRISM_CATALOG"
            raise ValueError(f"{name}=postgres requires PRISM_DATABASE_URL")


def _hours(name: str, value: str) -> timedelta:
    """Whole hours, up to a year: a skip is temporary, so there is no setting for "forever"."""
    # At most four digits after any leading zeros, so nothing long is ever converted.
    number = re.fullmatch(r"0*([1-9][0-9]{0,3})", value)
    if not number or (hours := int(number[1])) > 8760:
        raise ValueError(f"{name} must be a whole number of hours from 1 to 8760")
    return timedelta(hours=hours)
