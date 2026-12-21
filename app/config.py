"""Settings from environment variables. No secrets are needed in Phase 1."""
from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    engine: str = "fake"
    # Must be on wherever the site is served over HTTPS. Off by default for local HTTP.
    cookie_secure: bool = False

    @classmethod
    def from_env(cls, env: Mapping[str, str] = os.environ) -> Settings:
        return cls(
            engine=env.get("PRISM_ENGINE", cls.engine),
            cookie_secure=env.get("PRISM_COOKIE_SECURE", "0") == "1",
        )
