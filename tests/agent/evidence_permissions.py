"""A proposal, tried out on invented records only: may this be used for that, by whom and until when?

docs/agent/phase6a-permissions.md explains it. Nothing in app/ knows about it, and it stores, sends and logs nothing.

Three things have to come together, and none of them stands in for another: what the terms of the source allow, what the
project has approved, and what somebody has agreed to about their own words. Which film a record is about is a question
apart. Its answer is given here and never worked out.

A delivery cannot vouch for itself. Its text, film, credit and all the rest only count once a Check from outside says the
same, and only a Check knows which version is the newer one. What arrives first has no say in anything.

`decide` gets a Label and not the text. So whatever a review says, it cannot have a say in what may be done with it.
All functions are pure: they return a new State and leave the old one as it is.
"""
from __future__ import annotations

import hmac
import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field, fields, replace
from datetime import datetime
from hashlib import sha256
from secrets import token_bytes
from typing import Any

from app.catalog.model_use import PROVIDERS
from app.catalog.permissions import USES
from app.catalog.records import not_cleared, research_only

# What app/catalog knows already, and what it has no word for yet. Allowing one never allows another.
NEW_USES = ("aggregate", "rank", "explain", "personalize")
ALL_USES = (*USES, *PROVIDERS.values(), *NEW_USES)
SHOWN = ("display", "explain", "redistribute")  # Where a credit has to be seen.

MATCHED = "matched"
MATCHES = (MATCHED, "ambiguous", "conflict", "unmatched", "not_a_film")
VOICES = ("viewer", "self", "reference", "product")
FIELDS = ("review", "statement", "plot", "facts", "title")
# Whatever is permitted: an encyclopedia is no viewer, and what a viewer thinks is not what this user likes.
SPEAKS = {"aggregate": "viewer", "personalize": "self"}
VERSION = r"[A-Za-z0-9._-]{1,64}"
OWN = "user"  # The source of what somebody told Prism directly. No third party has terms for it.

OF_A_PERSON = ("preference", "tonight")  # What is made of somebody's own words.

# The only things that may be taken from a text. Taking them is somebody else's task, and here they are given.
ASPECTS = ("opening_pace", "slow_burn", "payoff")


# A server would keep it with its other secrets. Without a key, anybody with a log could try out accounts and short texts.
_KEY = token_bytes(32)


def _hash(*parts: str) -> str:
    return hmac.new(_KEY, "\x1f".join(parts).encode(), sha256).hexdigest()


def digest(text: str) -> str:
    return sha256(text.encode()).hexdigest()


def _one_of(value: str, known: Sequence[str], name: str) -> None:
    if value not in known:
        raise ValueError(f"unknown {name}")  # Never the value: it may come from the text.


@dataclass(frozen=True)
class Label:
    """What is known about a record without reading it. What logs must not have is left out when it is printed."""

    source: str
    version: str
    field: str
    voice: str  # Whose view it is.
    match: str
    key: str = field(repr=False)  # At the source. It can hold the name of an account.
    digest: str = field(repr=False)
    items: tuple[str, ...] = field(default=(), repr=False)  # The film, or those that it may be.
    credit: str | None = field(default=None, repr=False)
    spoiler: bool | None = None  # None if nobody has said.
    owner: str | None = field(default=None, repr=False)  # The user whose own words these are, for the voice "self".

    def __post_init__(self) -> None:
        if not (re.fullmatch(r"[a-z0-9_-]{1,64}", self.source) and re.fullmatch(VERSION, self.version)):
            raise ValueError("a source or version that is not written as one")
        _one_of(self.field, FIELDS, "field")
        _one_of(self.voice, VOICES, "voice")
        _one_of(self.match, MATCHES, "match")
        if self.match == MATCHED and len(self.items) != 1:
            raise ValueError("a match names one film")

    @property
    def reference(self) -> str:
        """The same for all versions. It leads back to the record, but only for those who have it and the key."""
        return f"record-{_hash(self.source, self.field, self.key)[:16]}"

    @property
    def seal(self) -> str:
        """Stands for all that is said here, from the text to the film and the credit. With anything else it is another one."""
        return _hash(*(repr(getattr(self, one.name)) for one in fields(self)))


@dataclass(frozen=True)
class Check:
    """That a record says exactly this in this version, as a snapshot or a review has it, and not the delivery itself."""

    check_id: str
    reference: str
    version: str
    seal: str = field(repr=False)
    rank: int | None  # Where the version stands among the others at the source, the newest highest. None if nobody knows.
    basis: str = field(repr=False)  # Where it can be looked up.

    def __post_init__(self) -> None:
        if not (re.fullmatch(r"check-[0-9a-f]{4,32}", self.check_id) and re.fullmatch(VERSION, self.version)):
            raise ValueError("a check is named by a number, and its version is written as one")
        if not self.basis.strip():
            raise ValueError("a check without a basis")


@dataclass(frozen=True)
class Grant:
    """One of the three: `terms` of the source, `approval` of the project, `consent` of the person. Never changed, only revoked."""

    kind: str
    grant_id: str
    source: str
    version: str  # Exactly this one. What was decided for one version holds for no other.
    fields: frozenset[str]
    uses: frozenset[str]
    basis: str = field(repr=False)  # Where it can be checked.
    until: datetime | None = None  # From then on it no longer holds.
    user: str | None = field(default=None, repr=False)
    session: str | None = field(default=None, repr=False)
    needs_credit: bool = False
    # For a consent: the one content of the one record that it is about, and what of it was confirmed. Nothing else is.
    seal: str | None = field(default=None, repr=False)
    claims: frozenset[Claim] = field(default=frozenset(), repr=False)

    def __post_init__(self) -> None:
        _one_of(self.kind, ("terms", "approval", "consent"), "kind of grant")
        if not re.fullmatch(rf"{self.kind}-[0-9a-f]{{4,32}}", self.grant_id):
            raise ValueError("a grant is named by its kind and a number")
        if not (self.uses <= set(ALL_USES) and self.fields <= set(FIELDS)):
            raise ValueError("a grant for something unknown")
        if not self.basis.strip():
            raise ValueError("a grant without a basis")
        if self.until is not None and self.until.tzinfo is None:
            raise ValueError("a time without its zone")
        if self.kind == "consent" and (None in (self.user, self.session, self.until, self.seal) or not self.claims):
            raise ValueError("a consent says whose it is, to what exactly, for which session and until when")
        if self.kind != "consent" and (self.seal is not None or self.claims):
            raise ValueError("only a consent is about what somebody said")


@dataclass(frozen=True)
class Request:
    use: str = field(repr=False)
    at: datetime
    user: str | None = field(default=None, repr=False)
    session: str | None = field(default=None, repr=False)
    claim: Claim | None = field(default=None, repr=False)  # Which of the things that somebody said. None asks for any of them.


@dataclass(frozen=True)
class Decision:
    label: Label
    use: str
    reasons: tuple[str, ...]  # All that speaks against it. "identity:" is about the film, the rest about permission.
    refs: tuple[str, ...]  # The record, its check, and the grants that it rests on or that came closest.
    claim: Claim | None = field(default=None, repr=False)

    @property
    def allowed(self) -> bool:
        return not self.reasons

    def audit(self) -> dict[str, Any]:
        """All that a log may have."""
        return {"use": self.use, "allowed": self.allowed, "reasons": list(self.reasons), "source": self.label.source,
                "version": self.label.version, "refs": list(self.refs)}


@dataclass(frozen=True)
class Claim:
    """What somebody said about one aspect, without their words."""

    aspect: str
    liked: bool
    tonight: bool = False  # Only for now, and no taste.

    def __post_init__(self) -> None:
        _one_of(self.aspect, ASPECTS, "aspect")


@dataclass(frozen=True)
class Opinions:
    """How many reviews mention what. Two of them may be by one person, and nothing here tells whether they are.

    A count says nothing about viewers in general, and nothing about this user.
    """

    reviews: int
    mentions: Mapping[Claim, int]


@dataclass(frozen=True)
class Derived:
    """Something made from records: `cache`, `summary`, `preference`, `tonight` or `fact`. It never holds their text.

    Its name is the aspect that a person spoke of, or begins with the film, as in "F1:minutes".
    """

    kind: str
    name: str = field(repr=False)
    value: Any = field(repr=False)
    rests_on: tuple[Decision, ...]


@dataclass(frozen=True)
class State:
    """What a server would keep, invented and in memory."""

    grants: tuple[Grant, ...] = ()
    checks: tuple[Check, ...] = ()
    # By reference: version, digest and seal of all that was ever delivered. It only grows, and its order means nothing.
    # Not printed, since a short text can be guessed from its digest.
    seen: Mapping[str, tuple[tuple[str, str, str], ...]] = field(default_factory=dict, repr=False)
    revoked: frozenset[str] = frozenset()  # Grants, checks and records. It only grows.
    events: Mapping[str, str] = field(default_factory=dict, repr=False)
    derived: tuple[Derived, ...] = ()
    likes: frozenset[str] = field(default=frozenset(), repr=False)  # The user's own, from before. Nothing here writes them.


# --- What comes in -------------------------------------------------------------------------------------------------

def receive(state: State, label: Label) -> tuple[State, str]:
    """Notes a delivery and says what has become of it. It makes nothing current: that takes a check.

    What it can do is end something. Once two contents have come under one version, neither of them is used again.
    """
    there = state.seen.get(label.reference, ())
    arrived = (label.version, label.digest, label.seal)
    known = arrived in there
    if not known:
        state = sweep(replace(state, seen={**state.seen, label.reference: (*there, arrived)}))
    problem, _ = _delivery(state, label)
    if problem:
        return state, problem.removeprefix("record:")
    return state, "duplicate" if known else "replaced" if any(version != label.version for version, *_ in there) else "new"


def add_check(state: State, new: Check) -> State:
    """A check is never changed. To correct one, revoke it and add another, and all that was made with the old one is gone."""
    if any(one.check_id == new.check_id for one in state.checks):
        if new in state.checks:
            return state
        raise ValueError("a check is never changed, so this has to be another one")
    return sweep(replace(state, checks=(*state.checks, new)))  # It may be the check of a newer version.


def add_grant(state: State, new: Grant) -> State:
    if any(one.grant_id == new.grant_id for one in state.grants):
        if new in state.grants:
            return state
        raise ValueError("a grant is never changed, so this has to be another one")
    return replace(state, grants=(*state.grants, new))


# --- The decision --------------------------------------------------------------------------------------------------

def needed(label: Label) -> tuple[str, ...]:
    """Which of the three it takes. Somebody's own words from another site take all of them."""
    return (*(() if label.source == OWN else ("terms",)), *(("consent",) if label.voice == "self" else ()), "approval")


def decide(state: State, label: Label, request: Request) -> Decision:
    """Whether it may be used in this way now. Asked anew each time: an earlier answer is no ticket."""
    use = request.use if request.use in ALL_USES else "unknown"
    refs, reasons = [label.reference], []
    if label.match != MATCHED:
        reasons.append(f"identity:{label.match}")
    if use == "unknown":
        return Decision(label, use, (*reasons, "use:unknown"), tuple(refs))
    if research_only({"source": label.source}, None) or not_cleared({"source": label.source}):
        reasons.append("source:barred")
    if SPEAKS.get(use, label.voice) != label.voice:
        reasons.append("voice:not_theirs")
    problem, check = _delivery(state, label)
    refs += [check.check_id] if check else []
    reasons += [problem] if problem else []
    credit = False
    for kind in needed(label):
        problem, grant = _standing(state, kind, label, request)
        refs += [grant.grant_id] if grant else []
        if problem:
            reasons.append(f"{kind}:{problem}")
        else:
            credit = credit or grant.needs_credit
    if credit and use in SHOWN and not (label.credit or "").strip():
        reasons.append("credit:missing")
    return Decision(label, use, tuple(reasons), tuple(refs), request.claim)


def _delivery(state: State, label: Label) -> tuple[str | None, Check | None]:
    """Whether this is what is there now, just as it was checked, or what is wrong with it."""
    there = state.seen.get(label.reference, ())
    checks = [one for one in state.checks
              if (one.reference, one.version) == (label.reference, label.version) and one.check_id not in state.revoked]
    check = next((one for one in checks if one.seal == label.seal), None)
    if label.reference in state.revoked:
        problem = "withdrawn"
    elif {text for version, text, _ in there if version == label.version} - {label.digest}:
        problem = "content_changed"  # One version cannot say two things, and nobody can tell here which of them is true.
    elif (label.version, label.digest, label.seal) not in there:
        problem = "not_received"
    elif check is None:
        problem = "not_as_checked" if checks else "unchecked"
    elif any(one.seal != label.seal for one in checks):
        problem = "checks_disagree"
    else:
        problem = _order(state, label)
    return f"record:{problem}" if problem else None, check


def _order(state: State, label: Label) -> str | None:
    """What speaks against this version being the current one. A version counts from its check on, delivered or not."""
    versions = {one.version for one in state.checks if one.reference == label.reference}
    mine = _rank(state, label.reference, label.version)
    others = [_rank(state, label.reference, version) for version in versions - {label.version}]
    if mine is not None and any(other is not None and other > mine for other in others):
        return "superseded"
    return "order_unknown" if others and (mine is None or None in others or mine in others) else None


def _rank(state: State, reference: str, version: str) -> int | None:
    """Without a check that holds, a revoked one still tells that there is such a version. So no older one comes back."""
    checks = [one for one in state.checks if (one.reference, one.version) == (reference, version)]
    ranks = {one.rank for one in [c for c in checks if c.check_id not in state.revoked] or checks}
    return ranks.pop() if len(ranks) == 1 else None


def _standing(state: State, kind: str, label: Label, request: Request) -> tuple[str | None, Grant | None]:
    """The grant of this kind that allows it, or what is wrong with the one that comes closest."""
    closest: tuple[int, str, Grant | None] = (-1, "missing", None)
    for one in state.grants:
        if (one.kind, one.source) != (kind, label.source):
            continue
        if kind == "consent" and (one.seal, one.user) != (label.seal, label.owner):
            continue  # It is about something else, or from somebody who did not say this.
        checks = (("version_not_covered", one.version == label.version), ("field_not_covered", label.field in one.fields),
                  ("use_not_covered", request.use in one.uses),
                  ("not_confirmed", kind != "consent" or request.claim is None or request.claim in one.claims),
                  ("other_user", one.user in (None, request.user)), ("other_session", one.session in (None, request.session)),
                  ("revoked", one.grant_id not in state.revoked), ("expired", not _over(one, request.at)))
        failed = next((n for n, (_, fine) in enumerate(checks) if not fine), None)
        if failed is None:
            return None, one
        if failed > closest[0]:
            closest = failed, checks[failed][0], one
    return closest[1:]


def _over(grant: Grant, at: datetime) -> bool:
    return grant.until is not None and at >= grant.until


def trace(state: State, decision: Decision) -> dict[str, str]:
    """Where each check and each grant that a decision names can be looked up."""
    known = {**{one.check_id: one.basis for one in state.checks}, **{one.grant_id: one.basis for one in state.grants}}
    return {ref: known[ref] for ref in decision.refs if ref in known}


# --- What is made of it --------------------------------------------------------------------------------------------

@dataclass(frozen=True)
class Shown:
    """The words together with whose they are and which film they are about, so that nobody can show one without the others."""

    text: str = field(repr=False)
    credit: str | None = field(repr=False)
    folded: bool
    item: str = field(repr=False)


def present(state: State, label: Label, text: str, request: Request) -> tuple[Decision, Shown | None]:
    """The text for the screen. It is folded unless somebody has said that it gives nothing away."""
    decision = decide(state, label, replace(request, use="display"))
    if digest(text) != label.digest:
        decision = replace(decision, reasons=(*decision.reasons, "record:content_changed"))
    return decision, Shown(text, label.credit, label.spoiler is not False, label.items[0]) if decision.allowed else None


def aggregate(state: State, delivered: Iterable[tuple[Label, Sequence[Claim]]], request: Request) -> State:
    """What reviews mention, by film. A record counts once, however often it was delivered."""
    films: dict[str, dict[str, tuple[Decision, Sequence[Claim]]]] = {}
    for label, claims in delivered:
        decision = decide(state, label, replace(request, use="aggregate"))
        if decision.allowed:
            films.setdefault(label.items[0], {}).setdefault(label.reference, (decision, claims))
    for item, counted in films.items():
        mentions: dict[Claim, int] = {}
        for _, claims in counted.values():
            for claim in dict.fromkeys(claims):
                mentions[claim] = mentions.get(claim, 0) + 1
        state = keep(state, Derived("summary", item, Opinions(len(counted), mentions), tuple(decision for decision, _ in counted.values())))
    return state


def remember(state: State, label: Label, claims: Sequence[Claim], request: Request) -> tuple[State, tuple[Decision, ...]]:
    """Keeps what somebody confirmed about themselves, with one answer for each claim.

    `claims` is what a reading of the text proposes, and it widens nothing: what the consent does not name is left out.
    A wish for tonight is kept apart from a taste, and neither is a like.
    """
    decisions = tuple(decide(state, label, replace(request, use="personalize", claim=claim)) for claim in dict.fromkeys(claims))
    for decision in decisions:
        if decision.allowed:
            said = decision.claim
            state = keep(state, Derived("tonight" if said.tonight else "preference", said.aspect, said.liked, (decision,)))
    return state, decisions


def keep(state: State, made: Derived) -> State:
    """Nothing is kept on the strength of an answer from before a revocation, or of one that was about something else."""
    holds = tuple(one for one in made.rests_on if one.allowed and not _void(state, one))
    if len(holds) != len(made.rests_on) or not _enough(made, holds):
        raise ValueError("it rests on something that is not allowed")
    return replace(state, derived=(*(d for d in state.derived if _place(d) != _place(made)), made))


def _place(made: Derived) -> tuple:
    """A new summary takes the place of the old one. What two people said, or one of them twice, stands side by side."""
    return made.kind, made.name, tuple(one.refs for one in made.rests_on) if made.kind in OF_A_PERSON else None


def usable(state: State, request: Request, *kinds: str) -> tuple[Derived, ...]:
    """What may be used now, in this way and by this user. A summary for analysis is no material for explanations."""
    found = []
    for made in state.derived:
        holds = tuple(one for one in made.rests_on
                      if all(decide(state, one.label, replace(request, use=use, claim=one.claim)).allowed for use in (one.use, request.use)))
        if made.kind in kinds and _enough(made, holds):
            found.append(replace(made, rests_on=holds))
    return tuple(found)


# --- Taking it back -----------------------------------------------------------------------------------------------

def revoke(state: State, event_id: str, target: str, at: datetime) -> State:
    """Ends a grant or a check or withdraws a record, with everything that was made of it. The same event again changes nothing.

    What is revoked need not be known yet. If it arrives later, it is dead on arrival.
    """
    if event_id in state.events:
        if state.events[event_id] != target:
            raise ValueError("this event was about something else")
        return state
    return sweep(replace(state, revoked=state.revoked | {target}, events={**state.events, event_id: target}), at)


def sweep(state: State, at: datetime | None = None) -> State:
    """Removes what has lost its ground. A fact stays as long as one of its sources does."""
    left = []
    for made in state.derived:
        holds = tuple(one for one in made.rests_on if not _void(state, one, at))
        if _enough(made, holds):
            left.append(replace(made, rests_on=holds))
    return replace(state, derived=tuple(left))


def _enough(made: Derived, holds: tuple[Decision, ...]) -> bool:
    """Facts are the same in each source. Anything else was made of all of them, and has to be made again."""
    return bool(holds) and all(_fits(made, one) for one in holds) and (made.kind == "fact" or len(holds) == len(made.rests_on))


def _fits(made: Derived, one: Decision) -> bool:
    """Whether it is what the decision was about: this very claim of a person, or something about this film."""
    if made.kind in OF_A_PERSON:
        return one.use == "personalize" and one.claim is not None and (
            (one.claim.aspect, one.claim.liked, one.claim.tonight) == (made.name, made.value, made.kind == "tonight"))
    return (made.name.partition(":")[0],) == one.label.items


def _void(state: State, decision: Decision, at: datetime | None = None) -> bool:
    return (_delivery(state, decision.label)[0] is not None or not state.revoked.isdisjoint(decision.refs)
            or at is not None and any(one.grant_id in decision.refs and _over(one, at) for one in state.grants))
