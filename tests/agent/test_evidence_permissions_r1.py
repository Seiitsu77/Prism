"""Counterexamples from the second look at the proposal. They stand beside prism-6a-synth-v1 and count for none of its ten cases.

C1 to C5 are the cases that all teams share. The tests named `as_found` failed on the proposal as it was at b3a061a.
"""
import logging
from dataclasses import fields, replace
from datetime import timedelta
from hashlib import sha256
from itertools import permutations

import pytest

from tests.agent.evidence_permissions import (
    Claim,
    Derived,
    Label,
    Opinions,
    add_check,
    add_grant,
    aggregate,
    decide,
    digest,
    keep,
    present,
    receive,
    remember,
    revoke,
    usable,
)
from tests.agent.synth_6a import CLAIMS, CREDIT, EVENING, GRANTS, NOW, RECORDS, RUN, TEXTS, USER, ask, check, consent, deliver, grant, world

R = RECORDS
PAYOFF, TONIGHT = CLAIMS["R9"]
OTHERS = [one for number, one in R.items() if number not in ("R1", "R2")]
USE = {"R1": "aggregate", "R9": "personalize", "R10": "display"}


def why(state, record, use, **changes):
    return decide(state, record, ask(use, **changes)).reasons


def told(state, *records):
    return aggregate(state, [(one, CLAIMS["R1"]) for one in records], ask("aggregate"))


def summary(state):
    return {d.name: d.value for d in usable(state, ask("aggregate"), "summary")}


def tastes(state, **changes):
    return [(d.kind, d.name, d.value) for d in usable(state, ask("personalize", **changes), "preference", "tonight")]


# --- As they were found --------------------------------------------------------------------------------------------

def test_c1_as_found_two_contents_of_one_version_leave_none():
    state = aggregate(world(), [(R["R1"], CLAIMS["R1"])], ask("aggregate"))
    state, _ = receive(state, swapped := replace(R["R1"], digest=digest("整部都很快")))
    assert not decide(state, R["R1"], ask("aggregate")).allowed and not decide(state, swapped, ask("aggregate")).allowed
    assert usable(state, ask("aggregate"), "summary") == ()


def test_c1_as_found_what_was_remembered_goes_too():
    state = remember(world(), R["R9"], CLAIMS["R9"], ask("personalize"))[0]
    state, _ = receive(state, replace(R["R9"], digest=digest("其实不喜欢")))
    assert usable(state, ask("personalize"), "preference", "tonight") == ()


def test_c1_as_found_arrival_makes_no_version_the_current_one():
    leave = [grant(kind, f"00{n}{n}", "synth-community", {"aggregate"}, version=f"v{n}") for n in (2, 3) for kind in ("terms", "approval")]
    state = world(*leave)
    for version in ("v3", "v2"):
        state, _ = receive(state, late := replace(R["R1"], version=version, digest=digest(version)))
        assert not decide(state, late, ask("aggregate")).allowed


@pytest.mark.parametrize("change", [{"digest": digest("前半段很快，伏笔也没回收")}, {"items": ("F5",)}])
def test_c2_as_found_a_rewritten_record_inherits_nothing(change):
    state = world(records=[one for number, one in R.items() if number not in ("R1", "R2")])
    state, _ = receive(state, changed := replace(R["R1"], **change))
    assert not decide(state, changed, ask("aggregate")).allowed


def test_c3_as_found_another_review_has_no_consent():
    other = replace(R["R9"], key="said/10", digest=digest("喜欢伏笔回收，也喜欢慢热"))
    state, _ = receive(world(), other)
    assert not decide(state, other, ask("personalize")).allowed


@pytest.mark.parametrize("change", [{"items": ("F5",)}, {"credit": "另一家资料馆"}, {"spoiler": False}])
def test_c4_as_found_the_same_words_with_other_details_are_not_shown(change):
    changed = replace(R["R10"], **change)
    for state in (world(), receive(world(), changed)[0]):
        decision, shown = present(state, changed, TEXTS["R10"], ask("display"))
        assert not decision.allowed and shown is None


def test_as_found_nobody_can_guess_an_account_from_the_audit():
    guess = sha256("\x1f".join(("synth-community", "review", "post/ada/1")).encode()).hexdigest()
    assert guess[:12] not in str(decide(world(), R["R1"], ask("aggregate")).audit())


# --- C1: two contents under one version ----------------------------------------------------------------------------

def rewritten(number):
    return replace(R[number], digest=digest("同一编号下的另一段话"))


@pytest.mark.parametrize("number", USE)
@pytest.mark.parametrize("order", sorted({"".join(one) for one in permutations("AABB")}))
def test_c1_no_order_of_arrival_brings_one_of_them_back(number, order):
    pair = {"A": R[number], "B": rewritten(number)}
    state = world(records=[one for one in R.values() if one.reference != R[number].reference])
    state = add_check(state, check(R[number]))  # Even though the snapshot has one of them.
    for n, one in enumerate(order, 1):
        state, news = receive(state, pair[one])
        if len(set(order[:n])) == 2:
            assert news == "content_changed"
            assert {why(state, record, USE[number])[0] for record in pair.values()} == {"record:content_changed"}
    assert told(state, *pair.values()).derived == () or number != "R1"


def test_c1_everything_that_was_made_of_it_goes_and_the_rest_stays():
    other = replace(R["R1"], key="post/bo/2", items=("F3",))
    state = deliver(world(), other)[0]
    state = remember(told(state, R["R1"], other), R["R9"], CLAIMS["R9"], ask("personalize"))[0]
    state = before = keep(state, Derived("cache", "F1:plot", "ready to be shown", (decide(state, R["R10"], ask("display")),)))
    for number, left in (("R1", {"F3", "F1:plot", "payoff", "slow_burn"}), ("R10", {"F3", "payoff", "slow_burn"}), ("R9", {"F3"})):
        state, _ = receive(state, rewritten(number))
        assert {d.name for d in state.derived} == left
        old = replace(state, derived=before.derived)  # Put back from before, by a restore or a slow writer.
        found = {d.name for use, kind in (("aggregate", "summary"), ("display", "cache")) for d in usable(old, ask(use), kind)}
        assert found | {name for _, name, _ in tastes(old)} == left
    assert (state.likes, state.grants) == (before.likes, before.grants)
    with pytest.raises(ValueError, match="not allowed"):
        keep(state, before.derived[-1])
    assert summary(told(state, R["R1"], rewritten("R1"), other)) == {"F3": Opinions(1, {claim: 1 for claim in CLAIMS["R1"]})}


def test_c1_only_a_checked_newer_version_can_follow():
    state = world(*(grant(kind, "0022", "synth-community", {"aggregate"}, version="v2") for kind in ("terms", "approval")))
    state, _ = receive(state, rewritten("R1"))
    state, news = deliver(state, newer := replace(R["R1"], version="v2", digest=digest("整部都很快")), rank=2)
    assert news == "replaced" and why(state, newer, "aggregate") == ()
    for record in (R["R1"], rewritten("R1")):
        assert receive(state, record) == (state, "content_changed")


# --- C1: which version is the current one --------------------------------------------------------------------------

def version(n):
    return R["R1"] if n == 1 else replace(R["R1"], version=f"v{n}", digest=digest(f"第 {n} 版"))


def versions(*ns):
    """A world where each of these versions may be used, if it is the current one."""
    return world(*(grant(kind, f"00{n}{n}", "synth-community", {"aggregate"}, version=f"v{n}")
                   for n in ns if n != 1 for kind in ("terms", "approval")), records=OTHERS)


def current(state, *ns):
    return [n for n in ns if why(state, version(n), "aggregate") == ()]


def test_a_late_version_does_not_come_back():
    state, _ = deliver(versions(1, 2, 3), version(1), 1)
    state = told(state, version(1))
    assert current(state, 1, 2, 3) == [1]
    state, news = deliver(state, version(3), 3)
    assert news == "replaced" and current(state, 1, 2, 3) == [3] and summary(state) == {}
    state = told(state, version(3))
    state, news = deliver(state, version(2), 2)
    assert news == "superseded" and current(state, 1, 2, 3) == [3] and summary(state)["F1"].reviews == 1
    assert why(state, version(2), "aggregate") == why(state, version(1), "aggregate") == ("record:superseded",)


@pytest.mark.parametrize("order", list(permutations((1, 2, 3))), ids=str)
def test_the_order_of_arrival_does_not_decide_which_is_current(order):
    state = versions(1, 2, 3)
    for n in order:
        state, _ = deliver(state, version(n), n)
    assert current(state, 1, 2, 3) == [3]


@pytest.mark.parametrize("ranks", [(None, None), (1, None), (None, 3), (3, 3)])
def test_without_a_known_order_neither_is_current(ranks):
    state = told(deliver(versions(1, 3), version(1), ranks[0])[0], version(1))
    assert current(state, 1, 3) == [1]  # Alone it needs no order.
    state, news = deliver(state, version(3), ranks[1])
    assert news == "order_unknown" and current(state, 1, 3) == [] and state.derived == ()


def test_a_version_that_nobody_has_checked_replaces_nothing():
    state = told(deliver(versions(1, 3), version(1))[0], version(1))
    state, news = receive(state, version(3))
    assert news == "unchecked" and current(state, 1, 3) == [1] and summary(state)["F1"].reviews == 1


@pytest.mark.parametrize("lose", ["not delivered", "changed", "check revoked"])
def test_an_older_version_does_not_step_in_for_a_newer_one(lose):
    state = told(deliver(versions(1, 3), version(1))[0], version(1))
    state = add_check(state, newest := check(version(3), 3))
    assert state.derived == ()  # The snapshot knows it, so there is nothing to wait for.
    if lose != "not delivered":
        state, _ = receive(state, version(3))
        assert current(state, 1, 3) == [3]
    if lose == "changed":
        state, _ = receive(state, replace(version(3), digest=digest("又一段话")))
    if lose == "check revoked":
        state = revoke(state, "event-1", newest.check_id, NOW)
    assert current(state, 1, 3) == [] and why(state, version(1), "aggregate") == ("record:superseded",)


# --- C2: a rewritten record with the old grants --------------------------------------------------------------------

@pytest.mark.parametrize("change", [{"digest": digest("前半段很快，伏笔也没回收")}, {"items": ("F5",)}], ids=["text", "film"])
def test_c2_only_a_new_check_binds_it_again(change):
    """The film brings its year along. A label has none of its own, so a delivery has nowhere to claim one."""
    changed = replace(R["R1"], **change)
    state, news = receive(add_check(world(records=OTHERS), original := check(R["R1"])), changed)
    assert news == "not_as_checked" and told(state, changed).derived == ()
    assert why(receive(world(records=OTHERS), changed)[0], changed, "aggregate") == ("record:unchecked",)
    both = add_check(state, corrected := check(changed, number="0c0c"))
    assert why(both, changed, "aggregate") == ("record:checks_disagree",)
    state = revoke(both, "event-1", original.check_id, NOW)
    assert why(state, changed, "aggregate") == () and set(summary(told(state, changed))) == set(changed.items)
    assert corrected.check_id in decide(state, changed, ask("aggregate")).refs
    assert why(state, R["R1"], "aggregate") != ()


def test_c2_a_correction_ends_what_was_made_before_and_takes_no_consent_along():
    state = remember(world(), R["R9"], CLAIMS["R9"], ask("personalize"))[0]
    state = revoke(state, "event-1", check(R["R9"]).check_id, NOW)
    assert state.derived == () and why(state, R["R9"], "personalize") == ("record:unchecked",)
    state, news = receive(add_check(state, check(moved := replace(R["R9"], items=("F5",)), number="0c0c")), moved)
    assert news == "new" and why(state, moved, "personalize") == ("consent:missing",)


def test_a_check_has_a_ground_and_cannot_be_changed_afterwards():
    state = world()
    assert add_check(state, check(R["R1"])) is state
    with pytest.raises(ValueError, match="never changed"):
        add_check(state, replace(check(R["R1"]), rank=7))
    with pytest.raises(ValueError, match="without a basis"):
        replace(check(R["R1"]), basis=" ")


# --- C3: what exactly somebody has agreed to -----------------------------------------------------------------------

SECOND = replace(R["R9"], key="said/10", digest=digest("喜欢伏笔回收，也喜欢慢热"))
SLOW = Claim("slow_burn", True)


def test_c3_one_yes_is_for_one_thing_in_one_review():
    state = first = remember(deliver(world(), SECOND)[0], R["R9"], CLAIMS["R9"], ask("personalize"))[0]
    state, decisions = remember(state, SECOND, [PAYOFF, SLOW], ask("personalize"))
    assert [d.reasons for d in decisions] == [("consent:missing",)] * 2 and state == first
    state = add_grant(state, consent("0010", SECOND, PAYOFF))
    state, decisions = remember(state, SECOND, [PAYOFF, SLOW], ask("personalize"))
    assert [d.reasons for d in decisions] == [(), ("consent:not_confirmed",)]
    assert sorted(tastes(state)) == [("preference", "payoff", True)] * 2 + [("tonight", "slow_burn", False)]
    state = revoke(state, "event-1", "consent-0010", NOW)
    assert state.derived == first.derived and state.likes == {"F2"}
    assert why(state, SECOND, "personalize") == ("consent:revoked",) and why(state, R["R9"], "personalize") == ()


@pytest.mark.parametrize("confirmed, kept", [
    ([PAYOFF], [("preference", "payoff", True)]), ([TONIGHT], [("tonight", "slow_burn", False)]),
    ([PAYOFF, TONIGHT], [("preference", "payoff", True), ("tonight", "slow_burn", False)])])
def test_c3_only_what_was_confirmed_is_kept_whatever_the_caller_proposes(confirmed, kept):
    state = world()
    state = revoke(add_grant(state, consent("0010", R["R9"], *confirmed)), "event-0", "consent-0009", NOW)
    proposed = [Claim(aspect, liked, tonight) for aspect in ("payoff", "slow_burn", "opening_pace")
                for liked in (True, False) for tonight in (True, False)]
    state, decisions = remember(state, R["R9"], proposed, ask("personalize"))
    assert tastes(state) == kept and sum(d.allowed for d in decisions) == len(confirmed)
    assert tastes(state, at=NOW + timedelta(hours=4)) == tastes(state, user="viewer-two") == tastes(state, session="evening-2") == []
    state = revoke(state, "event-1", "consent-0010", NOW)
    assert state.derived == () and tastes(remember(state, R["R9"], proposed, ask("personalize"))[0]) == []


def test_c3_two_answers_can_be_taken_back_one_by_one():
    state = revoke(world(), "event-0", "consent-0009", NOW)
    for number, claim in (("0011", PAYOFF), ("0012", TONIGHT)):
        state = add_grant(state, consent(number, R["R9"], claim))
    state = remember(state, R["R9"], CLAIMS["R9"], ask("personalize"))[0]
    for number, left in (("0011", ("tonight", "slow_burn", False)), ("0012", ("preference", "payoff", True))):
        after = revoke(state, "event-1", f"consent-{number}", NOW)
        assert tastes(after) == tastes(replace(after, derived=state.derived)) == [left]


@pytest.mark.parametrize("late, reason", [
    (consent("0010", R["R9"], PAYOFF, until=NOW), "consent:expired"), (consent("0dea", R["R9"], PAYOFF), "consent:revoked"),
    (consent("0010", SECOND, PAYOFF), "consent:missing"), (consent("0010", R["R9"], PAYOFF, session="evening-0"), "consent:other_session")])
def test_c3_a_consent_that_comes_too_late_or_for_something_else_counts_for_nothing(late, reason):
    state = revoke(replace(world(), grants=tuple(one for one in GRANTS if one.kind != "consent")), "event-1", "consent-0dea", NOW)
    state, (decision,) = remember(add_grant(state, late), R["R9"], [PAYOFF], ask("personalize"))
    assert decision.reasons == (reason,) and state.derived == ()


def test_c3_a_consent_does_not_follow_the_words_into_a_new_version():
    state = world(grant("approval", "0022", "user", {"personalize"}, "statement", version="v2"))
    state = remember(state, R["R9"], CLAIMS["R9"], ask("personalize"))[0]
    state, _ = deliver(state, newer := replace(R["R9"], version="v2", digest=digest("喜欢伏笔回收")), rank=2)
    assert state.derived == () and why(state, newer, "personalize") == ("consent:missing",)
    state = add_grant(state, consent("0010", newer, PAYOFF))
    assert why(state, newer, "personalize") == () and why(state, R["R9"], "personalize") == ("record:superseded",)


def test_c3_two_people_do_not_touch_each_other():
    theirs = replace(SECOND, owner="viewer-two")
    state = add_grant(deliver(world(), theirs)[0], consent("0020", theirs, PAYOFF, user="viewer-two"))
    state = remember(state, R["R9"], CLAIMS["R9"], ask("personalize"))[0]
    state, (decision,) = remember(state, theirs, [PAYOFF], ask("personalize", user="viewer-two"))
    assert decision.allowed and len(tastes(state)) == 2 and tastes(state, user="viewer-two") == [("preference", "payoff", True)]
    assert why(state, theirs, "personalize") == ("consent:other_user",)
    state = revoke(state, "event-1", "consent-0020", NOW)
    assert len(tastes(state)) == 2 and tastes(state, user="viewer-two") == []


def test_c3_a_consent_names_what_it_is_about():
    for missing in ({"seal": None}, {"claims": frozenset()}, {"user": None}, {"session": None}, {"until": None}):
        with pytest.raises(ValueError, match="a consent says"):
            replace(GRANTS[2], **missing)


def test_c3_nobody_can_agree_for_somebody_else():
    state = add_grant(world(), consent("0020", R["R9"], PAYOFF, user="viewer-two"))
    assert why(state, R["R9"], "personalize", user="viewer-two") == ("consent:other_user",)
    nobodys = replace(SECOND, owner=None)
    state = add_grant(deliver(state, nobodys)[0], consent("0021", nobodys, PAYOFF))
    assert why(state, nobodys, "personalize") == ("consent:missing",)


@pytest.mark.parametrize("made", [("preference", "slow_burn", True), ("preference", "payoff", False), ("tonight", "payoff", True)])
def test_c3_there_is_no_way_around_by_writing_it_down_directly(made):
    state = world()
    for claim in (PAYOFF, None):
        decision = decide(state, R["R9"], replace(ask("personalize"), claim=claim))
        assert decision.allowed
        with pytest.raises(ValueError, match="not allowed"):
            keep(state, Derived(*made, (decision,)))
        assert tastes(replace(state, derived=(Derived(*made, (decision,)),))) == []


# --- C4: the same words with other details -------------------------------------------------------------------------

@pytest.mark.parametrize("change", [{"items": ("F5",)}, {"credit": "另一家资料馆"}, {"credit": None}, {"spoiler": False}, {"spoiler": None}])
@pytest.mark.parametrize("first", [True, False])
def test_c4_what_was_checked_stays_and_what_was_not_never_shows(change, first):
    changed = replace(R["R10"], **change)
    state = add_check(world(records=[one for number, one in R.items() if number != "R10"]), check(R["R10"]))
    for one in (changed, R["R10"]) if first else (R["R10"], changed):
        state, news = receive(state, one)
        assert news == ("new" if one is R["R10"] else "not_as_checked")
    decision, shown = present(state, changed, TEXTS["R10"], ask("display"))
    assert decision.reasons[0] == "record:not_as_checked" and shown is None
    _, shown = present(state, R["R10"], TEXTS["R10"], ask("display"))
    assert (shown.text, shown.item, shown.credit, shown.folded) == (TEXTS["R10"], "F1", CREDIT, True)


def test_c4_a_plot_is_not_put_on_the_shelf_of_another_film():
    state = world()
    with pytest.raises(ValueError, match="not allowed"):  # The right film, and still no permission.
        keep(state, Derived("cache", "F5:review", "ready to be shown", (decide(state, R["R8"], ask("display")),)))
    plot = decide(state, R["R10"], ask("display"))
    with pytest.raises(ValueError, match="not allowed"):
        keep(state, Derived("cache", "F5:plot", "ready to be shown", (plot,)))
    assert usable(replace(state, derived=(Derived("cache", "F5:plot", "ready to be shown", (plot,)),)), ask("display"), "cache") == ()


OTHER = {"source": "synth-press", "version": "v2", "field": "facts", "voice": "viewer", "match": "ambiguous", "key": "entry/11",
         "digest": digest("另一段"), "items": ("F5",), "credit": "另一家资料馆", "spoiler": False, "owner": USER}


@pytest.mark.parametrize("name", [one.name for one in fields(Label)])
def test_c4_nothing_in_a_label_can_change_unnoticed(name):
    """A field that is added one day has to be given another value above, and is part of the seal from the start."""
    changed = replace(R["R10"], **{name: OTHER[name]})
    leave = [grant(kind, f"0{n}{m}f", source, {"display"}, field, version) for kind in ("terms", "approval")
             for n, (source, version) in enumerate((("synth-library", "v1"), ("synth-library", "v2"), ("synth-press", "v1")))
             for m, field in enumerate(("plot", "facts"))]
    state, news = receive(world(*leave), changed)
    assert changed.seal != R["R10"].seal and news in ("unchecked", "not_as_checked", "content_changed")
    assert not decide(state, changed, ask("display")).allowed


# --- C5: the same words twice --------------------------------------------------------------------------------------

def test_c5_two_records_with_the_same_words_are_two_reviews_and_not_two_people():
    other = replace(R["R1"], key="post/bo/2")
    state, news = deliver(world(), other)
    assert news == "new" and other.digest == R["R1"].digest and other.reference != R["R1"].reference
    assert summary(told(state, R["R1"], other)) == {"F1": Opinions(2, {claim: 2 for claim in CLAIMS["R1"]})}
    assert [one.name for one in fields(Opinions)] == ["reviews", "mentions"]  # It has no word for how many people that is.
    alone, _ = receive(world(), other)  # Without a ground of its own, the second one adds nothing.
    assert summary(told(alone, R["R1"], other))["F1"].reviews == 1


# --- What a log may have -------------------------------------------------------------------------------------------

def test_no_log_holds_words_accounts_or_a_digest_that_can_be_guessed(caplog):
    """Whoever has the log can try out names and short texts. So plain digests of them are as bad as the words."""
    texts = {**TEXTS, "SECOND": "喜欢伏笔回收，也喜欢慢热", "B": "同一编号下的另一段话"}
    state = add_grant(deliver(world(), SECOND)[0], consent("0010", SECOND, PAYOFF))
    state, answers = remember(state, SECOND, [PAYOFF, SLOW], ask("personalize"))
    with caplog.at_level(logging.DEBUG):
        for step in (state, receive(state, rewritten("R9"))[0], revoke(state, "event-1", "consent-0010", NOW)):
            for record in (*R.values(), SECOND, rewritten("R9")):
                for use in USE.values():
                    decision = decide(step, record, ask(use))
                    logging.info("%r %r %s %r", record, decision, decision.audit(), replace(ask(use), claim=PAYOFF))
            logging.info("%r %r %s", step, step.derived, [one.audit() for one in answers])
    plain = {*texts.values(), CREDIT, USER, EVENING, RUN, *(one.key for one in (*R.values(), SECOND))} - {TEXTS["R3"]}
    joined = {"\x1f".join((one.source, one.field, one.key)) for one in (*R.values(), SECOND)}
    guesses = {sha256(one.encode()).hexdigest()[:12] for one in {*plain, *joined, *(one.key.split("/")[1] for one in R.values())}}
    assert len(caplog.records) > 100
    assert [one for one in {*plain, *guesses, "payoff", "slow_burn"} if one in caplog.text] == []
