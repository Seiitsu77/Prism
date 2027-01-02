"""A drill of its own beside 6C: words by somebody else, with all that has to go along with them. Everything is invented.

Text, author, revision, licence, note of changes and spoiler flag are one record. With one of them missing or different it
is no record that anybody has checked, and what was written from it goes when it goes. Permission is decided by the
prototype of phase 6A. Nothing here is part of what the trial of 6C hands on, and no real source or licence is meant.
"""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass, replace
from datetime import timedelta

import pytest

from tests.agent.evidence_permissions import Derived, Label, Request, State, add_grant, decide, digest, keep, present, receive, remember, revoke, sweep, usable
from tests.agent.synth_6a import CLAIMS, GRANTS, NOW, RECORDS, ask, check, consent, deliver, grant, label

SOURCE, FILM, NOTE = "synth-editorial", "b3", "开头的杂音后来派上用场。"
LATER = NOW + timedelta(hours=2)


@dataclass(frozen=True)
class Passage:
    text: str = "开场直播断了一秒，开头两次杂音后来都派上用场。"
    author: str = "虚构词条编者"
    revision: str = "r7"
    licence: str = "虚构许可 1.0"
    changes: str = "缩短过一句"  # "没有改动" is a note as well. None at all is not.
    spoiler: bool | None = False

    @property
    def whole(self) -> str:
        return json.dumps(asdict(self), ensure_ascii=False, sort_keys=True)

    @property
    def credit(self) -> str | None:
        parts = (self.author, self.revision, self.licence, self.changes)
        return " · ".join(parts) if all(one.strip() for one in parts) else None

    @property
    def label(self) -> Label:
        return label(self.whole, SOURCE, "entry/1", "matched", FILM, version=self.revision, field="plot", voice="reference", credit=self.credit, spoiler=self.spoiler)


GOOD = Passage()


def allowed(until=LATER, version="r7", number="6c01") -> tuple:
    return (grant("terms", number, SOURCE, {"display", "explain"}, "plot", version, needs_credit=True),
            grant("approval", number, SOURCE, {"display", "explain"}, "plot", version, until=until))


def world(passage=GOOD, *grants, noted=True) -> State:
    state = State(likes=frozenset({"f2"}))
    for one in grants or allowed():
        state = add_grant(state, one)
    state, _ = deliver(state, passage.label)
    return note(state, passage) if noted else state


def note(state, passage=GOOD, at=NOW) -> State:
    """A sentence of our own, written from the passage. ValueError if that is not permitted."""
    return keep(state, Derived("summary", FILM, NOTE, (decide(state, passage.label, Request("explain", at)),)))


def shown(state, passage=GOOD, at=NOW):
    """The words, whose they are and whether they are folded, or the reasons why there is nothing to show."""
    decision, made = present(state, passage.label, passage.whole, Request("display", at))
    return (passage.text, made.credit, made.folded) if made else decision.reasons


def notes(state, at=NOW):
    """Our own sentences as they may be shown now. Each keeps the credit and the flag of what it was written from."""
    return [(one.value, [(rest.label.credit, rest.label.spoiler is not False) for rest in one.rests_on]) for one in usable(state, Request("display", at), "summary")]


def test_all_of_it_together():
    credit = "虚构词条编者 · r7 · 虚构许可 1.0 · 缩短过一句"
    assert shown(world()) == (GOOD.text, credit, False) and notes(world()) == [(NOTE, [(credit, False)])]
    assert "http" not in GOOD.whole and not decide(world(), GOOD.label, Request("rank", NOW)).allowed  # Shown is not ranked by.


@pytest.mark.parametrize("name", ["author", "licence", "changes"])
@pytest.mark.parametrize("blank", ["", "  "])
def test_without_a_part_of_the_credit(name, blank):
    """Even if somebody has checked it like that: it is known to be incomplete."""
    passage = replace(GOOD, **{name: blank})
    state = world(passage, noted=False)
    assert shown(state, passage) == ("credit:missing",)
    with pytest.raises(ValueError):
        note(state, passage)


def test_without_a_revision():
    with pytest.raises(ValueError):
        replace(GOOD, revision="").label


CHANGED = {"text": "结局其实是另一回事。", "author": "另一位编者", "licence": "虚构许可 2.0", "changes": "没有改动", "spoiler": True}


@pytest.mark.parametrize("name", CHANGED)
def test_one_part_is_different(name):
    """Under the same revision. Nobody can tell which of the two is right, so neither is used, and the note goes as well."""
    passage = replace(GOOD, **{name: CHANGED[name]})
    assert passage.label.seal != GOOD.label.seal
    state, became = receive(world(), passage.label)
    assert became == "content_changed" and shown(state, passage) == shown(state) == ("record:content_changed",)
    assert state.derived == () and notes(state) == []


def test_the_words_are_those_that_were_checked():
    decision, made = present(world(), GOOD.label, replace(GOOD, text=CHANGED["text"]).whole, Request("display", NOW))
    assert made is None and decision.reasons == ("record:content_changed",)


@pytest.mark.parametrize("spoiler", [True, None])
def test_what_may_give_something_away_is_folded(spoiler):
    """That nobody has said is no promise. The note is folded with it."""
    passage = replace(GOOD, spoiler=spoiler)
    state = world(passage)
    assert shown(state, passage)[2] is True and [folded for _, rests in notes(state) for _, folded in rests] == [True]


def test_the_permission_runs_out():
    state = world()
    assert shown(state, at=LATER - timedelta(seconds=1))[0] == GOOD.text and notes(state, LATER - timedelta(seconds=1))
    assert shown(state, at=LATER) == ("approval:expired",) and notes(state, LATER) == []
    assert state.derived and sweep(state, LATER).derived == ()  # And then it is not kept either.
    with pytest.raises(ValueError):
        note(state, at=LATER)


@pytest.mark.parametrize("target", ["terms-6c01", "approval-6c01", GOOD.label.reference, check(GOOD.label).check_id])
def test_it_is_withdrawn(target):
    """Whichever of them it is. The same event again changes nothing, and a later permission does not bring the note back."""
    old = world()
    state = revoke(old, "event-1", target, NOW)
    assert state.derived == () and notes(state) == [] and isinstance(shown(state)[0], str) and shown(state) != shown(old)
    assert revoke(state, "event-1", target, NOW) == state
    with pytest.raises(ValueError):
        keep(state, old.derived[0])  # Nor can it be put back from a copy.
    for one in allowed(number="6c02"):
        state = add_grant(state, one)
    assert state.derived == () and notes(state) == []


def test_a_new_revision():
    """It takes a permission of its own, and until there is one there is nothing. The old note does not get the new credit."""
    state, newer = world(), replace(GOOD, text="开场直播断了一秒。", revision="r8", changes="没有改动")
    assert receive(state, newer.label)[0].derived == state.derived  # Only a delivery, and nobody has checked it.
    state, _ = deliver(state, newer.label, rank=2)
    assert shown(state) == ("record:superseded",) and state.derived == () and shown(state, newer) == ("terms:version_not_covered", "approval:version_not_covered")
    for one in allowed(version="r8", number="6c03"):
        state = add_grant(state, one)
    assert shown(state, newer) == (newer.text, "虚构词条编者 · r8 · 虚构许可 1.0 · 没有改动", False) and notes(state) == []


def test_it_is_apart_from_what_the_viewer_said_and_liked():
    """Three permissions, and taking back one of them leaves the others alone."""
    said, yes = RECORDS["R9"], consent("6c04", RECORDS["R9"], CLAIMS["R9"][0])
    state = world()
    for one in (yes, next(one for one in GRANTS if (one.kind, one.source) == ("approval", "user"))):
        state = add_grant(state, one)
    state, _ = deliver(state, said)
    state, _ = remember(state, said, CLAIMS["R9"][:1], ask("personalize"))

    def left(state):
        return bool(usable(state, ask("personalize"), "preference")), bool(notes(state)), state.likes
    assert left(state) == (True, True, {"f2"})
    assert left(revoke(state, "event-1", "approval-6c01", NOW)) == (True, False, {"f2"})
    assert left(revoke(state, "event-2", yes.grant_id, NOW)) == (False, True, {"f2"})
    assert left(replace(state, likes=frozenset())) == (True, True, frozenset())


def test_a_log_gets_none_of_it():
    for state in (world(), revoke(world(), "event-1", "terms-6c01", NOW)):
        decision = decide(state, GOOD.label, Request("display", NOW))
        for text in (json.dumps(decision.audit(), ensure_ascii=False), repr(GOOD.label), repr(state)):
            assert not any(part in text for part in (GOOD.text, GOOD.author, GOOD.licence, GOOD.changes, NOTE, digest(GOOD.whole)))
