"""Google's Gemini as a provider, over its Interactions API. Nobody has approved it, so it is off. docs/agent/phase5-agent.md

It needs three settings at once: PRISM_MODEL_PROVIDER=gemini, a key, and PRISM_EXTERNAL_MODEL_APPROVED=1. What it is
asked leaves this computer: the message, and the conditions in force. Titles, records and feedback stay here.

Written against the public documentation as of 2026-12-27, and only ever run against a stand-in on this computer.
"""
from __future__ import annotations

import http.client
import json
import re
import ssl
import threading
from collections.abc import Callable, Iterator
from time import monotonic, perf_counter
from typing import Any

from app.agent.providers import Completion, Request, Unavailable

HOST, PATH = "generativelanguage.googleapis.com", "/v1beta/interactions?alt=sse"
_LARGEST_ANSWER = 1_000_000


class GeminiModel:
    """The same limits as for the model on this computer: one deadline for everything, and a cap on open questions."""

    name, external = "gemini", True

    def __init__(self, key: str, model: str, timeout: float = 8.0, concurrency: int = 1, *,
                 connect: Callable[[float], http.client.HTTPConnection] | None = None) -> None:
        if not re.fullmatch(r"gemini-[a-z0-9.-]{1,60}", model):
            raise ValueError("not the name of a Gemini model")
        self._key, self.model, self._timeout = key, model, timeout
        self._slots = threading.BoundedSemaphore(concurrency)
        self._connect = connect or (lambda left: http.client.HTTPSConnection(HOST, timeout=left, context=ssl.create_default_context()))

    def __repr__(self) -> str:
        return f"GeminiModel({self.model!r})"  # Without the key.

    def complete(self, request: Request) -> str:
        return self.stream(request).text

    def stream(self, request: Request, on_text: Callable[[str], None] = lambda _: None) -> Completion:
        if not self._slots.acquire(blocking=False):
            raise Unavailable("busy")
        start = perf_counter()
        try:
            answer = _Answer(on_text, start)
            for event in self._events(json.dumps(self._body(request)).encode(), monotonic() + self._timeout, request.still):
                answer.take(event)
            return answer.finished(bool(request.tools), {tool.name for tool in request.tools})
        finally:
            self._slots.release()

    def _body(self, request: Request) -> dict[str, Any]:
        shown = "\n\n".join(f"Input: {asked}\nOutput: {answer}" for asked, answer in request.examples)
        body: dict[str, Any] = {
            "model": self.model, "stream": True, "store": False,  # By default Google keeps every request for weeks.
            "system_instruction": request.system + (f"\n\nExamples\n\n{shown}" if shown else ""), "input": request.question,
            # The thoughts of the model count, too, so there has to be room for some.
            "generation_config": {"max_output_tokens": request.most_tokens + 512, "thinking_level": "low", **({} if request.varied else {"seed": 0})},
        }
        if request.tools:
            body["tools"] = [{"type": "function", "name": t.name, "description": t.description, "parameters": t.parameters} for t in request.tools]
            body["generation_config"]["tool_choice"] = "any"
        elif request.schema:
            body["response_format"] = {"type": "text", "mime_type": "application/json", "schema": request.schema}
        return body

    def _events(self, body: bytes, deadline: float, still: Callable[[], None]) -> Iterator[dict[str, Any]]:
        connection, size, data = None, 0, b""
        try:
            connection = self._connect(_left(deadline))
            connection.connect()
            still()
            connection.request("POST", PATH, body, {"Content-Type": "application/json", "x-goog-api-key": self._key})
            sock = connection.sock  # The connection lets go of it as soon as the server says that it is the last answer.
            sock.settimeout(_left(deadline))
            response = connection.getresponse()
            if response.status != 200:  # Redirects too: the key goes nowhere else.
                raise Unavailable("busy" if response.status == 429 else "refused", sent=True)
            while True:
                sock.settimeout(_left(deadline))
                line = response.readline(_LARGEST_ANSWER + 1)
                size += len(line)
                if size > _LARGEST_ANSWER:
                    raise Unavailable("invalid", sent=True)
                if line.startswith(b"data:"):
                    data += line[5:].strip()
                    continue
                if data and data != b"[DONE]" and not line.strip():
                    yield _parsed(data)
                if not line:
                    return
                if not line.strip():
                    data = b""
        except TimeoutError:
            raise Unavailable("timeout", sent=True) from None
        except (OSError, http.client.HTTPException):
            raise Unavailable("unreachable", sent=True) from None
        finally:
            if connection:
                connection.close()


class _Answer:
    """Puts the pieces of one answer together: text, or the arguments of a function."""

    def __init__(self, on_text: Callable[[str], None], start: float) -> None:
        self._on_text, self._start = on_text, start
        self._text: list[str] = []
        self._arguments: list[str] = []
        self._called: str | None = None
        self._whole: dict[str, Any] | None = None
        self._first: float | None = None
        self._last: dict[str, Any] | None = None

    def take(self, event: dict[str, Any]) -> None:
        kind = event.get("event_type") or event.get("type")
        if kind == "step.start" and isinstance(step := event.get("step"), dict) and step.get("type") == "function_call":
            if self._called is not None:
                raise Unavailable("invalid", sent=True)  # One message is one tool.
            self._called = str(step.get("name"))
            if isinstance(step.get("arguments"), dict) and step["arguments"]:  # Whole, and not in pieces.
                self._heard()
                self._whole = step["arguments"]
        elif kind == "step.delta" and isinstance(delta := event.get("delta"), dict):
            if delta.get("type") == "text" and isinstance(delta.get("text"), str):
                self._heard()
                self._text.append(delta["text"])
                self._on_text(delta["text"])
            elif delta.get("type") == "arguments_delta" and isinstance(delta.get("arguments"), str):
                self._heard()
                self._arguments.append(delta["arguments"])
        elif kind == "error":
            raise Unavailable("refused", sent=True)
        elif kind == "interaction.completed":
            self._last = event.get("interaction") if isinstance(event.get("interaction"), dict) else {}

    def _heard(self) -> None:
        if self._first is None:
            self._first = round((perf_counter() - self._start) * 1000, 3)

    def finished(self, wants_tool: bool, names: set[str]) -> Completion:
        if self._last is None or self._last.get("status") not in ("completed", "requires_action"):
            raise Unavailable("invalid", sent=True)  # Cut off, blocked or failed.
        text = "".join(self._text)
        if wants_tool:
            arguments = _parsed("".join(self._arguments).encode()) if self._arguments else self._whole or {}
            if self._called not in names or "tool" in arguments:
                raise Unavailable("invalid", sent=True)
            text = json.dumps({"tool": self._called, **arguments}, ensure_ascii=False)
        elif not text or self._called is not None:
            raise Unavailable("invalid", sent=True)
        usage = self._last.get("usage") if isinstance(self._last.get("usage"), dict) else {}
        thoughts, written = (_count(usage.get(name)) for name in ("total_thought_tokens", "total_output_tokens"))
        return Completion(text, self._first, round((perf_counter() - self._start) * 1000, 3), _count(usage.get("total_input_tokens")),
                          None if written is None else written + (thoughts or 0))


def _left(deadline: float) -> float:
    if (left := deadline - monotonic()) <= 0:
        raise TimeoutError
    return left


def _count(value: Any) -> int | None:
    return value if type(value) is int else None


def _parsed(data: bytes) -> dict[str, Any]:
    try:
        value = json.loads(data)
    except ValueError:
        value = None
    if not isinstance(value, dict):
        raise Unavailable("invalid", sent=True)
    return value
