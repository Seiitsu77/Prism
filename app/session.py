"""In-memory, single-process sessions. Replace before running more than one worker."""
from __future__ import annotations

import secrets
import threading
import time
from collections import OrderedDict
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from typing import Any

from app.errors import IdempotencyConflict, SnapshotNotFound
from app.schemas import AnimeFilters, Item, MovieFilters, make_filters

DEFAULT_LIMIT = 10
# Replay records and snapshots kept per session. Forgetting an old replay cannot apply a write
# twice: its state_version is stale by then, and used event ids are remembered separately.
HISTORY_LIMIT = 500
# Feedback that hides an item. Saving or liking says nothing about having watched it.
EXCLUDING_ACTIONS = frozenset({"watched", "skip"})


@dataclass(frozen=True)
class Snapshot:
    """What the user saw, in display order. Ordinals resolve against this, never a newer list."""

    snapshot_id: str | None
    filters: AnimeFilters | MovieFilters
    items: tuple[Item, ...]


@dataclass(frozen=True)
class FeedbackEvent:
    event_id: str
    action: str
    item_key: str | None = None
    title: str | None = None
    target_event_id: str | None = None
    state_version: int = 0  # Set by Session.commit.


@dataclass(frozen=True)
class Proposal:
    """A fully computed change. Nothing is written until Session.commit."""

    filters: AnimeFilters | MovieFilters
    limit: int
    items: tuple[Item, ...]
    event: FeedbackEvent | None = None


@dataclass(frozen=True)
class Answer:
    """A response body, plus the feedback that was active when it was written.

    Both are kept for replays, so a retry gets the original feedback even if only the retry asks
    for it.
    """

    body: dict[str, Any]
    active: tuple[FeedbackEvent, ...]

    def to_wire(self, *, include_feedback: bool) -> dict[str, Any]:
        return self.body | {"feedback": feedback_to_wire(self.active)} if include_feedback else self.body


@dataclass
class Session:
    """One anonymous user's state. Hold `lock` for every read-check-write sequence."""

    token: str
    version: int = 0
    current: Snapshot = field(default_factory=lambda: Snapshot(None, make_filters("anime"), ()))
    limit: int = DEFAULT_LIMIT
    events: dict[str, FeedbackEvent] = field(default_factory=dict)
    lock: threading.Lock = field(default_factory=threading.Lock, repr=False)
    _snapshots: OrderedDict[str, Snapshot] = field(default_factory=OrderedDict, repr=False)
    _replays: OrderedDict[tuple[str, str], tuple[Any, Answer]] = field(default_factory=OrderedDict, repr=False)

    def snapshot(self, snapshot_id: str) -> Snapshot:
        try:
            return self._snapshots[snapshot_id]
        except KeyError:
            raise SnapshotNotFound() from None

    def active_events(self) -> list[FeedbackEvent]:
        """Item feedback that has not been undone, oldest first."""
        undone = {e.target_event_id for e in self.events.values()}
        return [e for e in self.events.values() if e.item_key and e.event_id not in undone]

    def excluded(self, domain: str, events: list[FeedbackEvent] | None = None) -> list[str]:
        """Hidden item keys in one domain. Other domains are none of the engine's business."""
        events = self.active_events() if events is None else events
        keys = {e.item_key for e in events if e.action in EXCLUDING_ACTIONS}
        return sorted(k for k in keys if k and k.startswith(domain + ":"))

    def commit(self, proposal: Proposal, snapshot_id: str) -> None:
        """Apply a proposal. Only plain assignments, so it cannot stop half way."""
        event = proposal.event and replace(proposal.event, state_version=self.version + 1)
        self.current = Snapshot(snapshot_id, proposal.filters, proposal.items)
        self.limit = proposal.limit
        self.version += 1
        self._snapshots[snapshot_id] = self.current
        _trim(self._snapshots)
        if event:
            self.events[event.event_id] = event

    def answer(self, **extra: Any) -> Answer:
        return Answer(self.to_wire() | extra, tuple(self.active_events()))

    def replay(self, key: tuple[str, str], payload: Any) -> Answer | None:
        """The original answer to a repeated request, or None if the key is new."""
        record = self._replays.get(key)
        if record is None:
            return None
        if record[0] != payload:
            raise IdempotencyConflict()
        return record[1]

    def remember(self, key: tuple[str, str], payload: Any, answer: Answer) -> None:
        self._replays[key] = (payload, answer)
        _trim(self._replays)

    def to_wire(self) -> dict[str, Any]:
        return {
            "state_version": self.version,
            "snapshot_id": self.current.snapshot_id,
            "filters": self.current.filters.to_wire(),
            "items": [item_to_wire(item) for item in self.current.items],
        }


def item_to_wire(item: Item) -> dict[str, Any]:
    wire = item.model_dump(mode="json")
    # Same key order as contracts/flow.json.
    return {"item_key": wire.pop("item_key"), **wire}


def feedback_to_wire(active: tuple[FeedbackEvent, ...]) -> dict[str, Any]:
    def keys(action: str) -> list[str | None]:
        # An item saved twice is listed once, and stays until both events are undone.
        return list(dict.fromkeys(e.item_key for e in active if e.action == action))

    return {
        "saved_item_keys": keys("save"),
        "liked_item_keys": keys("like"),
        "active_events": [
            {"event_id": e.event_id, "action": e.action, "item_key": e.item_key, "title": e.title,
             "state_version": e.state_version}
            for e in active
        ],
    }


def _trim(history: OrderedDict[Any, Any]) -> None:
    while len(history) > HISTORY_LIMIT:
        history.popitem(last=False)


class SessionStore:
    """Maps opaque server-issued tokens to sessions, dropping idle and least recently used ones."""

    def __init__(self, *, ttl_seconds: float = 86_400, max_sessions: int = 10_000,
                 clock: Callable[[], float] = time.monotonic) -> None:
        self._ttl = ttl_seconds
        self._max = max_sessions
        self._clock = clock
        self._lock = threading.Lock()
        self._sessions: OrderedDict[str, tuple[float, Session]] = OrderedDict()

    @staticmethod
    def new() -> Session:
        """An unregistered session. It is only kept once passed to `add`."""
        return Session(token=secrets.token_urlsafe(32))

    def find(self, token: str | None) -> Session | None:
        with self._lock:
            self._expire()
            entry = self._sessions.get(token) if token else None
            if entry is None:
                return None
            self._touch(entry[1])
            return entry[1]

    def add(self, session: Session) -> None:
        with self._lock:
            self._expire()
            self._touch(session)
            while len(self._sessions) > self._max:
                self._sessions.popitem(last=False)

    def _touch(self, session: Session) -> None:
        self._sessions[session.token] = (self._clock(), session)
        self._sessions.move_to_end(session.token)

    def _expire(self) -> None:
        # Entries are ordered by last use, so stop at the first live one.
        deadline = self._clock() - self._ttl
        while self._sessions:
            token, (last_used, _) = next(iter(self._sessions.items()))
            if last_used >= deadline:
                return
            del self._sessions[token]
