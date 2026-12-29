"""Numbers about recommendation requests, as JSON lines on the "prism.metrics" logger.

Only durations, counts, versions and names from fixed sets are recorded. What a user typed, watched
or was shown must never get here, and neither must filters, because themes come from what they typed.
docs/agent/model-serving.md lists the fields. app/logging.json sends the lines to stderr.
"""
from __future__ import annotations

import json
import logging
import os
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime, timezone
from time import perf_counter, thread_time
from typing import Any

logger = logging.getLogger("prism.metrics")

_request: ContextVar[dict[str, Any] | None] = ContextVar("prism_request", default=None)
_arrived: ContextVar[float | None] = ContextVar("prism_arrived", default=None)
_conversation: ContextVar[bool] = ContextVar("prism_conversation", default=False)
_prices: tuple[float, float] | None = None
_route: ContextVar[str] = ContextVar("prism_route", default="rules")


class _Totals:
    """Since this process started."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._counts = dict.fromkeys(("recommendations", "empty", "failed", "database_failures"), 0)

    def add(self, *names: str) -> dict[str, Any]:
        with self._lock:
            for name in names:
                self._counts[name] = self._counts.get(name, 0) + 1
            counts = dict(self._counts)
        answered = counts["recommendations"] - counts["failed"]
        rates = {"empty_rate": round(counts["empty"] / answered, 4) if answered else None}
        if asked := counts.get("as_configured", 0) + counts.get("fallbacks", 0):  # Only with personalisation.
            rates["fallback_rate"] = round(counts.get("fallbacks", 0) / asked, 4)
        return counts | rates


class _Routes:
    """Since this process started, too. Apart from the others, which only count requests for a list."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._counts = dict.fromkeys(("rules", "guard", "model", "rejected", "fallback"), 0)

    def count(self, route: str) -> dict[str, int]:
        with self._lock:
            self._counts[route] += 1
            return dict(self._counts)


_totals, _routes = _Totals(), _Routes()


def totals() -> dict[str, Any]:
    return _totals.add()


class Arrival:
    """ASGI middleware that remembers when a request got here, because it may have to wait for a free thread."""

    def __init__(self, app: Any) -> None:
        self._app = app

    async def __call__(self, scope: Any, receive: Any, send: Any) -> None:
        _arrived.set(perf_counter())  # Every request has a context of its own, which its thread gets a copy of.
        await self._app(scope, receive, send)


def _queued(start: float) -> dict[str, float]:
    arrived = _arrived.get()
    return {} if arrived is None else {"queued_ms": round((start - arrived) * 1000, 3)}


@contextmanager
def request(route: str) -> Iterator[None]:
    """Writes one line if the request asked the engine for a list. Replays and questions do not."""
    fields: dict[str, Any] = {}
    outer = _request.set(fields)
    start, outcome, failed, computed = perf_counter(), "OK", False, thread_time()
    try:
        yield
    except Exception as exc:
        # Asking for a stale version is the client's business. Everything from 500 on is ours.
        outcome, failed = getattr(exc, "code", "INTERNAL_ERROR"), getattr(exc, "status", 500) >= 500
        raise
    finally:
        _request.reset(outer)
        if "domain" in fields:  # Set as soon as the engine is asked.
            total, computed = milliseconds(start), round((thread_time() - computed) * 1000, 3)
            empty = fields.get("returned") == 0 and not failed
            ranked = ["fallbacks" if fields["fallback"] else "as_configured"] if "strategy" in fields else []
            totals = _totals.add("recommendations", *["empty"] * empty, *["failed"] * failed, *ranked)
            _write("recommendation", route=route, outcome=outcome, total_ms=total, **_queued(start), cpu_ms=computed,
                   **fields, empty=empty, pid=os.getpid(), totals=totals)


def note(**fields: Any) -> None:
    """Adds to the current request's line. Does nothing outside a request."""
    if (current := _request.get()) is not None:
        current.update(fields)


def took(name: str, start: float) -> None:
    """Adds to what was already measured under this name, if a request takes the same step again."""
    if (current := _request.get()) is not None:
        current[name] = round(current.get(name, 0) + milliseconds(start), 3)


@contextmanager
def timed(name: str) -> Iterator[None]:
    start = perf_counter()
    try:
        yield
    finally:
        took(name, start)


@contextmanager
def aside(name: str) -> Iterator[None]:
    """The engine is asked for something else than the list of this request, whose line only gets the time that it took."""
    start, line = perf_counter(), _request.set(None)
    try:
        yield
    finally:
        _request.reset(line)
        took(name, start)


@contextmanager
def measured(event: str) -> Iterator[dict[str, Any]]:
    """One line of its own for a request that is not about a list: how it ended, how long it took, and what is put
    into the dict, for which the rules above hold as well.
    """
    fields: dict[str, Any] = {}
    start, outcome = perf_counter(), "OK"
    try:
        yield fields
    except Exception as exc:
        outcome = getattr(exc, "code", "INTERNAL_ERROR")
        raise
    finally:
        _write(event, outcome=outcome, total_ms=milliseconds(start), **_queued(start), **fields)


@contextmanager
def tool(name: str) -> Iterator[dict[str, Any]]:
    """One line for each tool that the conversation uses. What it was asked for and what it found are not in it."""
    fields: dict[str, Any] = {}
    start, outcome = perf_counter(), "OK"
    try:
        yield fields
    except Exception as exc:
        outcome = getattr(exc, "code", "INTERNAL_ERROR")
        raise
    finally:
        if _conversation.get():
            _write("tool_call", tool=name, outcome=outcome, total_ms=milliseconds(start), **fields)


@contextmanager
def conversation() -> Iterator[None]:
    """Around one turn of a conversation. The same tools run for the buttons, and those have a line of their own."""
    inside, route = _conversation.set(True), _route.set("rules")
    try:
        yield
    finally:
        _conversation.reset(inside)
        _route.reset(route)


def route() -> str:
    """How the message of this turn was read, as `intent` has recorded it. Without a model it was the rules."""
    return _route.get()


def count_database_failure() -> None:
    _write("database_failure", totals=_totals.add("database_failures"))


def intent(route: str, reason: str, kind: str, total_ms: float, model_ms: float | None, **proposed: str | None) -> None:
    """How a parser with a model came to its answer. All names are from fixed sets, and what was said is not in here.

    In the llm_first mode `proposed` is the kind that the model named, next to `kind`, which is what the checks left
    of it. Both go to the line of the request as well. Its `outcome` tells whether anything was written.
    """
    _write("intent", route=route, reason=reason, kind=kind, **proposed, total_ms=total_ms, model_ms=model_ms, totals=_routes.count(route))
    _route.set(route)
    if proposed:
        note(intent_proposed=proposed["proposed"], intent_kind=kind)


def model_call(purpose: str, provider: str, model: str, outcome: str, total_ms: float, first_ms: float | None = None,
               input_tokens: int | None = None, output_tokens: int | None = None) -> None:
    """One line for each question to a model. `first_ms` is how long it took until the first piece of the answer.

    `cost_usd` is worked out from the prices in the settings. It is 0 for a model on this computer, and null if a price
    or a count is missing, because an estimate would look like a bill.
    """
    cost = 0.0 if provider == "ollama" else None
    if cost is None and _prices and input_tokens is not None and output_tokens is not None:
        cost = round((input_tokens * _prices[0] + output_tokens * _prices[1]) / 1_000_000, 8)
    _write("model_call", purpose=purpose, provider=provider, model=model, outcome=outcome, total_ms=total_ms, first_ms=first_ms,
           input_tokens=input_tokens, output_tokens=output_tokens, cost_usd=cost)


def set_prices(prices: tuple[float, float] | None) -> None:
    """In US dollars for a million tokens, first those that go in and then those that come out."""
    global _prices
    _prices = prices


def milliseconds(start: float) -> float:
    return round((perf_counter() - start) * 1000, 3)


def _write(event: str, **fields: Any) -> None:
    if logger.isEnabledFor(logging.INFO):
        logger.info(json.dumps({"time": datetime.now(timezone.utc).isoformat(), "event": event, **fields}))
