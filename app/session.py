"""What a session is and how it changes. No storage, locks or I/O: see app/storage."""
from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta, timezone
from typing import Any

from app.schemas import AnimeFilters, Item, MovieFilters, make_filters

DEFAULT_LIMIT = 10
# Where an answer keeps what it was about, among what is said about how it was made. Never part of a response.
ABOUT = "about"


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
class Origin:
    """Where something came from that somebody was shown: which state of the catalogue, and of the names, and when.

    Internal. app/past.py needs it to tell whether that may still be shown, and whether it is still the same.
    """

    catalog: int | None = None  # None if it came with the engine. Nobody has to permit that.
    titles: int | None = None  # None if a title is simply that of the catalogue.
    at: datetime | None = None  # By the clock of the database. None if nobody knows.


@dataclass(frozen=True)
class Reference:
    """A work that somebody was told about. Internal, like its origin."""

    item_key: str
    origin: Origin

    def stored(self) -> list[Any]:
        at = self.origin.at
        return [self.item_key, self.origin.catalog, self.origin.titles, at and at.isoformat()]

    @classmethod
    def of(cls, stored: Sequence[Any]) -> Reference:
        key, catalog, titles, at = stored
        return cls(str(key), Origin(catalog, titles, at and datetime.fromisoformat(at)))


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
    at: datetime | None = field(default=None, compare=False)  # When it was made, as in Origin.

    @property
    def origin(self) -> Origin:
        return Origin(self.identity.catalog_revision, self.display and self.display.title_revision, self.at)


@dataclass(frozen=True)
class Search:
    """What a search by title found, as it was shown. It changes nothing by itself, but a like can refer to it."""

    search_id: str
    titles: Mapping[str, str]  # By item key.
    display: Display
    catalog_revision: int
    expires_at: datetime
    at: datetime | None = field(default=None, compare=False)  # When it was made, as in Origin.

    @property
    def origin(self) -> Origin:
        return Origin(self.catalog_revision, self.display.title_revision, self.at)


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
    origin: Origin | None = field(default=None, compare=False)  # Of the title. None if nobody knows.

    @property
    def hidden(self) -> bool:
        """Whether its work may not be shown now. app/past.py leaves the title empty then, and it has one otherwise."""
        return self.title == ""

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
    withheld: bool = False  # Whether there are likes that nothing may be made of now. They are not among `liked`.

    @classmethod
    def of(cls, active: Iterable[FeedbackEvent]) -> Signals:
        items: dict[str, dict[str, None]] = {}
        likes: dict[str, None] = {}
        for event in reversed([*active]):
            if event.item_key:
                items.setdefault(event.action, {}).setdefault(event.item_key)
                if event.action == "like" and not event.hidden:
                    likes.setdefault(event.item_key)
        return cls(tuple(likes), {action: len(items[action]) for action in sorted(items)}, len(likes) < len(items.get("like", ())))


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

    @property
    def origin(self) -> Origin:
        return Origin(self.identity.catalog_revision, self.display and self.display.title_revision)


@dataclass(frozen=True)
class Answer:
    """A response body, plus the feedback that was active when it was written.

    Both are kept for replays, so a retry gets the original feedback even if only the retry asks
    for it. What of it may still be shown is decided each time that it is sent: app/past.py.
    """

    body: dict[str, Any]
    active: tuple[FeedbackEvent, ...]
    origin: Origin = field(default=Origin(), compare=False)  # Of the list in it.

    @property
    def about(self) -> Any:
        """The works that the reply goes by, as they were noted. None if nobody has: see app/past.py."""
        return (self.body.get("agent") or {}).get(ABOUT)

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
        return Answer(self.to_wire() | extra, self.active, self.current.origin)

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
