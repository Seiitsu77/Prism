"""What is left of a session if some works may not be shown any more, and what a model is told. No database here:
tests/integration/postgres/test_pg_past_lists.py has the rest."""
from dataclasses import replace
from datetime import date, datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from app import past
from app.agent import choosing, reading, voice
from app.agent.intents import IntentContext
from app.agent.memory import Memory
from app.agent.orchestrator import Agent, _Turn
from app.agent.telling import ModelComposer
from app.catalog.permissions import _runs
from app.errors import Ended
from app.knowledge import details
from app.library import work_of
from app.schemas import MovieItem, make_filters
from app.session import Answer, FeedbackEvent, Origin, Reference, ServingIdentity, SessionState, Signals, Snapshot
from tests.agent import world
from tests.agent.scripted_streams import Stream

THEN = datetime(2026, 1, 1, tzinfo=timezone.utc)
FROM = Origin(3, 2, THEN)
A, B = "movie:a:1", "movie:b:2"
IDENTITY = ServingIdentity("e", "m", 3, "c")


def item(key, title):
    return MovieItem(item_key=key, title=title, score=0.5, evidence=[], minutes=90)


def event(number, key, title, action="like", origin=FROM):
    return FeedbackEvent(f"e{number}", action, THEN, key, title, "s1", state_version=number, origin=origin)


LIST = Snapshot("s1", make_filters("movie"), (item(A, "Echo Bay"), item(B, "Orbit 8")), 10, IDENTITY, at=THEN,
                display=SimpleNamespace(title_revision=2))
STATE = SessionState(2, LIST, (event(1, A, "Echo Bay"), event(2, B, "Orbit 8")))


def hiding(*keys):
    return past.View(frozenset(Reference(key, FROM) for key in keys))


def test_one_hidden_work_hides_the_list_and_only_its_own_title():
    seen = hiding(A).state(STATE)
    assert (seen.version, seen.current.snapshot_id, seen.current.items) == (2, "s1", ())
    assert [(e.event_id, e.title) for e in seen.active] == [("e1", ""), ("e2", "Orbit 8")]
    assert [i.title for i in hiding(A).rest(LIST).items] == ["Orbit 8"]  # For a request that names its key.
    assert STATE.current.items and STATE.active[0].title == "Echo Bay"  # What is stored stays as it is.
    assert hiding().state(STATE) is STATE


def test_the_same_key_from_another_time_is_another_reference():
    other = past.View(frozenset({Reference(A, Origin(4, 2, THEN))}))
    assert other.state(STATE).current.items and other.state(STATE).active[0].title == "Echo Bay"


def test_likes_that_are_hidden_count_and_nothing_else():
    signals = Signals.of(hiding(A).state(STATE).active)
    assert (signals.liked, signals.counts, signals.withheld) == ((B,), {"like": 2}, True)
    assert not Signals.of(STATE.active).withheld


@pytest.mark.parametrize("about", [None, "x", 7, [["movie:a:1"]], [["movie:a:1", 3, 2, "yesterday"]], [None], {"a": 1}])
def test_a_reply_without_a_usable_note_of_what_it_is_about_is_about_something_unknown(about):
    """From an earlier version, or damaged. Nobody can show that it is fine, so nobody gets to see it."""
    answer = Answer({"items": [], "reply": "《Echo Bay》片长 103 分钟。", "agent": {"tool": "get_item"} | ({past.ABOUT: about} if about else {})}, ())
    [unknown] = past.answered(answer)
    assert unknown.origin.catalog == -1
    sent = past.View(frozenset({unknown})).answer(answer)
    assert sent.body == {"items": [], "reply": past.GONE, "agent": {"tool": "get_item"}}


def test_a_note_is_a_list_or_it_is_none():
    works = [Reference(A, FROM), Reference(B, Origin())]
    assert past.noted([one.stored() for one in works]) == works and past.noted([]) == []
    assert [past.noted(about) for about in (None, {}, "", (), 0, "x", [[]], [[A, 3, 2, "yesterday"]])] == [None] * 8


def test_what_a_reply_goes_by_decides_and_not_the_list_next_to_it():
    about_orbit = Answer({"items": [{"item_key": A}, {"item_key": B}], "reply": "115 分钟", "agent": {past.ABOUT: [Reference(B, FROM).stored()]}}, (), FROM)
    assert hiding(A).tells(past.told(about_orbit)) and not hiding(B).tells(past.told(about_orbit)) and hiding(A).tells([])
    assert hiding(A).answer(about_orbit).body == {"items": [], "reply": "115 分钟", "agent": {}}


@pytest.mark.parametrize("looked_at, reply, names", [
    ([], "《Same》", {A, "movie:b:3"}),  # Nobody knows which of the two it is.
    ([(A, "Same")], "《Same》片长 90 分钟。", set()),  # The other one just has the same name.
    ([(A, "Same")], "《Same》和《Orbit 8》", {B, "movie:b:4"}),  # Rather one too many, unless it is certain.
    ([(B, "Orbit 8")], "《Orbit 8》", set()),
    ([(B, "Orbit 8")], "《Orbit 8》和《Orbit》", {"movie:b:4"}),
    ([("movie:b:4", "Orbit")], "《Orbit 8》", {B}),  # The shorter name does not account for the longer one.
    ([(B, "Orbit 8"), ("movie:b:4", "Orbit")], "《Orbit 8》和《Orbit》", set()),
    ([(A, None)], "《Same》", {A, "movie:b:3"}),
])
def test_a_name_belongs_to_what_the_reply_goes_by(looked_at, reply, names):
    page = replace(LIST, items=tuple(item(key, title) for key, title in ((A, "Same"), (B, "Orbit 8"), ("movie:b:3", "Same"), ("movie:b:4", "Orbit"))))
    turn = _Turn(SimpleNamespace(state=SessionState(1, page)), page, Memory(), "zh", "seed", {Reference(key, FROM): title for key, title in looked_at})
    assert {one.item_key for one in turn.named_in(reply)} - {key for key, _ in looked_at} == names - {key for key, _ in looked_at}


def test_a_reply_about_nothing_is_fine_and_the_note_is_never_sent():
    answer = Answer({"items": [], "reply": "你好", "agent": {"tool": "chat", past.ABOUT: []}}, ())
    assert past.answered(answer) == [] and past.View().answer(answer).body["agent"] == {"tool": "chat"}


def test_the_text_in_place_of_a_reply_gives_no_reason():
    assert not [word for word in ("权", "来源", "许可", "作品", "permi", "source", "licen") if word in past.GONE.lower()]
    assert "重新提问" in past.GONE and "ask again" in past.GONE


def test_the_memory_keeps_where_its_works_came_from():
    memory = Memory(works=((A, "Echo Bay"),), topic="length", rests_on=(Reference(A, FROM), Reference(B, Origin())))
    assert Memory.of(memory.stored()) == memory and Memory.of(memory.stored()).rests_on == memory.rests_on
    assert past.remembered(replace(STATE, offer=memory.stored())) == [*memory.rests_on]
    assert hiding(A).state(replace(STATE, offer=memory.stored())).offer is None


def test_a_memory_from_an_earlier_version_is_of_unknown_origin():
    stored = Memory(works=((A, "Echo Bay"),)).stored()
    assert "rests_on" not in stored
    assert past.remembered(replace(STATE, offer=stored)) == [Reference(A, past.UNKNOWN)]


def test_an_offer_that_says_what_a_work_is_like_goes_with_it():
    memory = Memory(offer={"kind": "search", "themes": ["悬疑"]}, rests_on=(Reference(A, FROM),))
    assert Memory.of(memory.stored()).rests_on == memory.rests_on


def test_an_undo_is_confirmed_without_a_title():
    for lang in ("zh", "en"):
        assert not {"《", "“", "\""} & {*voice.confirm("undo", "", lang)}
        assert "Orbit 8" in voice.confirm("undo", "Orbit 8", lang) or lang == "en"


# --- What a model is told -----------------------------------------------------------------------------------------

def test_a_model_only_gets_the_titles_that_are_cleared_for_it():
    asked = []

    def cleared(provider, model):
        asked.append((provider, model))
        return ("", "Orbit 8"), ("", "Orbit 8")
    context = IntentContext(make_filters("movie"), ("Echo Bay", "Orbit 8"), (), ("Echo Bay", "Orbit 8"), cleared)
    told = context.for_model(Stream())
    assert (told.titles, told.focus, asked) == (("", "Orbit 8"), ("Orbit 8",), [("scripted", "none")])
    assert context.titles == ("Echo Bay", "Orbit 8")  # The rules still go by all of them: they are no model.
    alone = replace(context, cleared=None)
    assert alone.for_model(Stream()) is alone  # Works that come with the application.


@pytest.mark.parametrize("remembered, refused, told", [
    ([A], [], (("Same", "Same", "Other"), ("Same",))),
    ([A], [A], (("", "", "Other"), ("",))),  # Whose name it is does not show in a question.
    ([A], [B], (("", "", "Other"), ("",))),
    ([], [], (("", "", "Other"), ("",))),  # Something is remembered, and nobody knows where it is from.
])
def test_it_goes_by_the_work_and_not_by_its_name(remembered, refused, told):
    listed = tuple(item(key, title) for key, title in ((A, "Same"), (B, "Same"), ("movie:b:3", "Other")))
    memory = Memory(works=((A, "Same"),), rests_on=tuple(Reference(key, FROM) for key in remembered))
    page = replace(LIST, items=listed)
    turn = _Turn(SimpleNamespace(state=SessionState(1, page)), page, memory, "zh", "seed")
    agent = Agent(None, None, None, clearance=lambda known, *_: {one for one in known if one.item_key not in refused})
    assert agent._cleared(turn)("ollama", "test") == told


@pytest.mark.parametrize("ask", [choosing.request, reading.request])
def test_a_question_can_tell_whether_it_may_still_be_sent(ask):
    """It has been put together, and only then somebody decides otherwise. The other way round it is no worse."""
    now = [(("Echo Bay", "Orbit 8"), ("Echo Bay",))]
    context = IntentContext(make_filters("movie"), ("Echo Bay", "Orbit 8"), (), ("Echo Bay",), lambda *_: now[0])
    question = ask("hm", context.for_model(Stream()))
    assert "Echo Bay" in question.question
    question.still()
    for fewer in ((("", "Orbit 8"), ("Echo Bay",)), (("Echo Bay", "Orbit 8"), ("",))):
        now[0] = fewer
        with pytest.raises(Ended):
            question.still()
    now[0] = (("", ""), ("",))
    nothing = ask("hm", context.for_model(Stream()))
    now[0] = (("Echo Bay", ""), ("",))
    nothing.still()
    assert "Echo Bay" not in nothing.question


def test_a_question_without_titles_asks_nobody():
    def cleared(*_):
        raise AssertionError("nothing in it is anybody's")
    for context in (IntentContext(make_filters("movie"), cleared=cleared), IntentContext(make_filters("movie"), ("x",))):
        choosing.request("hm", context.for_model(Stream())).still()
    left_out = IntentContext(make_filters("movie"), ("Echo Bay",), (), ("Echo Bay",), still=cleared)
    external = choosing.request("hm", left_out, titles=False)
    external.still()
    assert "Echo Bay" not in external.question
    reading.request("hm", None).still()


def test_a_model_is_not_told_about_a_work_of_the_catalogue():
    own, listed = work_of(world.BY_KEY["movie:demo:1"]), work_of(world.BY_KEY["movie:demo:5"], origin=FROM)
    provider = Stream("想看点科幻的晚上，放它正合适。")
    composer = ModelComposer(provider)
    today = date(2026, 1, 1)
    assert composer.advice(own, None, "zh") and len(provider.requests) == 1
    assert composer.advice(listed, None, "zh") is None and composer.advice(own, listed, "zh") is None
    for topic in ("overview", "genre", "year"):
        assert composer.compose(details("get_item", topic, listed, today), "zh") is None
    assert len(provider.requests) == 1


# --- Since when something has been permitted ---------------------------------------------------------------------

def decision(day, allowed=True, until=None, age=None, notice=None):
    return SimpleNamespace(created_at=THEN + timedelta(days=day), allowed=allowed, valid_until=until and THEN.date() + timedelta(days=until),
                           max_age_days=age, notice=notice)


@pytest.mark.parametrize("decisions, runs", [
    ([], []),
    ([decision(0)], [(0, None)]),
    ([decision(0), decision(5)], [(0, None)]),  # Allowed once more, without an interruption.
    ([decision(0), decision(5, False)], [(0, 5)]),
    ([decision(0), decision(5, False), decision(6, False), decision(9)], [(0, 5), (9, None)]),
    ([decision(0, until=3)], [(0, 4)]),  # Up to and including the last day.
    ([decision(0, until=3), decision(2, until=8)], [(0, 9)]),  # Renewed in time.
    ([decision(0, until=3), decision(4)], [(0, 4), (4, None)]),  # And not in time.
    ([decision(0, False), decision(1)], [(1, None)]),
    ([decision(0), decision(2, age=30)], [(0, 2)]),  # Conditions that nothing can meet are no permission.
    ([decision(0), decision(2, notice="x"), decision(3)], [(0, 2), (3, None)]),
    ([decision(5, until=1)], [(5, 5)]),  # Over before it began.
])
def test_runs(decisions, runs):
    assert [tuple(end and (end - THEN) / timedelta(days=1) if n else (end - THEN) / timedelta(days=1) for n, end in enumerate(run))
            for run in _runs(decisions)] == runs
