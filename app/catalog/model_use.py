"""Whether the titles of a source may be given to a language model, here or at a provider.

Whoever runs a model asks first. Nothing here runs one or sends anything. The decisions are kept in a
local file, apart from `source_permissions`: being allowed to store and show a title says nothing about
giving it to a model, and neither place can stand in for the other. docs/agent/title-review.md explains it.
"""
from __future__ import annotations

import unicodedata
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Annotated, Literal

from pydantic import (AfterValidator, AwareDatetime, BaseModel, ConfigDict, Field, StringConstraints, ValidationError,
                      model_validator)

from app.catalog.jsonfiles import add_to_log, explain, read_log
from app.catalog.permissions import NotPermitted
from app.catalog.records import not_cleared, research_only

# Where a model of this provider works, and so what somebody has to allow. A provider that is not here is refused.
PROVIDERS = {"ollama": "local_inference", "gemini": "external_llm"}
Use = Literal["local_inference", "external_llm"]


def tidy(value: str) -> str:
    return " ".join(unicodedata.normalize("NFC", value).split())


def _plain(value: str) -> str:
    """People decide by what they see, so nothing may be in it that they cannot see, or that a terminal obeys."""
    if value != tidy(value) or any(unicodedata.category(c) in ("Cc", "Cf", "Co", "Cs") for c in value):
        raise ValueError("has hidden characters, needless spaces or an unusual encoding")
    return value


def _known(provider: str) -> str:
    if provider not in PROVIDERS:
        raise ValueError(f"is not one of the known providers: {', '.join(PROVIDERS)}")
    return provider


Version1 = Annotated[int, Field(ge=1, le=1)]
Plain = Annotated[str, StringConstraints(min_length=1, max_length=300), AfterValidator(_plain)]
Provider = Annotated[str, AfterValidator(_known)]


class Decision(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)

    schema_version: Version1 = 1
    source: Annotated[str, StringConstraints(pattern=r"^[a-z0-9_-]+$")]
    snapshot: Plain  # What was decided for invented titles, or for one state of the catalogue, holds for nothing else.
    provider: Provider
    use: Use
    allowed: bool
    basis: Plain
    decided_by: Plain
    decided_at: AwareDatetime
    valid_until: date | None  # The last day.

    @model_validator(mode="after")
    def _consistent(self) -> Decision:
        if self.use != PROVIDERS[self.provider]:
            raise ValueError(f"{self.provider} is {PROVIDERS[self.provider]}, not {self.use}")
        if self.valid_until is not None and not self.allowed:
            raise ValueError("only a permission can have a last day")
        if self.allowed and research_only({"source": self.source}, None):
            raise ValueError(f"{self.source} is licensed for research only")
        if self.allowed and not_cleared({"source": self.source}):
            raise ValueError(f"{self.source} is not used")
        return self


class ModelUses:
    """The decisions as they are in the file now. The latest one counts, and without one the answer is no."""

    def __init__(self, path: Path) -> None:
        self._latest = {(d.source, d.snapshot, d.provider): d for d in read_log(path, Decision)}

    def latest(self, source: str, snapshot: str, provider: str) -> Decision | None:
        return self._latest.get((source, snapshot, provider))

    def problem(self, source: str, snapshot: str, provider: str, model: str) -> str | None:
        """Why this model may not have the titles, or None."""
        if provider not in PROVIDERS:
            return f"{provider!r} is not one of the known providers: {', '.join(PROVIDERS)}"
        # Ollama passes such models on to its own servers, so they are not local whatever was decided.
        if PROVIDERS[provider] == "local_inference" and model.casefold().endswith("cloud"):
            return f"{model!r} does not run on this computer"
        decision = self.latest(source, snapshot, provider)
        if decision is None:
            reason = "nobody has decided about it"
        elif not decision.allowed:
            reason = "it was denied"
        elif decision.valid_until is not None and decision.valid_until < datetime.now(timezone.utc).date():
            reason = f"it ended on {decision.valid_until}"
        else:
            return None
        return f"{source} {snapshot!r} has no permission for {PROVIDERS[provider]!r} with {provider}: {reason}"

    def require(self, source: str, snapshot: str, provider: str, model: str) -> None:
        if problem := self.problem(source, snapshot, provider, model):
            raise NotPermitted(problem)


def decide_use(path: Path, *, source: str, snapshot: str, provider: str, use: str, allowed: bool, basis: str,
               decided_by: str, valid_until: date | None = None) -> bool:
    """Records a decision, unless the current one is the same. Earlier ones stay in the file."""
    now = datetime.now(timezone.utc)
    if valid_until is not None and valid_until < now.date():
        raise ValueError("valid_until is in the past")
    try:
        decision = Decision(source=source, snapshot=snapshot, provider=provider, use=use, allowed=allowed, basis=basis,
                            decided_by=decided_by, decided_at=now, valid_until=valid_until)
    except ValidationError as exc:
        raise ValueError(explain(exc)) from None
    previous = ModelUses(path).latest(source, snapshot, provider)
    if previous is not None and previous.model_copy(update={"decided_at": now}) == decision:
        return False
    add_to_log(path, decision)
    return True
