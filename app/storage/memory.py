"""Sessions in this process only. They are gone after a restart."""
from __future__ import annotations

import threading
import time
from collections import OrderedDict
from collections.abc import Callable, Collection
from dataclasses import dataclass, field, replace
from datetime import datetime
from typing import Any

from app.errors import IdempotencyConflict, StaleState
from app.session import Answer, FeedbackEvent, Search, SessionState, Snapshot
from app.storage.base import Loaded, RequestKey, Write, new_token

# Answers and snapshots kept per session. Forgetting an old answer cannot apply a write twice: its
# state_version is stale by then, and used event ids are remembered separately.
HISTORY_LIMIT = 500
SEARCH_LIMIT = 100


@dataclass
class _Record:
    last_used: float
    state: SessionState = SessionState()
    events: dict[str, FeedbackEvent] = field(default_factory=dict)
    snapshots: OrderedDict[str, Snapshot] = field(default_factory=OrderedDict)
    answers: OrderedDict[tuple[str, str], tuple[str, Answer]] = field(default_factory=OrderedDict)
    searches: OrderedDict[str, Search] = field(default_factory=OrderedDict)

    def original(self, key: RequestKey) -> Answer | None:
        if (known := self.answers.get((key.kind, key.id))) is None:
            if key.kind == "event" and key.id in self.events:
                raise IdempotencyConflict()  # Taken by an event that a chat turn created.
            return None
        if known[0] != key.fingerprint:
            raise IdempotencyConflict()
        return known[1]


class InMemorySessionStore:
    """Drops idle and least recently used sessions. The lock only covers dictionary access."""

    def __init__(self, *, ttl_seconds: float = 86_400, max_sessions: int = 10_000,
                 clock: Callable[[], float] = time.monotonic) -> None:
        self._ttl = ttl_seconds
        self._max = max_sessions
        self._clock = clock
        self._lock = threading.Lock()
        self._sessions: OrderedDict[str, _Record] = OrderedDict()

    def create(self) -> str:
        with self._lock:
            return self._add(_Record(self._clock()))

    def load(self, token: str | None, key: RequestKey | None = None, snapshot_id: str | None = None,
             search_id: str | None = None) -> Loaded | None:
        with self._lock:
            if (record := self._find(token)) is None:
                return None
            return Loaded(record.state, record.original(key) if key else None,
                          record.snapshots.get(snapshot_id) if snapshot_id else None,
                          record.searches.get(search_id) if search_id else None)

    def commit(self, token: str | None, write: Write) -> tuple[str, Answer]:
        if write.still:
            # First, because the lock is no place to wait for a database. Whoever is told to stop here although a
            # copy of the request got through meanwhile will get that copy's answer when they ask again.
            write.still(None)
        with self._lock:
            if token is None:
                record = _Record(self._clock())
            elif (record := self._find(token)) is None:
                raise StaleState()  # Dropped since it was loaded.
            if (original := record.original(write.key)) is not None:
                return token, original
            if record.state.version != write.base_version:
                raise StaleState()
            # Only plain assignments from here on, so this cannot stop half way.
            if write.state.version != write.base_version:
                record.state = write.state
                record.snapshots[write.state.current.snapshot_id] = write.state.current
                _trim(record.snapshots, HISTORY_LIMIT)
                if write.event:
                    record.events[write.event.event_id] = write.event
            else:
                record.state = replace(record.state, offer=write.state.offer)
            record.answers[write.key.kind, write.key.id] = (write.key.fingerprint, write.answer)
            _trim(record.answers, HISTORY_LIMIT)
            return token or self._add(record), write.answer

    def told(self, token: str | None, request_ids: Collection[str]) -> dict[str, Any]:
        with self._lock:
            record = self._sessions.get(token) if token else None  # Not _find, which is a use of the session.
            if record is None or record.last_used < self._clock() - self._ttl:
                return {}
            known = {one: record.answers.get(("request", one)) for one in request_ids}
        return {one: found[1].about for one, found in known.items() if found}

    def remember(self, token: str | None, search: Search, now: datetime) -> str:
        with self._lock:
            record = self._find(token)
            if record is None:
                token = self._add(record := _Record(self._clock()))
            for old in [old for old in record.searches.values() if old.expires_at <= now]:
                del record.searches[old.search_id]
            record.searches[search.search_id] = search
            _trim(record.searches, SEARCH_LIMIT)
            return token

    def history(self, token: str) -> list[FeedbackEvent]:
        with self._lock:
            record = self._find(token)
            return list(record.events.values()) if record else []

    def check(self) -> None:
        pass

    def close(self) -> None:
        pass

    def _add(self, record: _Record) -> str:
        self._expire()
        token = new_token()
        self._sessions[token] = record
        while len(self._sessions) > self._max:
            self._sessions.popitem(last=False)
        return token

    def _find(self, token: str | None) -> _Record | None:
        self._expire()
        record = self._sessions.get(token) if token else None
        if record:
            record.last_used = self._clock()
            self._sessions.move_to_end(token)
        return record

    def _expire(self) -> None:
        # Entries are ordered by last use, so stop at the first live one.
        deadline = self._clock() - self._ttl
        while self._sessions:
            token, record = next(iter(self._sessions.items()))
            if record.last_used >= deadline:
                return
            del self._sessions[token]


def _trim(history: OrderedDict[Any, Any], most: int) -> None:
    while len(history) > most:
        history.popitem(last=False)
