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


def count_database_failure() -> None:
    _write("database_failure", totals=_totals.add("database_failures"))


def intent(route: str, reason: str, kind: str, total_ms: float, model_ms: float | None, **proposed: str | None) -> None:
    """How a parser with a model came to its answer. All names are from fixed sets, and what was said is not in here.

    In the llm_first mode `proposed` is the kind that the model named, next to `kind`, which is what the checks left
    of it. Both go to the line of the request as well. Its `outcome` tells whether anything was written.
    """
    _write("intent", route=route, reason=reason, kind=kind, **proposed, total_ms=total_ms, model_ms=model_ms, totals=_routes.count(route))
    if proposed:
        note(intent_proposed=proposed["proposed"], intent_kind=kind)


def milliseconds(start: float) -> float:
    return round((perf_counter() - start) * 1000, 3)


def _write(event: str, **fields: Any) -> None:
    if logger.isEnabledFor(logging.INFO):
        logger.info(json.dumps({"time": datetime.now(timezone.utc).isoformat(), "event": event, **fields}))
