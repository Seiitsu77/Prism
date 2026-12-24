"""Settings from environment variables."""
from __future__ import annotations

import os
import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import timedelta

# `off`, and the names in app/personalization/strategies.py. That module is only imported if one is chosen.
PERSONALIZATION = ("off", "labels", "labels_cold_start", "semantic", "structured", "structured_mmr")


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
    # What likes do: nothing (`off`), or similar items come first, by `labels` or by `semantic` similarity
    # as well, and the liked ones themselves are not recommended again. `labels_cold_start` also has a varied
    # page for people without likes. `structured` compares more than labels, and `structured_mmr` then mixes
    # the page. docs/agent/personalization.md
    personalization: str = "off"
    # The vectors to use for `semantic`.
    embedding_model: str | None = None
    embedding_version: str | None = None
    embedding_dimension: int | None = None
    # Who reads chat messages: only the fixed rules, or (`hybrid`) also the model in the Ollama on this computer
    # for searches that the rules do not fully understand. docs/agent/hybrid-intents.md
    # With `llm_first` that model reads all of them, and the rules check it. docs/agent/llm-first.md
    intent_mode: str = "rules"
    # The most that one message may wait for the model, in seconds, and how many may do so at once.
    intent_timeout: float = 8.0
    intent_concurrency: int = 1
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
            personalization=env.get("PRISM_PERSONALIZATION", cls.personalization),
            embedding_model=env.get("PRISM_EMBEDDING_MODEL"),
            embedding_version=env.get("PRISM_EMBEDDING_VERSION"),
            embedding_dimension=_dimension("PRISM_EMBEDDING_DIMENSION", env.get("PRISM_EMBEDDING_DIMENSION")),
            intent_mode=env.get("PRISM_INTENT_MODE", cls.intent_mode),
            intent_timeout=_whole("PRISM_INTENT_TIMEOUT_SECONDS", env.get("PRISM_INTENT_TIMEOUT_SECONDS", "8"), 60),
            intent_concurrency=_whole("PRISM_INTENT_CONCURRENCY", env.get("PRISM_INTENT_CONCURRENCY", "1"), 8),
            cookie_secure=env.get("PRISM_COOKIE_SECURE", "0") == "1",
        )

    @property
    def needs_database(self) -> bool:
        return "postgres" in (self.storage, self.catalog)

    def validate(self) -> None:
        """Names the first setting that is wrong. docs/agent/model-serving.md lists what goes together."""
        for name, value, allowed in (("PRISM_ENGINE", self.engine, ("fake", "domains")),
                                     ("PRISM_STORAGE", self.storage, ("memory", "postgres")),
                                     ("PRISM_CATALOG", self.catalog, ("bundled", "postgres")),
                                     ("PRISM_PERSONALIZATION", self.personalization, PERSONALIZATION),
                                     ("PRISM_INTENT_MODE", self.intent_mode, ("rules", "hybrid", "llm_first"))):
            if value not in allowed:
                raise ValueError(f"Unknown {name}: {value!r}. Use {' or '.join(allowed)}")
        if self.catalog == "postgres" and self.engine != "domains":
            raise ValueError("PRISM_CATALOG=postgres requires PRISM_ENGINE=domains: "
                             "the fake engine only knows its own three works")
        if self.personalization != "off" and self.catalog != "postgres":
            raise ValueError(f"PRISM_PERSONALIZATION={self.personalization} requires PRISM_CATALOG=postgres: "
                             "what somebody likes is worked out from the approved catalogue")
        if self.personalization == "semantic" and not (
                self.embedding_model and self.embedding_version and self.embedding_dimension):
            raise ValueError("PRISM_PERSONALIZATION=semantic requires PRISM_EMBEDDING_MODEL, PRISM_EMBEDDING_VERSION "
                             "and PRISM_EMBEDDING_DIMENSION")
        if self.needs_database and not self.database_url:
            name = "PRISM_STORAGE" if self.storage == "postgres" else "PRISM_CATALOG"
            raise ValueError(f"{name}=postgres requires PRISM_DATABASE_URL")


def _dimension(name: str, value: str | None) -> int | None:
    if value is None:
        return None
    if not re.fullmatch(r"[1-9][0-9]{0,4}", value) or int(value) > 16000:
        raise ValueError(f"{name} must be a whole number from 1 to 16000")
    return int(value)


def _whole(name: str, value: str, most: int) -> int:
    if not re.fullmatch(r"[1-9][0-9]?", value) or int(value) > most:
        raise ValueError(f"{name} must be a whole number from 1 to {most}")
    return int(value)


def _hours(name: str, value: str) -> timedelta:
    """Whole hours, up to a year: a skip is temporary, so there is no setting for "forever"."""
    # At most four digits after any leading zeros, so nothing long is ever converted.
    number = re.fullmatch(r"0*([1-9][0-9]{0,3})", value)
    if not number or (hours := int(number[1])) > 8760:
        raise ValueError(f"{name} must be a whole number of hours from 1 to 8760")
    return timedelta(hours=hours)
