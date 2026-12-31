"""Where answers come from. Whoever asks a model knows nothing about its address, its transport or its keys.

local_model.py is the Ollama on this computer, and gemini.py is Google's service, which nobody has approved so far.
docs/agent/web-byok-proposal.md describes what another one would have to keep to. Tests have one that follows a script.
"""
from __future__ import annotations

import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from time import monotonic
from typing import Any, Protocol


class Unavailable(Exception):
    """No usable answer. The message is one of a few fixed words, never anything that was sent or received."""

    def __init__(self, reason: str, *, sent: bool = False) -> None:
        super().__init__(reason)
        self.sent = sent  # Whether the model was asked at all. "Busy" and "loading" come before that.


@dataclass(frozen=True)
class ToolSpec:
    """One tool that a model may choose. `parameters` is the schema of an object, in the plain form for grammars."""

    name: str
    description: str
    parameters: dict[str, Any]


def nothing_to_check() -> None:
    """For a question that has nothing in it that somebody has to allow."""


@dataclass(frozen=True)
class Request:
    """One question, complete: a provider adds nothing to it and remembers nothing of it.

    With `tools` the answer is one object: the name of the chosen one as "tool", and its arguments next to it. With a
    `schema` it is an object like that, and with neither it is plain text.
    """

    system: str
    examples: tuple[tuple[str, str], ...]  # What was asked, and what the right answer was.
    question: str
    schema: dict[str, Any] | None
    most_tokens: int
    tools: tuple[ToolSpec, ...] = field(default=())
    varied: bool = False  # For wording. A choice has to come out the same every time, and a sentence had better not.
    # Raises if what is in here may not be sent any more. Every provider calls it once it has waited for all that there is
    # to wait for, so that nothing but the sending is left: what a model has got cannot be taken back.
    still: Callable[[], None] = field(default=nothing_to_check, compare=False, repr=False)


@dataclass(frozen=True)
class Completion:
    """An answer that nobody has checked yet, and what it took. A provider that does not know a number leaves it out."""

    text: str
    first_ms: float | None = None  # Until the first piece of the text was there.
    total_ms: float | None = None
    input_tokens: int | None = None
    output_tokens: int | None = None


class Provider(Protocol):
    def complete(self, request: Request) -> str:
        """The text of the answer, which nobody has checked yet. Raises Unavailable without one, and nothing else but what
        `request.still` raises."""
        ...


class Streaming(Provider, Protocol):
    name: str  # For logs: "ollama" or "gemini".
    model: str
    # Whether what it is asked leaves this computer. Titles and records of the catalogue may not.
    external: bool

    def stream(self, request: Request, on_text: Callable[[str], None] = lambda _: None) -> Completion:
        """The same, piece by piece. `on_text` gets each one as it arrives, unchecked."""
        ...


class Breaker:
    """Stops asking a model that keeps failing, so that nobody waits for a timeout again and again.

    After `failures` in a row it answers at once, for `pause` seconds. Then one question goes through, and the rest
    depends on that one. Being busy or still loading is no failure: the model is fine and will answer the next one.
    """

    _FAILURES = ("timeout", "unreachable", "invalid", "refused")

    def __init__(self, provider: Streaming, failures: int = 3, pause: float = 30.0, clock: Callable[[], float] = monotonic) -> None:
        self._provider, self._most, self._pause, self._clock = provider, failures, pause, clock
        self._lock = threading.Lock()
        self._failed = 0
        self._open_until: float | None = None
        self.name, self.model, self.external = provider.name, provider.model, provider.external

    def complete(self, request: Request) -> str:
        return self.stream(request).text

    def stream(self, request: Request, on_text: Callable[[str], None] = lambda _: None) -> Completion:
        with self._lock:
            if self._open_until is not None:
                if self._clock() < self._open_until:
                    raise Unavailable("paused")
                self._open_until = self._clock() + self._pause  # For everybody but this one.
        try:
            answer = self._provider.stream(request, on_text)
        except Unavailable as problem:
            if str(problem) in self._FAILURES:
                self._count()
            raise
        with self._lock:
            self._failed, self._open_until = 0, None
        return answer

    def _count(self) -> None:
        with self._lock:
            self._failed += 1
            if self._failed >= self._most:
                self._open_until = self._clock() + self._pause
