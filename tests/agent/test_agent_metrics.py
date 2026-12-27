"""What is measured in a conversation: every tool, every question to a model, its first word and its cost. And that a
model that keeps failing is left alone for a while. Nothing of what was said or found is in any line."""
import json
import logging
import threading

import pytest

from app import telemetry
from app.agent.advisor import AgentIntentParser
from app.agent.providers import Breaker, Request, Unavailable
from app.agent.telling import ModelComposer
from app.config import Settings
from app.main import create_app
from tests.agent import dialogues as d
from tests.agent import world
from tests.agent.fake_ollama import MODEL, FakeOllama
from tests.agent.scripted_streams import Stream
from tests.api.conftest import Api

QUESTION = Request("Be brief.", (("a", "b"),), "What?", None, 50)


@pytest.fixture
def lines(caplog):
    caplog.set_level(logging.INFO)

    def read():
        found = [json.loads(r.getMessage()) for r in caplog.records if r.name == "prism.metrics"]
        caplog.clear()
        return found
    return read


@pytest.fixture
def ollama():
    fake = FakeOllama()
    yield fake
    fake.close()


# --- Lines -------------------------------------------------------------------------------------------------------

def test_every_tool_and_every_question_has_a_line(lines, caplog):
    provider = Stream(d.item("plot", None, "雾港来信"))
    app = create_app(Settings(intent_mode="agent"), engine=world.recommend, library=world.library(), clock=world.clock, parser=AgentIntentParser(provider),
                     composer=ModelComposer(Stream("想看悬疑的晚上，放它正合适。")))
    api = Api(app)
    api.chat("来点电影")
    assert [(line["event"], line.get("tool")) for line in lines() if line["event"] in ("tool_call", "model_call")] == [("tool_call", "recommend")]
    api.chat("雾港来信到底想表达个啥呀你说说")
    text = caplog.text
    model, found = [[line for line in lines_ if line["event"] == kind] for lines_ in [lines()] for kind in ("model_call", "tool_call")]
    [choice] = model
    assert set(choice) >= {"purpose", "provider", "model", "outcome", "total_ms", "first_ms", "input_tokens", "output_tokens", "cost_usd"}
    assert (choice["purpose"], choice["outcome"], choice["first_ms"], choice["input_tokens"], choice["output_tokens"], choice["cost_usd"]) == ("choose", "OK", 1.0, 30, 4, None)
    assert [line["tool"] for line in found] == ["get_item_details"] and found[0]["total_ms"] >= 0
    api.chat("介绍一下第一部")
    assert [line["purpose"] for line in lines() if line["event"] == "model_call"] == ["answer"]
    for word in ("雾港", "表达", "悬疑", "movie:demo", "邮差"):
        assert word not in text


def test_a_question_without_an_answer_has_one_too(lines):
    api = Api(create_app(Settings(intent_mode="agent"), engine=world.recommend, library=world.library(), clock=world.clock, parser=AgentIntentParser(Stream(Unavailable("timeout")))))
    api.chat("随便唠唠你最近咋样")
    [line] = [line for line in lines() if line["event"] == "model_call"]
    assert (line["outcome"], line["first_ms"], line["cost_usd"]) == ("timeout", None, None)


def test_the_buttons_write_no_line_of_a_conversation(lines):
    api = Api(create_app(Settings(), engine=world.recommend, library=world.library(), clock=world.clock))
    api.recommend({"domain": "movie", "themes": []})
    assert "tool_call" not in {line["event"] for line in lines()}


def test_what_an_answer_costs(lines):
    try:
        telemetry.set_prices((0.30, 2.50))
        telemetry.model_call("choose", "gemini", "gemini-test", "OK", 900.0, 300.0, 2000, 100)
        telemetry.model_call("choose", "gemini", "gemini-test", "OK", 900.0, 300.0, None, 100)
        telemetry.model_call("choose", "ollama", "local", "OK", 900.0, 300.0, 2000, 100)
        telemetry.set_prices(None)
        telemetry.model_call("choose", "gemini", "gemini-test", "OK", 900.0, 300.0, 2000, 100)
    finally:
        telemetry.set_prices(None)
    # Nobody is told an estimate: without a price or a count there is no cost.
    assert [line["cost_usd"] for line in lines()] == [0.00085, None, 0, None]


# --- Piece by piece ----------------------------------------------------------------------------------------------

def pieces(*texts, **last):
    return (200, {}, [*(json.dumps({"model": MODEL, "message": {"role": "assistant", "content": text}, "done": False}).encode() + b"\n" for text in texts),
                      json.dumps({"model": MODEL, "message": {"role": "assistant", "content": ""}, "done": True, "done_reason": "stop"} | last).encode() + b"\n"])


def test_an_answer_arrives_piece_by_piece(ollama):
    ollama.replies["/api/chat"] = pieces("One", " two", " three", prompt_eval_count=11, eval_count=3)
    seen = []
    answer = ollama.model().stream(QUESTION, seen.append)
    assert (answer.text, seen, answer.input_tokens, answer.output_tokens) == ("One two three", ["One", " two", " three"], 11, 3)
    assert 0 < answer.first_ms < answer.total_ms  # The pieces come 50 ms apart.
    body = ollama.asked[-1][1]
    assert body["stream"] is True and "format" not in body and body["options"]["temperature"] == 0


@pytest.mark.parametrize("reply", [
    (200, {}, [b"not json\n"]), (200, {}, [b""]), (200, {}, [json.dumps({"message": {"content": "cut"}, "done": False}).encode() + b"\n"]), pieces("cut", done_reason="length"), (500, {}, b"{}"),
    (200, {}, [json.dumps({"error": "out of memory"}).encode() + b"\n"])])
def test_an_answer_that_is_cut_off_is_none(ollama, reply):
    ollama.replies["/api/chat"] = reply
    with pytest.raises(Unavailable):
        ollama.model().stream(QUESTION)


def test_a_slow_answer_ends_when_time_is_up(ollama):
    ollama.replies["/api/chat"] = pieces(*["word "] * 40)
    with pytest.raises(Unavailable, match="timeout"):
        ollama.model(timeout=0.4).stream(QUESTION)


# --- A model that keeps failing ----------------------------------------------------------------------------------

def test_after_three_failures_nobody_waits():
    now = [0.0]
    provider = Stream(Unavailable("timeout"))
    breaker = Breaker(provider, clock=lambda: now[0])

    def ask():
        try:
            return breaker.stream(QUESTION).text
        except Unavailable as problem:
            return str(problem)
    assert [ask() for _ in range(5)] == ["timeout"] * 3 + ["paused"] * 2 and len(provider.requests) == 3
    now[0] = 31
    assert ask() == "timeout" and ask() == "paused" and len(provider.requests) == 4  # One tries it, and the others go on waiting.
    now[0] = 62
    provider.answers = ["fine"]
    assert [ask(), ask()] == ["fine", "fine"]


def test_being_busy_is_no_failure():
    provider = Stream(*[Unavailable(reason) for reason in ("busy", "loading") * 5], "fine")
    breaker = Breaker(provider)
    for _ in range(10):
        with pytest.raises(Unavailable):
            breaker.stream(QUESTION)
    assert breaker.stream(QUESTION).text == "fine"


def test_only_one_of_many_tries_it_again():
    now, gate = [0.0], threading.Barrier(8)
    provider = Stream(Unavailable("timeout"))
    breaker, seen = Breaker(provider, failures=1, clock=lambda: now[0]), []
    with pytest.raises(Unavailable):
        breaker.stream(QUESTION)
    now[0] = 31

    def ask():
        gate.wait()
        try:
            breaker.stream(QUESTION)
        except Unavailable as problem:
            seen.append(str(problem))
    threads = [threading.Thread(target=ask) for _ in range(8)]
    [thread.start() for thread in threads], [thread.join() for thread in threads]
    assert sorted(seen) == ["paused"] * 7 + ["timeout"]
