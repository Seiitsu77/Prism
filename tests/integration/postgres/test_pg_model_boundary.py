"""What a model is told goes by the permissions of the moment in which it is asked, and not of the one in which the request
came in. Every question that was sent counts here, and not only the last one: what a model has got cannot be taken back.
docs/agent/permission-enforcement-plan.md

No model runs. The sources, the works and the decisions are invented.
"""
import time

import pytest
from sqlalchemy import event

from app.agent.advisor import AgentIntentParser
from app.agent.asking import WithQuestions
from app.agent.llm_first import LlmFirstIntentParser
from app.agent.reading import MOST_TITLES
from app.catalog import rights
from app.catalog.approval import withdraw
from app.catalog.model_use import ModelUses, decide_use
from tests.agent.fake_ollama import FakeOllama
from tests.agent.scripted_streams import Stream
from tests.integration.postgres.sources import (
    A, B, ECHO, ENDS, FILMS, MOVIES, NAMES, ORBIT, allow, count, deny, echo, events, ids, leaks, name, orbit, record, session)

VAGUE = "想要那种看完睡不着又停不下来的"  # No rule reads this, and it names no work.
ASK = {"tool": "ask_user", "missing": "none"}
PARSERS = pytest.mark.parametrize("parser", [AgentIntentParser, LlmFirstIntentParser])
BOTH = {"1": "回声湾", "2": "轨道八号"}


class Local(Stream):
    """A stand-in with the name of the model on this computer."""
    name, model = "ollama", "test"


class Leave:
    """The file with the decisions about models."""

    def __init__(self, path):
        self.path = path
        self(A), self(B)

    def __call__(self, source, allowed=True, snapshot=None):
        decide_use(self.path, source=source, snapshot=snapshot or f"invented-{source}", provider="ollama", use="local_inference",
                   allowed=allowed, basis="invented", decided_by="reviewer")

    def read(self):
        return ModelUses(self.path)


@pytest.fixture
def leave(tmp_path):
    return Leave(tmp_path / "uses.jsonl")


@pytest.fixture
def films(shop):
    shop.publish(echo(), orbit())
    name(shop, FILMS)
    return shop


def paused(parser, *happens):
    """The parser, but something happens when the session is loaded already and no question has been put together. What is
    certain without a model is answered before that, as in the application."""
    class Paused(parser):
        waiting = list(happens)

        def parse(self, message, context):
            if self.waiting:
                self.waiting.pop(0)()
            return super().parse(message, context)
    return lambda model: WithQuestions(Paused(model))


def told(model):
    """The titles by their place and the works that are being talked about, for every single question."""
    return [(question.get("now", {}).get("titles", {}), question.get("talking_about", [])) for question in model.questions]


def sent(model):
    """All that has ever gone to the model but the instructions, which are the same for everybody and name every genre."""
    return "\n".join(request.question for request in model.requests)


# --- The ten cases of the review -------------------------------------------------------------------------------------

@PARSERS
@pytest.mark.parametrize("when", ["before", "during", "never", "fast", "default"])
def test_model_window(films, browser, leave, when, parser):
    model, done = Local(ASK), []

    def end():
        deny(films, "display", source=A)
        done.append(True)
        if when == "during":
            time.sleep(rights.FRESH + 0.1)
    api = browser(films.boot(parser=paused(parser, *([end] if when in ("during", "fast", "default") else []))(model),
                             model_uses=leave.read if when != "default" else None))
    assert api.recommend(MOVIES, locale="zh-CN").status_code == 200
    if when == "before":
        deny(films, "display", source=A)
    result = api.chat(VAGUE)
    assert result.status_code == 200 and bool(done) == (when in ("during", "fast", "default"))
    if when == "never":
        assert [titles for titles, _ in told(model)] == [BOTH]
    else:
        assert "回声湾" not in sent(model) and "回声湾" not in result.text
        assert len(model.requests) == 1  # And nobody has waited for an answer that was thrown away.


# --- However it ends, and whose permission it is ---------------------------------------------------------------------

@PARSERS
@pytest.mark.parametrize("storage", ["postgres", "memory"])
@pytest.mark.parametrize("uses", [("display",), ("store",), ("store", "display")], ids="+".join)
@pytest.mark.parametrize("end", ENDS)
def test_no_question_has_a_title_of_what_has_just_ended(films, browser, leave, parser, storage, uses, end):
    model = Local(ASK)
    api = browser(films.boot(storage=storage, new_id=ids(), parser=paused(parser, lambda: ENDS[end](films, *uses))(model), model_uses=leave.read))
    before = api.recommend(MOVIES, locale="zh-CN").json()
    said = api.chat(VAGUE)
    assert said.status_code == 200 and not leaks(said) and not leaks({"sent": sent(model)})
    assert told(model) == [({}, [])]  # The list is gone as a whole, and so are the places in it.
    allow(films)
    assert session(api)["items"] == before["items"] and api.chat(VAGUE).status_code == 200
    assert told(model)[1:] == [(BOTH, [])]


@PARSERS
@pytest.mark.parametrize("ended", [(NAMES, "display"), (NAMES, "store"), (A, "display"), (A, "store")], ids="-".join)
def test_a_film_and_its_name_are_asked_about_apart(films, browser, leave, parser, ended):
    """The names are of a source of their own here. It takes both, and the leave for a model is that of the names."""
    allow(films, source=NAMES)
    name(films, FILMS, source=NAMES)
    source, use = ended
    model = Local(ASK)
    api = browser(films.boot(new_id=ids(), parser=paused(parser, lambda: None, lambda: None, lambda: deny(films, use, source=source))(model),
                             model_uses=leave.read))
    api.recommend(MOVIES, locale="zh-CN")
    api.chat(VAGUE)
    leave(NAMES)
    api.chat(VAGUE)
    assert told(model) == [({}, []), (BOTH, [])]
    assert api.chat(VAGUE).status_code == 200 and told(model)[2:] == [({}, [])]


@PARSERS
def test_a_decision_about_models_that_ends_leaves_out_what_it_is_about(films, browser, leave, parser):
    """It says nothing about showing the list. So that stays, and with it the place of the other one."""
    model = Local(ASK)
    api = browser(films.boot(parser=paused(parser, lambda: leave(A, allowed=False), lambda: leave(A, snapshot="invented-2"), lambda: leave(A))(model),
                             model_uses=leave.read))
    listed = api.recommend(MOVIES, locale="zh-CN").json()["items"]
    for titles in ({"2": "轨道八号"}, {"2": "轨道八号"}, BOTH):  # Leave for another state of the source is none for this one.
        assert api.chat(VAGUE).status_code == 200 and told(model)[-1][0] == titles
    assert len(model.requests) == 3 and session(api)["items"] == listed


@PARSERS
def test_if_nobody_can_tell_the_model_is_not_asked(films, browser, helpers, leave, caplog, parser):
    model = Local(ASK)
    api = browser(films.boot(new_id=ids(), parser=paused(parser, lambda: films.sql("ALTER TABLE source_permissions RENAME TO elsewhere"))(model),
                             model_uses=leave.read))
    before, rows = api.recommend(MOVIES, locale="zh-CN").json(), count(films)
    try:
        assert helpers.error_code(api.chat(VAGUE)) == (503, "SERVICE_UNAVAILABLE")
    finally:
        films.sql("ALTER TABLE elsewhere RENAME TO source_permissions")
    assert model.requests == [] and count(films) == rows and session(api)["items"] == before["items"]
    assert "register of permissions" in caplog.text and "parser failed" not in caplog.text and "回声湾" not in caplog.text
    assert api.chat(VAGUE).status_code == 200 and told(model) == [(BOTH, [])]


@PARSERS
def test_if_it_changes_every_time_the_model_is_not_asked(films, browser, helpers, leave, parser):
    """The page has Echo Bay, and Orbit 8 was just talked about. One of them ends each time that the request starts."""
    model = Local(ASK)
    api = browser(films.boot(new_id=ids(), parser=paused(parser, lambda: deny(films, source=B), lambda: deny(films))(model), model_uses=leave.read))
    first = api.recommend({"domain": "movie", "themes": ["悬疑"]}, locale="zh-CN").json()
    assert "《轨道八号》" in api.chat("《轨道八号》讲什么").json()["reply"]
    rows = count(films)
    assert helpers.error_code(api.chat(VAGUE)) == (503, "SERVICE_UNAVAILABLE")
    assert model.requests == [] and count(films) == rows
    allow(films), allow(films, source=B)
    assert session(api)["items"] == first["items"]


# --- What is remembered, places, names and another work under the same key -------------------------------------------

@PARSERS
@pytest.mark.parametrize("source", [A, NAMES])
@pytest.mark.parametrize("end", [None, *ENDS])
def test_what_was_just_talked_about_counts_as_well(films, browser, leave, parser, end, source):
    """It is not on the page any more, so nothing but the memory says what it was, and whose name it has."""
    allow(films, source=NAMES), leave(NAMES)
    name(films, {ECHO: FILMS[ECHO]}, source=NAMES)
    model = Local(ASK)
    api = browser(films.boot(new_id=ids(), parser=paused(parser, lambda: end and ENDS[end](films, source=source))(model), model_uses=leave.read))
    api.recommend({"domain": "movie", "themes": ["科幻"]}, locale="zh-CN")
    assert "《回声湾》" in api.chat("《回声湾》讲什么").json()["reply"] and model.requests == []
    assert api.chat(VAGUE).status_code == 200
    focus = ["回声湾"] if parser is AgentIntentParser else []  # The other mode has no place for it.
    assert told(model) == [({"1": "轨道八号"}, [] if end else focus)]


@PARSERS
def test_a_place_on_a_list_that_has_ended_is_no_place(films, browser, leave, parser):
    """The model may still say "the first one". There is none, so nothing is written and nothing is asked about it."""
    said = "第一部我上礼拜刚跟我对象看完"
    model = Local({"tool": "record_feedback", "action": "watched", "said": said, "work": {"number": 1, "title": ""}})
    api = browser(films.boot(new_id=ids(), parser=paused(parser, lambda: None, lambda: deny(films))(model), model_uses=leave.read))
    api.recommend(MOVIES, locale="zh-CN")
    fine = api.chat(said).json()["reply"]
    assert parser is not AgentIntentParser or "《回声湾》" in fine
    ended = api.chat(said)
    assert not leaks(ended) and not leaks({"sent": model.requests[-1].question}) and len(model.requests) == 2
    assert "event_id" not in api.chat("好").json() and events(session(api)) == {}


@PARSERS
@pytest.mark.parametrize("ended", [False, True])
@pytest.mark.parametrize("cleared", [(A, B), (B,), (A,)], ids="+".join)
def test_two_works_of_one_name_do_not_vouch_for_each_other(films, browser, leave, parser, ended, cleared):
    """If one of the two may not be told, neither is the name: nobody can tell from a question whose name it was."""
    name(films, {ECHO: ("同名片", "Namesake"), ORBIT: ("同名片", "Namesake")})
    for source in {A, B} - {*cleared}:
        leave(source, allowed=False)
    model = Local(ASK)
    api = browser(films.boot(parser=paused(parser, lambda: ended and deny(films))(model), model_uses=leave.read))
    api.recommend(MOVIES, locale="zh-CN")
    assert api.chat(VAGUE).status_code == 200
    assert told(model) == [({"1": "同名片", "2": "同名片"} if not ended and len(cleared) == 2 else {}, [])]


@PARSERS
@pytest.mark.parametrize("again", ["same", "renamed", "replaced", "gone"])
def test_allowed_again_is_only_enough_for_the_very_same(films, browser, leave, parser, again):
    model = Local(ASK)

    def meanwhile():
        deny(films)
        allow(films)
        if again == "renamed":
            name(films, {ECHO: ("另一个名字", "Another Name")})
        if again == "replaced":
            films.publish(echo(title="另一部", minutes=88))
        if again == "gone":
            withdraw(films.engine, items=[ECHO], basis="invented")
    api = browser(films.boot(new_id=ids(), parser=paused(parser, meanwhile)(model), model_uses=leave.read))
    api.recommend(MOVIES, locale="zh-CN")
    said = api.chat(VAGUE)
    assert said.status_code == 200 and told(model) == [(BOTH if again == "same" else {}, [])]
    assert "另一" not in sent(model) and (again == "same" or not leaks(said))


# --- Between the question and the model ------------------------------------------------------------------------------

@pytest.fixture
def ollama():
    fake = FakeOllama()
    fake.says(ASK)
    yield fake
    fake.close()


@PARSERS
@pytest.mark.parametrize("path", ["/api/tags", "/api/ps"])
@pytest.mark.parametrize("what", ["nothing", "denied", "expired", "undecided", "model denied", "register gone"])
def test_the_model_is_looked_for_first_and_that_takes_a_while(films, browser, helpers, leave, ollama, parser, path, what):
    """The real client asks Ollama two things before it sends the question, and it may wait for seconds."""
    happens = {"nothing": lambda: None, **{end: lambda end=end: ENDS[end](films) for end in ENDS}, "model denied": lambda: leave(A, allowed=False),
               "register gone": lambda: films.sql("ALTER TABLE source_permissions RENAME TO elsewhere")}
    waiting, real = [happens[what]], ollama.replies[path]

    def late(body):
        if waiting:
            waiting.pop()()
        return real(body) if callable(real) else real
    api = browser(films.boot(new_id=ids(), parser=parser(ollama.model()), model_uses=leave.read))
    before, rows = api.recommend(MOVIES, locale="zh-CN").json(), count(films)
    ollama.replies[path] = late
    try:
        said = api.chat(VAGUE)
    finally:
        if what == "register gone":
            films.sql("ALTER TABLE elsewhere RENAME TO source_permissions")
    assert waiting == []
    titles = [question["now"]["titles"] for question in ollama.questions]
    if what == "register gone":
        assert helpers.error_code(said) == (503, "SERVICE_UNAVAILABLE") and titles == [] and count(films) == rows
        assert session(api)["items"] == before["items"]
    else:
        assert said.status_code == 200 and titles == [{"nothing": BOTH, "model denied": {"2": "轨道八号"}}.get(what, {})]
    assert api.chat(VAGUE).status_code == 200  # The slot for one question at a time is free again.


# --- What it takes ---------------------------------------------------------------------------------------------------

@PARSERS
@pytest.mark.parametrize("since, most", [("nothing", 2), ("other names", 3), ("an interruption", 4)])
@pytest.mark.parametrize("films_more", [0, 40])
def test_one_batch_of_questions_however_long_the_list_and_nothing_held(films, browser, leave, ollama, parser, films_more, since, most):
    """For each of the two looks: when the question is put together, and when it is sent."""
    more = [record(f"movie:synthetic:{n}", f"目录{n}", quality_prior=0.4) for n in range(910000, 910000 + films_more)]
    if more:
        films.publish(*more)
        name(films, {one["item_key"]: (f"虚构{n}号", f"Invented {n}") for n, one in enumerate(more)})
    log, held = [], []

    def noted(path):
        reply = ollama.replies[path]

        def answer(body):
            log.append(path), held.append(app.state.database.pool.checkedout())
            return reply(body) if callable(reply) else reply
        ollama.replies[path] = answer
    app = films.boot(parser=paused(parser, log.clear)(ollama.model()), model_uses=leave.read)
    api = browser(app)
    assert len(api.recommend(MOVIES, limit=50, locale="zh-CN").json()["items"]) == 2 + films_more
    if since == "other names":
        name(films, {ORBIT: ("轨道九号", "Orbit 9")})
    if since == "an interruption":
        name(films, {ORBIT: ("轨道九号", "Orbit 9")})  # Its source has gone on all the time, so it may.
        deny(films), allow(films)
    for path in ("/api/tags", "/api/ps", "/api/chat"):
        noted(path)
    event.listen(app.state.database, "before_cursor_execute", lambda c, cur, statement, *_: log.append(statement))
    assert api.chat(VAGUE).status_code == 200
    first, second = log[:log.index("/api/tags")], log[log.index("/api/ps") + 1:log.index("/api/chat")]
    assert len(first) == len(second) == most and log.count("/api/chat") == 1 and set(held) == {0}
    assert all(sum("source_permissions" in statement for statement in look) == 1 for look in (first, second))
    assert len(ollama.questions[0]["now"]["titles"]) == min(2 + films_more, MOST_TITLES)


@pytest.mark.parametrize("message", ["第一部讲什么", "收藏第二部", "想看悬疑电影", VAGUE])
def test_the_rules_ask_nobody(films, browser, message):
    def uses():
        raise AssertionError("there is no model")
    api = browser(films.boot(model_uses=uses))
    api.recommend(MOVIES, locale="zh-CN")
    assert api.chat(message).status_code == 200
