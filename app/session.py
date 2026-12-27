"""What a session is and how it changes. No storage, locks or I/O: see app/storage."""
from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta, timezone
from typing import Any

from app.schemas import AnimeFilters, Item, MovieFilters, make_filters

DEFAULT_LIMIT = 10


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


@dataclass(frozen=True)
class ServingIdentity:
    """What ranked a list. With its filters, `avoided`, limit and `ranked_at`, enough to compute it again.

    Internal: none of this is part of a response.
    """

    engine: str = "unknown"
    model_version: str | None = None  # None if the engine does not publish one.
    catalog_revision: int | None = None  # None if the catalogue comes with the engine.
    config_revision: str | None = None  # The settings that affect which items are hidden and their order.


@dataclass(frozen=True)
class Display:
    """The language of a list's titles, if the client asked for one. docs/agent/display-language.md

    `title_revision` is internal: with the policy, it says exactly which names the titles were chosen from.
    """

    locale: str
    policy: str
    title_revision: int

    def to_wire(self) -> dict[str, str]:
        return {"locale": self.locale, "policy": self.policy}


@dataclass(frozen=True)
class Snapshot:
    """One list as returned, in display order. Ordinals resolve against this, never a newer list."""

    snapshot_id: str | None
    filters: AnimeFilters | MovieFilters
    items: tuple[Item, ...]
    limit: int = DEFAULT_LIMIT
    identity: ServingIdentity = ServingIdentity()
    ranked_at: datetime | None = None  # Decides which skips still counted.
    # Genres that movies are not to have, as asked for in the conversation. Internal, like `identity`:
    # the filters in contracts/ have no place for them.
    avoided: tuple[str, ...] = ()
    display: Display | None = None  # None if the titles are simply those of the catalogue.


@dataclass(frozen=True)
class Search:
    """What a search by title found, as it was shown. It changes nothing by itself, but a like can refer to it."""

    search_id: str
    titles: Mapping[str, str]  # By item key.
    display: Display
    catalog_revision: int
    expires_at: datetime


@dataclass(frozen=True)
class FeedbackEvent:
    """`watched`, `like`, `save` and `skip` are kept as they are. None of them implies another."""

    event_id: str
    action: str
    created_at: datetime  # Kept in UTC.
    item_key: str | None = None
    title: str | None = None
    snapshot_id: str | None = None
    target_event_id: str | None = None
    state_version: int = 0  # Set by SessionState.advance.
    search_id: str | None = None  # Instead of a snapshot, if a search had found the item.

    def __post_init__(self) -> None:
        if self.created_at.utcoffset() is None:
            raise ValueError("created_at needs a time zone")
        object.__setattr__(self, "created_at", self.created_at.astimezone(timezone.utc))


@dataclass(frozen=True)
class Exclusions:
    """Which items feedback hides.

    Watching hides an item for good. Skipping means "not now": it hides the item for `skip_ttl` and
    says nothing about taste. The event itself stays in the history and can still be undone.

    Liking hides an item only with personalisation, which looks for others like it instead. Saving
    never does.
    """

    skip_ttl: timedelta = timedelta(hours=24)
    clock: Callable[[], datetime] = utcnow
    liked: bool = False  # Whether liked items are hidden.

    @property
    def revision(self) -> str:
        return f"skip_ttl_seconds={int(self.skip_ttl.total_seconds())}" + ";liked=hidden" * self.liked

    def keys(self, domain: str, active: Iterable[FeedbackEvent], now: datetime) -> list[str]:
        """Hidden item keys in one domain. Other domains are none of the engine's business."""
        for_good = ("watched", "like") if self.liked else ("watched",)
        hidden = {
            e.item_key for e in active
            if e.action in for_good or (e.action == "skip" and now < e.created_at + self.skip_ttl)
        }
        return sorted(k for k in hidden if k and k.startswith(domain + ":"))


@dataclass(frozen=True)
class Signals:
    """What feedback says about taste, which is only what the user said: a like is a like, and nothing
    else is. Two likes of one item are one, until both are undone.
    """

    liked: tuple[str, ...] = ()  # Item keys of all domains, the most recently liked first.
    counts: Mapping[str, int] = field(default_factory=dict)  # Items with each kind of feedback.

    @classmethod
    def of(cls, active: Iterable[FeedbackEvent]) -> Signals:
        items: dict[str, dict[str, None]] = {}
        for event in reversed([*active]):
            if event.item_key:
                items.setdefault(event.action, {}).setdefault(event.item_key)
        return cls(tuple(items.get("like", ())), {action: len(items[action]) for action in sorted(items)})


@dataclass(frozen=True)
class Proposal:
    """A fully computed change that nobody has written yet."""

    filters: AnimeFilters | MovieFilters
    limit: int
    items: tuple[Item, ...]
    identity: ServingIdentity
    ranked_at: datetime
    event: FeedbackEvent | None = None
    avoided: tuple[str, ...] = ()
    display: Display | None = None


@dataclass(frozen=True)
class Answer:
    """A response body, plus the feedback that was active when it was written.

    Both are kept for replays, so a retry gets the original feedback even if only the retry asks
    for it.
    """

    body: dict[str, Any]
    active: tuple[FeedbackEvent, ...]

    def to_wire(self, *, include_feedback: bool, include_agent: bool = False) -> dict[str, Any]:
        """`agent` says how a message was answered. It is recorded with the body, and only shown on request."""
        body = self.body if include_agent else {name: value for name, value in self.body.items() if name != "agent"}
        return body | {"feedback": feedback_to_wire(self.active)} if include_feedback else body


@dataclass(frozen=True)
class SessionState:
    """One anonymous user's state at one version."""

    version: int = 0
    current: Snapshot = Snapshot(None, make_filters("anime"), ())
    active: tuple[FeedbackEvent, ...] = ()  # Item feedback that has not been undone, oldest first.
    # What the next message may refer to, as app/agent/memory.py writes it: an open question, and the works that the
    # last answers were about. Any change ends it.
    offer: Mapping[str, Any] | None = None

    @property
    def locale(self) -> str | None:
        return self.current.display.locale if self.current.display else None

    def advance(self, snapshot: Snapshot, event: FeedbackEvent | None
                ) -> tuple[SessionState, FeedbackEvent | None]:
        """The next state, and the event as it goes into the history."""
        version, active = self.version + 1, self.active
        if event:
            event = replace(event, state_version=version)
            active = (tuple(e for e in active if e.event_id != event.target_event_id)
                      if event.target_event_id else (*active, event))
        return SessionState(version, snapshot, active), event

    def answer(self, **extra: Any) -> Answer:
        return Answer(self.to_wire() | extra, self.active)

    def to_wire(self) -> dict[str, Any]:
        wire = {
            "state_version": self.version,
            "snapshot_id": self.current.snapshot_id,
            "filters": self.current.filters.to_wire(),
            "items": [item_to_wire(item) for item in self.current.items],
        }
        if self.current.display:
            wire["display"] = self.current.display.to_wire()
        return wire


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
