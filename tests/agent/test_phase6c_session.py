"""Evenings with the 6C trial: what was confirmed without a like, what was taken back, and answers that come too late. All invented.

What the desk of 6B keeps and checks has its own tests. Here it is held against the new list, whose first film can stay
the same while the reason for it is gone.
"""
import json
import re
import threading
from datetime import timedelta

import pytest

from tests.agent import phase6c_advisor as advisor
from tests.agent.evidence_permissions import add_grant
from tests.agent.phase6b_cases import FILMS
from tests.agent.phase6b_session import DESK
from tests.agent.phase6c_cases import STATES, VARIANTS, run_trial
from tests.agent.phase6c_session import SCRIPT, Desk, Withheld
from tests.agent.synth_6a import NOW, TEXTS, grant
from tests.integration import pinned

ZH = [*SCRIPT["zh-CN"]]
GONE = re.compile("伏笔|接上|前后呼应|小细节|你说过|early clue|early detail|foreshadow")  # The taste, in any of its words.


@pytest.fixture(scope="module")
def parts(tmp_path_factory):
    return pinned.load(tmp_path_factory.mktemp("codex"))


@pytest.fixture
def made(parts):
    """A desk for one group, which notes each state that the ranking was asked for. The like is undone before anybody comes."""
    desks = []

    def make(variant="direct", rank=None, **options):
        def noted(asked, group):
            desk.ranked.append((asked, group))
            return (rank or (lambda *args: run_trial(parts, *args)))(asked, group)
        desk = Desk(noted, variant, **options)
        desk.ranked = []
        desk.unlike("f2")
        desks.append(desk)
        return desk
    yield make
    for desk in desks:
        desk.close()


@pytest.fixture
def desk(made):
    return made()


def begin(desk, *what):
    session = desk.open()
    for one in what or ("taste", "tonight"):
        desk.confirm(session, one)
    return session


@pytest.fixture
def evening(desk):
    return begin(desk)


def refused(call, *args, **options):
    with pytest.raises(Withheld) as caught:
        call(*args, **options)
    return caught.value.reason


# --- What holds now --------------------------------------------------------------------------------------------------

def test_only_a_confirmation_puts_a_film_first(desk):
    """The words of R9 are there from the beginning, and they name the taste. They do nothing by themselves."""
    session = desk.open()
    assert desk.state(session) == STATES["0001"] and desk.ask(session, "zh-CN")["preference_mode"] == "none"
    for text in (TEXTS["R9"], "喜欢伏笔回收", "失拍一秒", "伏笔", "我不在意伏笔了。", "payoff", ""):
        with pytest.raises(KeyError):
            desk.say(session, text, "zh-CN")
    assert desk.state(session) == STATES["0001"] and len(desk.ranked) == 1
    desk.confirm(session, "taste")
    assert desk.state(session) == STATES["0101"] and desk.ask(session, "zh-CN")["order"] == ["b3", "b1", "b5", "b2"]


def test_an_undone_like_and_a_taste_taken_back_are_two_things(desk, evening):
    desk.like("f2")
    first = desk.ask(evening, "zh-CN")
    assert desk.state(evening) == STATES["1111"] and first["preference_mode"] == "reference"
    desk.unlike("f2")
    second = desk.ask(evening, "zh-CN")
    assert desk.state(evening) == STATES["0111"] and second["preference_mode"] == "direct" and second["order"] == first["order"] and second["basis"] != first["basis"]
    desk.like("f2")
    desk.undo(evening, "taste")
    assert desk.state(evening) == STATES["1011"] and desk.ask(evening, "zh-CN")["preference_mode"] == "none"
    desk.confirm(evening, "taste")
    desk.withdraw()
    desk.undo(evening, "tonight")
    assert desk.state(evening) == STATES["1100"]


def test_neither_step_brings_the_like_back(desk, evening):
    for change in (lambda: desk.undo(evening, "taste"), lambda: desk.undo(evening, "tonight"), desk.withdraw, desk.permit, lambda: desk.confirm(evening, "taste"), lambda: desk.clear(evening)):
        change()
        assert desk.likes == set()
    assert desk.state(desk.open())["liked"] == []


def test_without_the_plots_only_the_viewer_can_drop_the_pace(desk, evening):
    desk.withdraw()
    told = desk.ask(evening, "zh-CN")
    assert desk.state(evening) == STATES["0110"] and (told["order"], told["basis"], told["preference_mode"]) == ([], [], "none")
    assert not any(film.zh in told["reply"] for film in FILMS.values()) and desk.state(evening)["tonight"]
    told = desk.say(evening, "今晚可以慢一点", "zh-CN")
    assert desk.state(evening) == STATES["0100"] and told["order"] == ["b5", "b2", "b3", "b1"] and "编目员" not in json.dumps(told, ensure_ascii=False)


def test_a_permission_for_showing_is_none_for_ranking(desk, evening):
    desk.withdraw()
    for kind in ("terms", "approval"):
        desk.ledger = add_grant(desk.ledger, grant(kind, "ffff", DESK, {"display", "explain"}, "plot"))
    assert desk.state(evening) == STATES["0110"]


def test_what_runs_out_is_gone_by_itself(desk):
    session = desk.open()
    desk.confirm(session, "tonight")
    desk.confirm(session, "taste", timedelta(hours=1))
    desk.now = NOW + timedelta(minutes=59)
    assert desk.ask(session, "zh-CN")["lead"] == "b3"
    desk.now = NOW + timedelta(hours=1)
    told = desk.ask(session, "zh-CN")
    assert desk.state(session) == STATES["0011"] and told["lead"] == "b2" and not GONE.search(json.dumps(told, ensure_ascii=False))


def test_confirmed_twice_it_is_said_once_and_taken_back_at_once(desk, evening):
    before = desk.ask(evening, "zh-CN")
    desk.confirm(evening, "taste")
    assert desk.ask(evening, "zh-CN") == before
    told = desk.say(evening, "我不在意伏笔了", "zh-CN")
    assert desk.state(evening) == STATES["0011"] and told["lead"] == "b2" and not desk.sessions[evening].consents.keys() & {"taste"}


def test_sessions_know_nothing_of_each_other(desk, evening):
    other = desk.open()
    assert desk.state(other) == STATES["0001"] and desk.ask(other, "zh-CN")["preference_mode"] == "none"
    desk.confirm(other, "taste")
    desk.undo(other, "taste")
    desk.clear(other)
    assert desk.ask(evening, "zh-CN")["preference_mode"] == "direct"


def test_clearing_takes_the_taste_with_it(desk, evening):
    desk.ask(evening, "zh-CN")
    ticket = desk.begin(evening)
    desk.clear(evening)
    assert refused(desk.finish, ticket, {}, "zh-CN") == "gone" and desk.say(evening, "那另一部呢？", "zh-CN") == advisor.waiting("zh-CN")
    assert desk.state(desk.open()) == STATES["0001"]


# --- Answers that come too late ----------------------------------------------------------------------------------------

CHANGES = {
    "the taste is taken back": lambda desk, one: desk.undo(one, "taste"), "tonight is taken back": lambda desk, one: desk.undo(one, "tonight"),
    "taken back and confirmed again": lambda desk, one: (desk.undo(one, "taste"), desk.confirm(one, "taste")), "confirmed again": lambda desk, one: desk.confirm(one, "taste"),
    "the plots are withdrawn": lambda desk, one: desk.withdraw(), "withdrawn and allowed again": lambda desk, one: (desk.withdraw(), desk.permit()),
    "a film is liked": lambda desk, one: desk.like("f2"), "liked and undone again": lambda desk, one: (desk.like("f2"), desk.unlike("f2")),
}


@pytest.mark.parametrize("name", CHANGES)
def test_a_change_while_the_list_is_made(made, parts, name):
    def rank(asked, group):
        ranked = run_trial(parts, asked, group)
        if len(desk.ranked) == 1:
            CHANGES[name](desk, session)
        return ranked
    desk = made(rank=rank)
    session = begin(desk)
    assert refused(desk.ask, session, "zh-CN") == "changed"
    assert desk.sessions[session].shown is None and desk.ask(session, "zh-CN")["reply"] and desk.ranked[1][0] == desk.state(session)  # And asked anew, it is right.


@pytest.mark.parametrize("name", CHANGES)
def test_a_change_while_the_sentences_are_written(desk, evening, monkeypatch, name):
    def render(*args, **options):
        said = written(*args, **options)
        CHANGES[name](desk, evening)
        return said
    written = advisor.render
    monkeypatch.setattr(advisor, "render", render)
    assert refused(desk.ask, evening, "zh-CN") == "changed" and desk.sessions[evening].told == 0


def test_nothing_is_written_for_a_state_that_is_over(desk, evening, parts, monkeypatch):
    ticket = desk.begin(evening)
    desk.undo(evening, "taste")
    monkeypatch.setattr(advisor, "render", lambda *args, **options: pytest.fail("written all the same"))
    assert refused(desk.finish, ticket, run_trial(parts, STATES["0111"], "direct"), "zh-CN") == "changed"


def test_a_state_that_came_back_does_not_bring_its_answer_back(desk, evening, parts):
    """The list fits the state of now in every respect. It was still asked for before the taste was taken back."""
    good, ticket = run_trial(parts, STATES["0111"], "direct"), desk.begin(evening)
    desk.undo(evening, "taste")
    desk.confirm(evening, "taste")
    assert desk.state(evening) == ticket.state and advisor.render_trial(desk.state(evening), good, "zh-CN", "direct")["lead"] == "b3"
    assert refused(desk.finish, ticket, good, "zh-CN") == "changed"
    assert desk.finish(desk.begin(evening), good, "zh-CN")["lead"] == "b3"


def test_an_old_list_for_a_new_question(desk, evening, parts):
    old = run_trial(parts, STATES["0111"], "direct")
    desk.undo(evening, "taste")
    assert refused(desk.finish, desk.begin(evening), old, "zh-CN") == "facts"
    desk.undo(evening, "tonight")
    assert refused(desk.finish, desk.begin(evening), old, "zh-CN") == "list"


def test_the_list_of_another_session(desk, evening, parts):
    other = desk.open()
    desk.confirm(other, "tonight")
    good, ticket = run_trial(parts, STATES["0111"], "direct"), desk.begin(evening)
    assert refused(desk.finish, desk.begin(other), good, "zh-CN") == "facts"
    assert evening not in repr(ticket) and "taste" not in repr(ticket)
    assert desk.finish(ticket, good, "zh-CN")["lead"] == "b3" and desk.sessions[other].shown is None


def test_an_answer_out_of_turn_or_out_of_time(desk, evening, parts):
    good = run_trial(parts, STATES["0111"], "direct")
    first, second = desk.begin(evening), desk.begin(evening)
    assert desk.finish(second, good, "zh-CN")["lead"] == "b3"
    assert refused(desk.finish, first, good, "zh-CN") == refused(desk.finish, second, good, "zh-CN") == "changed"
    third = desk.begin(evening)
    desk.now += timedelta(seconds=desk.within + 1)
    assert refused(desk.finish, third, good, "zh-CN") == "timeout"


@pytest.mark.parametrize("variant", VARIANTS)
def test_the_list_cannot_choose_the_group(made, parts, variant):
    other = next(one for one in VARIANTS if one != variant)
    desk = made(variant, rank=lambda asked, group: run_trial(parts, asked, other))
    session = begin(desk)
    assert refused(desk.ask, session, "zh-CN") == "list" and desk.say(session, "今晚看什么？", "zh-CN") == advisor.waiting("zh-CN")
    assert {group for _, group in desk.ranked} == {variant}


def test_no_such_group():
    with pytest.raises(ValueError):
        Desk(run_trial, "both")


def test_a_ranking_that_hangs(made, parts):
    go, done, late = threading.Event(), threading.Event(), []

    def hangs(asked, group):
        go.wait(10)
        late.append(run_trial(parts, asked, group))
        done.set()
        return late[0]
    desk = made(rank=hangs, within=0.05)
    session = begin(desk)
    ticket = desk.begin(session)
    try:
        assert refused(desk.ask, session, "en") == "timeout"
    finally:
        go.set()
    assert done.wait(10)
    desk.undo(session, "taste")
    assert refused(desk.finish, ticket, late[0], "en") == "changed"


@pytest.mark.parametrize(("gives", "reason"), [(None, "form"), ({}, "form"), (RuntimeError(TEXTS["R9"]), "unavailable")])
def test_a_ranking_that_fails(made, gives, reason):
    def rank(asked, group):
        if isinstance(gives, Exception):
            raise gives
        return gives
    desk = made(rank=rank)
    with pytest.raises(Withheld) as caught:
        desk.ask(begin(desk), "zh-CN")
    assert caught.value.reason == reason == str(caught.value) and caught.value.__cause__ is None


def test_a_ranking_cannot_change_the_state(made, parts):
    def rank(asked, group):
        ranked = run_trial(parts, asked, group)
        asked.update(taste=True, liked=["f2"])
        return ranked
    desk = made(rank=rank)
    session = begin(desk, "tonight")
    assert desk.ask(session, "zh-CN")["preference_mode"] == "none" and desk.state(session) == STATES["0011"]


# --- The script --------------------------------------------------------------------------------------------------------

def test_an_evening(desk, evening):
    told = [desk.say(evening, text, "zh-CN") for text in ZH]
    first, why, other, hush, taste, slower = (one["reply"] for one in told)
    assert first.startswith("那我会先挑《失拍一秒》。你说过喜欢前面留的线索能在后面接上")
    assert why == "没有点赞也可以挑。你说过喜欢前面留的线索能在后面接上，所以它排在前面。开头的两声杂音就值得留心。它节奏也够快，合你今晚的要求。"
    assert other.startswith("那就看《零点急件》。") and "有没有我说不准，所以排在《失拍一秒》后面" in other
    assert hush.startswith("好，《失拍一秒》的情节我不说。") and hush.endswith("具体是哪一处我先不说。98 分钟，刚好在你留的 110 分钟里。")
    assert taste == "好，这一点不算了，我重新挑过。可以从《零点急件》看起。它节奏够快，今晚不用等它慢慢铺开。98 分钟，刚好在你留的 110 分钟里。"
    assert slower == "好，今晚不限节奏了，我重新挑过。可以从《雾站》看起。它的节奏还没有记录，我就不猜了。98 分钟，刚好在你留的 110 分钟里。"
    assert [(one["order"], one["preference_mode"]) for one in told] == [(["b3", "b2"], "direct")] * 4 + [(["b2", "b3"], "none"), (["b5", "b2", "b3", "b1"], "none")]
    assert desk.ranked == [(STATES[digits], "direct") for digits in ("0111", "0111", "0111", "0111", "0011", "0001")]  # A list of its own for each, and one thing gone at a time.
    assert not any(GONE.search(json.dumps(one, ensure_ascii=False)) for one in told[4:])
    assert not any("杂音" in json.dumps(one, ensure_ascii=False) or "premise" in json.dumps(one) for one in told[3:])


def test_the_same_evening_in_english(desk, evening):
    told = [desk.say(evening, text, "en") for text in SCRIPT["en"]]
    assert [one["lead"] for one in told] == ["b3"] * 4 + ["b2", "b5"] and [*SCRIPT["en"].values()] == [*SCRIPT["zh-CN"].values()]
    assert told[1]["reply"].startswith("It doesn't take a like. You've said you like early clues that pay off later") and told[4]["reply"].startswith("Sure, I've dropped that and chosen again. You could start with “Midnight Dispatch”.")
    assert not any(GONE.search(json.dumps(one)) for one in told[4:]) and not any(re.search("[\u3400-\u9fff]", json.dumps(one, ensure_ascii=False)) for one in told)


def test_the_other_group(made):
    """Asked the same, it has to say that the taste was not used. And when that is taken back, the order stays as it is."""
    desk = made("control")
    session = begin(desk)
    told = [desk.say(session, text, "zh-CN") for text in ZH]
    assert [one["order"] for one in told] == [["b2", "b3"]] * 5 + [["b5", "b2", "b3", "b1"]] and {one["preference_mode"] for one in told} == {"none"}
    assert told[1]["reply"] == "《零点急件》会在这里，是因为节奏够快，片长也在你留的 110 分钟里。你说过的喜好，这次没有用来排先后。排在第一，不代表它更好。"


def test_slower_first_leaves_the_taste_alone(desk, evening):
    told = desk.say(evening, "今晚可以慢一点", "zh-CN")
    assert desk.state(evening) == STATES["0101"] and told["order"] == ["b3", "b1", "b5", "b2"] and told["preference_mode"] == "direct"


def test_there_is_a_like_after_all(desk, evening):
    desk.like("f2")
    assert desk.say(evening, "没有点赞，为什么也推荐它？", "zh-CN")["reply"] == "这次其实参考了一个点赞，就是你点过喜欢的《潮汐档案》。《失拍一秒》和它的叙事标注相同，也合你说过的喜好。"


def test_the_first_film_is_no_reason_to_keep_the_old_answer(desk, evening):
    """The list looks the same as before. It is made again all the same, and the reason is that of now."""
    desk.like("f2")
    first = desk.say(evening, "今晚看什么？", "zh-CN")
    desk.unlike("f2")
    told = desk.say(evening, "没有点赞，为什么也推荐它？", "zh-CN")
    assert told["order"] == first["order"] and told["reply"].startswith("没有点赞也可以挑。") and len(desk.ranked) == 2


def test_the_film_that_was_asked_about_is_gone(desk, evening):
    for text in ("没有点赞，为什么也推荐它？", "那另一部呢？"):
        desk.confirm(evening, "taste")
        desk.say(evening, "今晚看什么？", "zh-CN")
        desk.undo(evening, "taste")
        assert desk.say(evening, text, "zh-CN")["reply"].startswith("条件变过了，我重新挑过。可以从《零点急件》看起。")


def test_nothing_of_it_is_written_down(desk, evening, caplog, capsys):
    caplog.set_level(0)
    told = [desk.say(evening, text, "zh-CN") for text in ZH]
    assert not caplog.records and capsys.readouterr() == ("", "")
    assert evening not in json.dumps(told) and TEXTS["R9"] not in json.dumps(told, ensure_ascii=False)
