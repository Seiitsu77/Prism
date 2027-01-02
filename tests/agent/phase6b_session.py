"""The server's side of the 6B trial, invented and in memory: who confirmed what, for how long, and what was taken back.

What a state says comes from here and from nowhere else. Permission is decided by the prototype of phase 6A: a taste
and a wish for tonight are claims with a consent each, and the plots and labels are records with a grant. A session
owns all that was said in it, so clearing it takes everything of it away. Likes are kept apart and stay.

An answer is begun, ranked and finished. It is only given if nothing has changed from the beginning to the end, not even
back and forth. The few sentences that a viewer can say are a script and nothing that would understand language.
"""
from __future__ import annotations

from collections.abc import Callable, Mapping
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as TooLate
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta
from secrets import token_hex
from typing import Any

from tests.agent import phase6b_advisor as advisor
from tests.agent.evidence_permissions import Claim, Label, Request, State, add_grant, decide, remember, revoke, usable
from tests.agent.phase6b_advisor import Withheld
from tests.agent.phase6b_cases import FILMS, INITIAL, Record
from tests.agent.synth_6a import GRANTS, NOW, RECORDS, USER, consent, deliver, grant, label

DESK = "synth-editorial"
SAID = RECORDS["R9"]  # "I like ..., but tonight I do not want ...". Two things, and each is confirmed on its own.
CLAIMS = {"taste": Claim("payoff", True), "tonight": Claim("slow_burn", False, tonight=True)}
USES = ("rank", "explain", "display")

SCRIPT = {
    "zh-CN": {"今晚看什么？": "pick", "那另一部呢？": "other", "为什么不是另一部？": "why", "别剧透": "hush", "我改主意了，慢一点也可以": "slower"},
    "en": {"What should I watch tonight?": "pick", "And the other one?": "other", "Why not the other one?": "why", "No spoilers, please": "hush",
           "I changed my mind, slower is fine": "slower"},
}
PREFACE = {"slower": {"zh-CN": "好，今晚不限节奏了，我重新挑过。", "en": "Sure, no limit on the pace tonight. I've chosen again. "},
           "changed": {"zh-CN": "条件变过了，我重新挑过。", "en": "Something has changed since, so I've chosen again. "}}


def record(film: Record) -> Label:
    """One approved record. With another word in it, it is another one, and nobody has checked that."""
    said = [film.pacing, film.narrative, film.premise_zh, film.premise_en]
    return label(repr(said), DESK, f"6b/{film.id}", "matched", film.id, field="plot", voice="reference", credit=advisor.CREDIT["zh-CN"], spoiler=False)


def number(count: int) -> str:
    return f"{0x6b00 + count:04x}"


@dataclass
class _Session:
    max_minutes: int | None
    ledger: State = field(repr=False)
    consents: dict[str, str] = field(default_factory=dict, repr=False)  # What is confirmed, and by which consent.
    changes: int = 0
    asked: int = 0
    told: int = 0  # The latest question that got its answer.
    shown: list[str] | None = None  # The list that the viewer has in mind when they say "the other one".
    quiet: bool = False


@dataclass(frozen=True)
class Ticket:
    """Names the moment for which an answer is made. It holds for no other, and for no other session."""

    session: str = field(repr=False)
    number: int
    changes: tuple[int, int]
    state: Mapping[str, Any] = field(repr=False)
    ends: datetime


class Desk:
    """`rank` is the other module: it gets a state and gives a list. Whatever it says is checked."""

    def __init__(self, rank: Callable[[Mapping[str, Any]], Mapping[str, Any]], *, within: float = 5.0) -> None:
        self.rank, self.within, self.now = rank, within, NOW
        self.likes, self.sessions, self.changes, self.events = {*INITIAL["liked"]}, {}, 0, 0
        self.ledger = State()
        self.records = [record(film) for film in FILMS.values() if film.premise_zh]
        for one in self.records:
            self.ledger, _ = deliver(self.ledger, one)
        self.permit()
        self.changes = 0
        self._pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="phase6b")

    def close(self) -> None:
        self._pool.shutdown(wait=False, cancel_futures=True)

    # What the project decides. No session gets here

    def permit(self, until: datetime | None = None) -> None:
        """A new permission in place of the last one. One that was withdrawn does not come back."""
        self.withdraw()
        self.events += 1
        for kind in ("terms", "approval"):
            self.ledger = add_grant(self.ledger, grant(kind, number(self.events), DESK, {*USES}, "plot", until=until, needs_credit=kind == "terms"))

    def withdraw(self) -> None:
        for one in self.ledger.grants:
            self.ledger = revoke(self.ledger, f"withdrawn-{one.grant_id}", one.grant_id, self.now)
        self.changes += 1

    def like(self, code: str) -> None:
        self.likes.add(code)
        self.changes += 1

    def unlike(self, code: str) -> None:
        self.likes.discard(code)
        self.changes += 1

    # What a viewer does in a session

    def open(self, max_minutes: int | None = INITIAL["max_minutes"]) -> str:
        ledger = add_grant(State(), next(one for one in GRANTS if (one.kind, one.source) == ("approval", "user")))
        name = token_hex(8)
        self.sessions[name] = _Session(max_minutes, deliver(ledger, SAID)[0])
        return name

    def clear(self, session: str) -> None:
        self.sessions.pop(session, None)

    def confirm(self, session: str, what: str, lasts: timedelta = timedelta(hours=4)) -> None:
        """Only this one thing, only in this session and only for so long. What was taken back takes a new consent.

        Confirmed again, it takes the place of the last one. Otherwise that one would go on when this one is taken back.
        """
        one = self._session(session)
        self.undo(session, what)
        self.events += 1
        given = consent(number(self.events), SAID, CLAIMS[what], session=session, until=self.now + lasts)
        one.ledger, _ = remember(add_grant(one.ledger, given), SAID, [CLAIMS[what]], self._asks(session))
        one.consents[what] = given.grant_id
        one.changes += 1

    def undo(self, session: str, what: str) -> None:
        one = self._session(session)
        if given := one.consents.pop(what, None):
            one.ledger = revoke(one.ledger, f"undone-{given}", given, self.now)
            one.changes += 1

    def limit(self, session: str, max_minutes: int | None) -> None:
        self._session(session).max_minutes = max_minutes
        self._session(session).changes += 1

    def _session(self, session: str) -> _Session:
        if session not in self.sessions:
            raise Withheld("gone")
        return self.sessions[session]

    def _asks(self, session: str) -> Request:
        return Request("personalize", self.now, USER, session)

    def state(self, session: str) -> dict[str, Any]:
        """Worked out anew each time, so what has run out is gone without anybody doing anything."""
        one = self._session(session)
        holds = {(made.kind, made.name, made.value) for made in usable(one.ledger, self._asks(session), "preference", "tonight")}
        told = all(decide(self.ledger, each, Request(use, self.now)).allowed for each in self.records for use in USES)
        return {"liked": sorted(self.likes), "max_minutes": one.max_minutes, "taste": ("preference", "payoff", True) in holds,
                "tonight": ("tonight", "slow_burn", False) in holds, "evidence": told}

    # An answer

    def begin(self, session: str) -> Ticket:
        one = self._session(session)
        one.asked += 1
        return Ticket(session, one.asked, (self.changes, one.changes), self.state(session), self.now + timedelta(seconds=self.within))

    def _still(self, ticket: Ticket) -> _Session:
        one = self._session(ticket.session)
        if (self.changes, one.changes) != ticket.changes or self.state(ticket.session) != ticket.state or ticket.number <= one.told:
            raise Withheld("changed")
        if self.now > ticket.ends:
            raise Withheld("timeout")
        return one

    def finish(self, ticket: Ticket, ranked: Mapping[str, Any], locale: str, answer: str = "pick", *, seed: int = 0) -> dict[str, Any]:
        """Checked before and after the writing. What was taken back in between is not told, even if the sentences are ready."""
        quiet = self._still(ticket).quiet
        said = self._render(ticket.state, ranked, locale, answer, seed=seed, quiet=quiet)
        one = self._still(ticket)
        one.told, one.shown = ticket.number, said["order"]
        return said

    def _render(self, state: Mapping[str, Any], ranked: Mapping[str, Any], locale: str, answer: str, **how: Any) -> dict[str, Any]:
        return advisor.render(state, ranked, locale, answer, **how)

    def ask(self, session: str, locale: str, answer: str = "pick", *, seed: int = 0) -> dict[str, Any]:
        """Always with a list that is made now. None is kept, so none can come back."""
        ticket = self.begin(session)
        work = self._pool.submit(self.rank, {**ticket.state, "liked": [*ticket.state["liked"]]})
        try:
            ranked = work.result(timeout=self.within)
        except TooLate:
            work.cancel()
            raise Withheld("timeout") from None
        except Exception:
            raise Withheld("unavailable") from None
        before = self._session(session).shown
        if answer in ("other", "why") and before is not None and isinstance(ranked, Mapping) and ranked.get("order") != before:
            # "The other one" was on a list that there is no more.
            said = self.finish(ticket, ranked, locale, seed=seed)
            return {**said, "reply": PREFACE["changed"][locale] + said["reply"]}
        return self.finish(ticket, ranked, locale, answer, seed=seed)

    def say(self, session: str, text: str, locale: str, *, seed: int = 0) -> dict[str, Any]:
        """One line of the script. Anything else is a KeyError, because nothing here reads language."""
        meant = SCRIPT[locale][text]
        try:
            if meant == "hush":
                self._session(session).quiet = True
            if meant != "slower":
                return self.ask(session, locale, meant, seed=seed)
            self.undo(session, "tonight")  # Only this. The taste, the limit and the likes stay as they are.
            said = self.ask(session, locale, seed=seed)
            return {**said, "reply": PREFACE["slower"][locale] + said["reply"]}
        except Withheld:
            return advisor.waiting(locale)
