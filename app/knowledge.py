"""Answers about works, and how far each one can be trusted. docs/agent/phase5-agent.md

There are four kinds. What the approved catalogue says. What an approved source outside of it says, of which there is
none at present. What changes with time, so that somebody would have to look it up now. And what nobody here can
answer. Every answer says which one it is, and none of them claims more than its source can know: the newest film in
the catalogue is only that, and not the newest one there is.
"""
from __future__ import annotations

import re
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import date
from typing import Any, Literal, Protocol

from app.library import Found, Library, Work
from app.schemas import Locale

Scope = Literal["catalogue", "approved_source", "needs_live_check", "unknown"]
# The most works that one answer names.
MOST = 4


@dataclass(frozen=True)
class Statement:
    """What an approved source says. It is quoted with its name and its date, and never mixed with the catalogue."""

    text: str
    source: str
    as_of: date


class KnowledgeSource(Protocol):
    """Somewhere to look things up that has been approved for it. It gets a topic and a name, and never the message."""

    def look_up(self, topic: str, subject: str, locale: Locale) -> Statement | None: ...


@dataclass(frozen=True)
class Facts:
    """All that an answer may be made of. Whoever words it, a template or a model, adds nothing."""

    tool: str
    topic: str
    works: tuple[Work, ...] = ()  # In the order in which to name them.
    scope: tuple[Scope, ...] = ("catalogue",)
    outcome: str = "found"  # found, none, several (which one is meant?) or gone (it cannot be shown now).
    more: Mapping[str, Any] = field(default_factory=dict)
    statement: Statement | None = None

    @property
    def about(self) -> tuple[Work, ...]:
        """What "it" means in the next message."""
        return self.more.get("about", self.works)

    @property
    def all_works(self) -> tuple[Work, ...]:
        """Every one that the answer may go by, also where it only gives a hint, such as what else is newer."""
        return tuple(dict.fromkeys(_works_in((self.works, self.more))))


def _works_in(value: Any) -> Iterator[Work]:
    if isinstance(value, Work):
        yield value
    elif isinstance(value, (Mapping, tuple, list)):
        for one in value.values() if isinstance(value, Mapping) else value:
            yield from _works_in(one)


def details(tool: str, topic: str, work: Work, today: date) -> Facts:
    """One work. What is not on record is part of the answer, too."""
    known = {
        "length": work.length is not None, "year": work.year is not None, "overview": True,
        "plot": bool(work.synopsis or work.labels),
    }.get(topic, False)
    scope: tuple[Scope, ...] = ("needs_live_check",) if topic == "where" else ("catalogue",) if known else ("unknown",)
    if topic == "year" and work.year is not None and work.year >= today.year:
        scope = ("catalogue", "needs_live_check")  # There is a year on record, and no date.
    return Facts(tool, topic, (work,), scope, more={"when": when(work, today)})


def series(title: str) -> str:
    """What the parts of a series have in common in their names: 《某某：续篇》 and 《某某2》 are both 某某."""
    base = re.split(r"[:：]", title)[0]
    base = re.sub(r"(?:\s*(?:第[一二三四五六七八九十\d]+[季部]|(?:Season|Part)\s*\d+|\d{1,2}|[IVX]{1,4}))+\s*$", "", base).strip()
    return base or title


def when(work: Work, today: date) -> str:
    """By the year alone, because that is all there is. Within this year nobody can tell."""
    if work.year is None:
        return "undated"
    return "released" if work.year < today.year else "upcoming" if work.year > today.year else "this_year"


def compare(topic: str, works: Sequence[Work]) -> Facts:
    shared = [label for label in works[0].labels if all(label in work.labels for work in works[1:])]
    own = {work.item_key: [label for label in work.labels if label not in shared] for work in works}
    comparable = len({work.domain for work in works}) == 1  # Episodes and minutes are no match.
    values = {"length": [w.length for w in works], "year": [w.year for w in works]}.get(topic)
    known = values is None or None not in values and (comparable or topic == "year")
    return Facts("compare_items", topic, tuple(works), ("catalogue",) if known else ("unknown",),
                 more={"shared": shared, "own": own, "comparable": comparable})


def about(library: Library, sources: Sequence[KnowledgeSource], topic: str, subject: str | None, domain: str | None,
          locale: Locale | None, today: date) -> Facts:
    """A question about something that goes by a name."""
    tool = "answer_question"
    found = library.find(subject, domain, locale) if subject else Found()
    if not found.works and domain and subject:
        found = library.find(subject, None, locale)  # Many call an animated film a film.
    if topic in ("latest", "order"):
        facts = _latest(found.works, today) if topic == "latest" else _order(found.works)
    elif len(found.whole or found.works) == 1:
        facts = details(tool, topic, (found.whole or found.works)[0], today)
    elif found.works:
        several = found.whole or found.works
        facts = Facts(tool, topic, several[:MOST], outcome="several", more={"total": len(several)})
    else:
        facts = Facts(tool, topic, (), ("needs_live_check",) if topic == "where" else ("unknown",), "none")
    if subject and facts.outcome != "several":
        for source in sources:
            if statement := source.look_up(topic, subject, locale or "zh-CN"):
                scope = ("approved_source", *(s for s in facts.scope if s == "catalogue"))
                return replace(facts, scope=scope, statement=statement)
    return facts


def _latest(works: Sequence[Work], today: date) -> Facts:
    if not works:
        return Facts("answer_question", "latest", (), ("unknown", "needs_live_check"), "none")
    dated = sorted((w for w in works if w.year is not None), key=lambda w: (-w.year, w.item_key))
    groups = {kind: tuple(w for w in dated if when(w, today) == kind) for kind in ("released", "this_year", "upcoming")}
    newest = {kind: tuple(w for w in group if w.year == group[0].year)[:2] for kind, group in groups.items() if group}
    # What is certainly out comes first. The rest is worth knowing, but nobody can watch it for certain.
    named = tuple(w for kind in ("this_year", "released", "upcoming") for w in newest.get(kind, ()))[:MOST]
    talked = newest.get("this_year") or newest.get("released") or newest.get("upcoming") or tuple(works[:MOST])
    return Facts("answer_question", "latest", named or tuple(works[:MOST]), ("catalogue", "needs_live_check"),
                 more={"newest": newest, "undated": len(works) - len(dated), "total": len(works), "about": talked})


def _order(works: Sequence[Work]) -> Facts:
    if not works:
        return Facts("answer_question", "order", (), ("unknown",), "none")
    dated = sorted((w for w in works if w.year is not None), key=lambda w: (w.year, w.item_key))
    named = tuple(dated[:6]) or tuple(works[:MOST])
    return Facts("answer_question", "order", named, ("catalogue",),
                 more={"total": len(works), "dated": len(dated), "undated": len(works) - len(dated)})
