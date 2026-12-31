"""What the next message of a conversation may refer to: an open question, and the works that were just talked about.

It is kept with the session, in the column that used to hold the open question alone. An older version finds a shape
in there that it does not know and ignores it. No word of what somebody typed is in here, only item keys, titles from
the catalogue and names from fixed sets. Any change to the session ends it.
"""
from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field, replace
from typing import Any

from app.library import Work
from app.session import Reference

_KIND = "memory"
MOST_WORKS = 4
# "It" is forgotten after this many answers that were about something else.
LONGEST = 3
MISSING = "missing"


@dataclass(frozen=True)
class Memory:
    offer: Mapping[str, Any] | None = None  # What a plain yes would carry out: offers.py.
    works: tuple[tuple[str, str], ...] = ()  # Item keys and titles, in the order in which they were named.
    topic: str | None = None  # What the last question about them was. MISSING if the last answer was that there is no such work.
    age: int = 0
    # Everything that this rests on, with where it came from. If one of them may not be shown any more, neither may the
    # rest be used: an offer to look for "more of these genres" says what the genres were.
    rests_on: tuple[Reference, ...] = field(default=(), compare=False)

    @classmethod
    def of(cls, stored: Mapping[str, Any] | None) -> Memory:
        if not stored:
            return cls()
        if stored.get("kind") != _KIND:
            return cls(offer=stored)
        try:
            works = tuple((str(key), str(title)) for key, title in stored["works"])
            rests_on = tuple(map(Reference.of, stored.get("rests_on", ())))
            return cls(stored.get("offer"), works[:MOST_WORKS], stored.get("topic"), int(stored.get("age", 0)), rests_on)
        except (KeyError, TypeError, ValueError):
            return cls()  # From another version. Better to ask than to guess what it meant.

    def stored(self) -> dict[str, Any] | None:
        rests_on = {"rests_on": [one.stored() for one in self.rests_on]} if self.rests_on else {}
        if not self.works and self.topic != MISSING and not (self.offer and rests_on):
            return dict(self.offer) if self.offer else None
        return {"kind": _KIND, "offer": dict(self.offer) if self.offer else None,
                "works": [list(work) for work in self.works], "topic": self.topic, "age": self.age, **rests_on}

    @property
    def titles(self) -> tuple[str, ...]:
        return tuple(title for _, title in self.works)

    def about(self, works: Iterable[Work], topic: str | None) -> Memory:
        return Memory(None, tuple((w.item_key, w.title) for w in works)[:MOST_WORKS], topic)

    def asking(self, offer: Mapping[str, Any] | None) -> Memory:
        """After an answer that was about none of them. An offer only stands for one message."""
        kept = self if self.works and self.age + 1 < LONGEST else Memory()
        return replace(kept, offer=offer, age=kept.age + 1 if kept.works else 0)
