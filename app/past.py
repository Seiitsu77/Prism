"""What of a session may still be read: the list, the feedback, what the assistant remembers, and earlier answers.

A permission can end while a session goes on. Nothing that is stored changes then. Everything is looked at again each time
that it is read, so it is gone at once, and comes back if the permission does. docs/agent/past-lists-plan.md

Writing always starts from the stored session and never from what this module leaves of it.
"""
from __future__ import annotations

from collections.abc import Iterable, Iterator
from contextlib import AbstractContextManager, nullcontext
from dataclasses import dataclass, replace
from datetime import datetime
from typing import Any, Protocol

from app.agent.memory import Memory
from app.session import ABOUT, Answer, FeedbackEvent, Origin, Reference, SessionState, Snapshot
from app.storage import Loaded

# In place of an earlier answer that cannot be shown to be fine. It says nothing about the reason, because it does not
# know which one it is, and it is in both languages, because the request that is sent again need not name one.
GONE = "这段回复现在不能再显示了，请重新提问。 This reply can't be shown any more. Please ask again."
# Nobody knows where it came from. No state of the catalogue has this number, so it can never be shown to be the same.
UNKNOWN = Origin(catalog=-1)
_ANYTHING = Reference("unknown:unknown:unknown", UNKNOWN)


class Checks(Protocol):
    """app/catalog/shown.py. Everything in `request` goes by one look at the permissions, as long as that is recent."""

    def request(self) -> AbstractContextManager[None]: ...

    def began(self) -> datetime | None: ...

    def hidden(self, references: Iterable[Reference], db: Any | None = None, *, again: bool = False) -> frozenset[Reference]: ...


class NoChecks:
    """Without a database there are only works that came with the application."""

    def request(self) -> AbstractContextManager[None]:
        return nullcontext()

    def began(self) -> datetime | None:
        return None

    def hidden(self, references: Iterable[Reference], db: Any | None = None, *, again: bool = False) -> frozenset[Reference]:
        return frozenset()


@dataclass(frozen=True)
class View:
    """A session, or an answer, without what may not be shown now."""

    hidden: frozenset[Reference] = frozenset()

    def hides(self, item_key: str, origin: Origin | None) -> bool:
        return Reference(item_key, origin or UNKNOWN) in self.hidden

    def state(self, state: SessionState) -> SessionState:
        if not self.hidden:
            return state
        return replace(state, current=self.list(state.current), active=self.events(state.active),
                       offer=None if any(one in self.hidden for one in remembered(state)) else state.offer)

    def list(self, shown: Snapshot) -> Snapshot:
        """With one work gone it is no list at all: "the third one" would be another work than on the page."""
        return replace(shown, items=()) if any(self.hides(item.item_key, shown.origin) for item in shown.items) else shown

    def rest(self, shown: Snapshot) -> Snapshot:
        """For a request that names the work itself. Its place does not matter then."""
        return replace(shown, items=tuple(item for item in shown.items if not self.hides(item.item_key, shown.origin)))

    def events(self, active: tuple[FeedbackEvent, ...]) -> tuple[FeedbackEvent, ...]:
        """The feedback stays, and can be undone. Only the title is left out."""
        return tuple(replace(event, title="") if event.item_key and self.hides(event.item_key, event.origin) else event
                     for event in active)

    def tells(self, works: Iterable[Reference]) -> bool:
        """Whether a reply that goes by these works may be shown. Its words and the list next to it say nothing about that."""
        return not any(one in self.hidden for one in works)

    def answer(self, answer: Answer) -> Answer:
        """An answer as it is sent, whether it is a new one or a repeated one."""
        body = answer.body
        if any(self.hides(item["item_key"], answer.origin) for item in body["items"]):
            body = body | {"items": []}
        if "reply" in body and not self.tells(told(answer)):
            body = body | {"reply": GONE}
        if ABOUT in (trace := body.get("agent") or {}):
            body = body | {"agent": {name: value for name, value in trace.items() if name != ABOUT}}
        return replace(answer, body=body, active=self.events(answer.active))


def listed(shown: Snapshot | None) -> Iterator[Reference]:
    return (Reference(item.item_key, shown.origin) for item in shown.items) if shown else iter(())


def marked(active: Iterable[FeedbackEvent]) -> Iterator[Reference]:
    return (Reference(event.item_key, event.origin or UNKNOWN) for event in active if event.item_key)


def remembered(state: SessionState) -> list[Reference]:
    """What the assistant would go on about. Earlier versions did not keep where it came from."""
    memory = Memory.of(state.offer)
    known = {one.item_key for one in memory.rests_on}
    return [*memory.rests_on, *(Reference(key, UNKNOWN) for key, _ in memory.works if key not in known)]


def told(answer: Answer) -> list[Reference]:
    """What a reply was about. Without a note of it nobody can tell, so such a reply is about something unknown."""
    works = noted(answer.about)
    return [_ANYTHING] if works is None else works


def noted(about: Any) -> list[Reference] | None:
    """The works in such a note. None if there is no note, or none that can be read."""
    try:
        return [Reference.of(one) for one in about] if isinstance(about, list) else None
    except (TypeError, ValueError):
        return None


def everything(state: SessionState) -> list[Reference]:
    return [*listed(state.current), *marked(state.active), *remembered(state)]


def answered(answer: Answer) -> list[Reference]:
    return [*(Reference(item["item_key"], answer.origin) for item in answer.body["items"]), *marked(answer.active),
            *(told(answer) if "reply" in answer.body else ())]


def loaded(found: Loaded) -> list[Reference]:
    """All that a request can make use of or repeat."""
    if found.original:
        return answered(found.original)
    return [*everything(found.state), *listed(found.seen),
            *((Reference(key, found.search.origin) for key in found.search.titles) if found.search else ())]


def dated(references: Iterable[Reference], at: datetime | None) -> list[Reference]:
    """What a request has just read is as old as its first look at the permissions."""
    return [one if one.origin.at else Reference(one.item_key, replace(one.origin, at=at)) for one in references]
