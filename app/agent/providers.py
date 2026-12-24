"""Where answers come from. Whoever asks a model knows nothing about its address, its transport or its keys.

There is one provider now: the Ollama on this computer (local_model.py). docs/agent/web-byok-proposal.md describes
what another one would have to keep to. Tests have one of their own that follows a script.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Protocol


class Unavailable(Exception):
    """No usable answer. The message is one of a few fixed words, never anything that was sent or received."""

    def __init__(self, reason: str, *, sent: bool = False) -> None:
        super().__init__(reason)
        self.sent = sent  # Whether the model was asked at all. "Busy" and "loading" come before that.


@dataclass(frozen=True)
class Request:
    """One question, complete: a provider adds nothing to it and remembers nothing of it."""

    system: str
    examples: tuple[tuple[str, str], ...]  # What was asked, and what the right answer was.
    question: str
    schema: dict[str, Any]
    most_tokens: int


class Provider(Protocol):
    def complete(self, request: Request) -> str:
        """The text of the answer, which nobody has checked yet. Raises Unavailable, and nothing else, without one."""
        ...
