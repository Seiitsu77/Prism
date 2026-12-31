"""The client for the local Ollama, against a fake one. No test here or elsewhere talks to a real model."""
import json
import logging
import socket
import threading
import time

import pytest

from app.agent import local_model
from app.agent.local_model import MODEL, LocalModel, Unavailable
from app.agent.providers import Breaker, Request
from app.errors import Ended
from tests.agent.fake_ollama import NOTHING, FakeOllama, chat, proposal


@pytest.fixture
def ollama():
    fake = FakeOllama()
    yield fake
    fake.close()


def refused(model, message="来点刺激的"):
    with pytest.raises(Unavailable) as problem:
        model.propose(message)
    assert problem.value.__cause__ is None and (problem.value.__suppress_context__ or problem.value.__context__ is None)  # Nothing quotes what was sent.
    return str(problem.value)


def test_a_question_and_its_answer(ollama):
    ollama.says(proposal(want=[("惊悚", "刺激")], length=("at_most", 2, "hours"), domain="movie"))
    found = ollama.model().propose("来点刺激的 movie，不超过两个钟头")
    assert (found.domain, [(n.theme, n.said) for n in found.want], found.length, found.number, found.unit) == (
        "movie", [("惊悚", "刺激")], "at_most", 2, "hours")
    assert ollama.paths() == ["/api/tags", "/api/show", "/api/ps", "/api/chat"]


def test_only_the_message_is_sent(ollama):
    model = ollama.model()
    model.propose("第一句")
    model.propose("第二句")
    assert ollama.questions == [{"message": "第一句"}, {"message": "第二句"}]
    [first, second] = [body for path, body in ollama.asked if path == "/api/chat"]
    assert "第一句" not in json.dumps(second, ensure_ascii=False)  # Every question stands alone.
    assert set(second) == {"model", "stream", "think", "format", "keep_alive", "messages", "options"}
    assert (second["model"], second["stream"], second["think"]) == (MODEL, False, False)
    assert second["options"]["temperature"] == 0
    assert first["messages"][:-1] == second["messages"][:-1]


def test_any_other_question_under_the_same_conditions(ollama):
    """`complete` is what llm_first uses. It hands back the text as it came."""
    request = Request("Rules.", (("one", "1"), ("two", "2")), "three", {"type": "object"}, 7)
    ollama.replies["/api/chat"] = chat("anything at all")
    ollama.loaded = {"name": MODEL, "context_length": 8192}
    assert ollama.model(context=8192).complete(request) == "anything at all"
    [body] = [body for path, body in ollama.asked if path == "/api/chat"]
    assert [(m["role"], m["content"]) for m in body["messages"]] == [
        ("system", "Rules."), ("user", "one"), ("assistant", "1"), ("user", "two"), ("assistant", "2"), ("user", "three")]
    assert (body["format"], body["think"], body["stream"], body["model"]) == ({"type": "object"}, False, False, MODEL)
    assert body["options"] == {"temperature": 0, "seed": 0, "num_ctx": 8192, "num_predict": 7}


@pytest.mark.parametrize(("path", "reply", "reason", "sent"), [
    ("/api/tags", {"models": []}, "missing", False), ("/api/chat", (500, {}, {}), "refused", True), ("/api/chat", chat("x") | {"done_reason": "length"}, "invalid", True)])
def test_whether_the_question_was_sent(ollama, path, reply, reason, sent):
    ollama.replies[path] = reply
    with pytest.raises(Unavailable) as problem:
        ollama.model().complete(Request("", (), "x", {}, 5))
    assert (problem.value.sent, "/api/chat" in ollama.paths()) == (sent, sent)
    assert str(problem.value) == reason


@pytest.mark.parametrize("way", ["complete", "stream"])
def test_the_last_look_comes_after_all_the_waiting(ollama, way):
    """What the model has got cannot be taken back, so nothing but the sending may be left by then."""
    looks = []

    def still():
        looks.append(ollama.paths())
        if len(looks) == 2:
            raise Ended()
    breaker = Breaker(ollama.model(), failures=1)
    request = Request("", (), "x", None, 5, still=still)
    getattr(breaker, way)(request)
    assert looks == [["/api/tags", "/api/show", "/api/ps"]] and ollama.paths()[3:] == ["/api/chat"]
    with pytest.raises(Ended):
        getattr(breaker, way)(request)
    assert ollama.paths()[4:] == ["/api/tags", "/api/ps"]
    getattr(breaker, way)(request)  # The slot is free, and it was no failure of the model.
    assert ollama.paths()[6:] == ["/api/tags", "/api/ps", "/api/chat"]


def test_the_address_and_the_model_are_fixed():
    assert (local_model.HOST, local_model.PORT, local_model.MODEL) == ("127.0.0.1", 11434, "qwen3.5:9b")


def test_a_proxy_is_not_used(ollama, monkeypatch):
    for name in ("http_proxy", "HTTP_PROXY", "all_proxy", "ALL_PROXY"):
        monkeypatch.setenv(name, "http://127.0.0.1:9")
    monkeypatch.setenv("OLLAMA_HOST", "http://192.0.2.1:11434")
    assert ollama.model().propose("来点刺激的").kind == "search"


def test_the_schema_asks_for_what_the_reader_accepts():
    """Ollama writes along the schema. Anything that only one of them knows would never get through."""
    fields = local_model.Proposal.model_json_schema()
    assert list(local_model.SCHEMA["properties"]) == list(fields["properties"]) == fields["required"]
    for name in ("domain", "length", "kind"):
        assert local_model.SCHEMA["properties"][name]["enum"] == fields["properties"][name]["enum"]
    theme = local_model.SCHEMA["properties"]["want"]["items"]["properties"]["theme"]["enum"]
    assert theme == fields["$defs"]["Named"]["properties"]["theme"]["enum"]
    for turn in local_model.EXAMPLES[1::2]:
        local_model.Proposal.model_validate_json(turn["content"])


# --- The wrong model, or none ------------------------------------------------------------------------------------

@pytest.mark.parametrize(("path", "reply", "reason"), [
    ("/api/tags", {"models": []}, "missing"),
    ("/api/tags", {"models": [{"name": "qwen3.5:9b-other", "digest": "d1"}, {"name": "qwen3.5", "digest": "d1"}]}, "missing"),
    ("/api/tags", {"models": [{"name": MODEL, "digest": "d1", "remote_model": "x", "remote_host": "https://ollama.com:443"}]}, "remote"),
    ("/api/tags", {"models": [{"name": MODEL, "digest": "d1", "remote_host": "https://ollama.com:443"}]}, "remote"),
    ("/api/tags", {"models": [{"name": MODEL, "digest": ""}]}, "remote"),
    ("/api/tags", {"models": [{"name": MODEL}]}, "remote"),
    ("/api/show", {"remote_model": "qwen3.5:9b"}, "remote"),
    ("/api/show", {"remote_host": "https://ollama.com:443"}, "remote"),
    ("/api/tags", {}, "invalid"),
    ("/api/tags", {"models": "none"}, "invalid"),
    ("/api/tags", b"[1]", "invalid"),
    ("/api/tags", b"<html>", "invalid"),
    ("/api/ps", {"models": None}, "invalid"),
    ("/api/tags", (500, {}, {"error": "x"}), "refused"),
    ("/api/show", (404, {}, {"error": "x"}), "refused"),
    ("/api/ps", (503, {}, {}), "refused"),
])
def test_the_message_is_not_sent_to(ollama, path, reply, reason):
    ollama.replies[path] = reply
    assert refused(ollama.model()) == reason
    assert "/api/chat" not in ollama.paths()
    assert not {"/api/pull", "/api/create"} & {*ollama.paths()}


def test_a_replaced_model_is_looked_at_again(ollama):
    model = ollama.model()
    model.propose("第一句")
    model.propose("第二句")
    assert ollama.paths().count("/api/show") == 1
    ollama.replies["/api/tags"] = {"models": [{"name": MODEL, "digest": "d2"}]}
    ollama.replies["/api/show"] = {"remote_host": "https://ollama.com:443"}
    assert refused(model) == "remote"
    assert ollama.paths().count("/api/chat") == 2


@pytest.mark.parametrize("path", ["/api/tags", "/api/show", "/api/ps", "/api/chat"])
@pytest.mark.parametrize("status", [301, 302, 307, 308])
def test_redirects_are_not_followed(ollama, path, status):
    other = FakeOllama()
    try:
        ollama.replies[path] = (status, {"Location": f"http://127.0.0.1:{other.port}{path}"}, {})
        assert refused(ollama.model()) == "refused"
        assert other.asked == []
    finally:
        other.close()


def test_nobody_listens():
    with socket.socket() as taken:
        taken.bind(("127.0.0.1", 0))  # Bound, but not listening, so that nobody else gets the port.
        start = time.monotonic()
        assert refused(LocalModel(port=taken.getsockname()[1])) == "unreachable"
        assert time.monotonic() - start < 1.5


def test_the_connection_breaks_off(ollama):
    ollama.replies["/api/chat"] = (200, {"Content-Length": "5000"}, b'{"model"')
    assert refused(ollama.model(timeout=1)) in ("unreachable", "invalid", "timeout")


# --- Answers that are no use -------------------------------------------------------------------------------------

@pytest.mark.parametrize("answer", [
    {}, chat(NOTHING, done=False), chat(NOTHING, done_reason="length"), chat(NOTHING, done_reason=None), chat(NOTHING, model="another:1b"),
    chat(NOTHING, remote_host="https://ollama.com:443"), chat(NOTHING, message=None), chat(NOTHING, message={"role": "assistant"}),
    chat(NOTHING, message={"role": "assistant", "content": json.dumps(NOTHING), "tool_calls": [{"function": {"name": "record_feedback"}}]}),
    b"[1]", b"not json", b"\xff\xfe",
])
def test_an_envelope_that_is_not_right(ollama, answer):
    ollama.replies["/api/chat"] = answer
    assert refused(ollama.model()) == "invalid"


@pytest.mark.parametrize("says", [
    "", "null", "[]", "好的，这是推荐：《甲》", "{", json.dumps(NOTHING)[:-1], json.dumps(NOTHING) + " trailing",
    {k: v for k, v in NOTHING.items() if k != "other"},  # A field is missing.
    NOTHING | {"action": "save"}, NOTHING | {"item_key": "movie:demo:1"}, NOTHING | {"question": "随便一句话"},  # There is no such field.
    NOTHING | {"kind": "feedback"}, NOTHING | {"kind": "undo"}, NOTHING | {"kind": "SEARCH"}, NOTHING | {"domain": "game"},
    proposal(want=[("烧脑", "烧脑")]), proposal(want=[("喜剧", "")]), proposal(want=[("喜剧", "长" * 61)]), proposal(want=[("喜剧", "笑")] * 7),
    NOTHING | {"want": ["喜剧"]}, NOTHING | {"want": [{"theme": "喜剧", "said": "笑", "id": 1}]}, NOTHING | {"want": None},
    NOTHING | {"length": "between"}, NOTHING | {"number": "90"}, NOTHING | {"number": True}, NOTHING | {"number": 0}, NOTHING | {"number": -90},
    NOTHING | {"number": 1e9}, NOTHING | {"unit": "seasons"}, NOTHING | {"other": ["x"] * 6}, NOTHING | {"other": ["长" * 101]},
    '{"kind":"clarify",' + json.dumps(NOTHING)[1:], json.dumps(NOTHING)[:-1] + ',"number":NaN}', json.dumps(NOTHING).replace("null", "NaN", 1),
    json.dumps(NOTHING).replace("null", "Infinity", 1),
])
def test_a_proposal_that_is_not_right(ollama, says):
    ollama.says(says)
    assert refused(ollama.model()) == "invalid"


def test_an_endless_answer(ollama):
    ollama.replies["/api/chat"] = json.dumps(chat(NOTHING)).encode() + b" " * 1_000_001
    assert refused(ollama.model()) == "invalid"


# --- Time and number ---------------------------------------------------------------------------------------------

def test_time_is_up(ollama):
    done = threading.Event()
    ollama.replies["/api/chat"] = lambda _: done.wait(5) and {}
    start = time.monotonic()
    assert refused(ollama.model(timeout=0.4)) == "timeout"
    assert 0.3 < time.monotonic() - start < 2
    done.set()


def test_the_limit_is_for_the_whole_answer(ollama):
    """Every byte comes in time, but all of them together would take ten seconds."""
    ollama.replies["/api/chat"] = (200, {}, [b" "] * 200)
    start = time.monotonic()
    assert refused(ollama.model(timeout=0.5)) == "timeout"
    assert time.monotonic() - start < 2


@pytest.mark.parametrize("path", ["/api/tags", "/api/ps"])
def test_the_checks_count_as_well(ollama, path):
    done = threading.Event()
    ollama.replies[path] = lambda _: done.wait(5) and {}
    start = time.monotonic()
    assert refused(ollama.model(timeout=0.4)) == "timeout"
    assert time.monotonic() - start < 2
    done.set()


@pytest.mark.parametrize("slots", [1, 2])
def test_no_more_than_the_given_number_at_once(ollama, slots):
    done, answers = threading.Event(), []
    ollama.replies["/api/chat"] = lambda _: done.wait(5) and chat(NOTHING)
    model = ollama.model(concurrency=slots)
    waiting = [threading.Thread(target=lambda: answers.append(model.propose("等着"))) for _ in range(slots)]
    for thread in waiting:
        thread.start()
    until = time.monotonic() + 5
    while ollama.paths().count("/api/chat") < slots and time.monotonic() < until:
        time.sleep(0.01)
    start = time.monotonic()
    assert refused(model, "多出来的") == "busy"
    assert time.monotonic() - start < 0.2  # There is no queue.
    done.set()
    for thread in waiting:
        thread.join(5)
    assert len(answers) == slots
    assert {"message": "多出来的"} not in ollama.questions
    model.propose("现在可以了")


def test_a_failure_makes_room_again(ollama):
    model = ollama.model()
    ollama.says("{")
    assert [refused(model) for _ in range(3)] == ["invalid"] * 3
    ollama.says(NOTHING)
    assert model.propose("再来").kind == "search"


# --- A cold start ------------------------------------------------------------------------------------------------

def loaded(ollama):
    until = time.monotonic() + 5
    while not ollama.loaded and time.monotonic() < until:
        time.sleep(0.01)
    return ollama.loaded


def test_the_first_question_starts_loading_and_a_later_one_is_answered(ollama):
    ollama.loaded = None
    model = ollama.model()
    assert refused(model) == "loading"
    assert loaded(ollama)
    [body] = [body for path, body in ollama.asked if path == "/api/generate"]
    assert set(body) == {"model", "keep_alive", "options"}  # Not what was asked.
    assert ollama.questions == []
    assert model.propose("再问一次").kind == "search"


def test_it_is_loaded_once_and_nobody_waits_for_it(ollama):
    ollama.loaded, done = None, threading.Event()
    load = ollama.replies["/api/generate"]
    ollama.replies["/api/generate"] = lambda body: done.wait(5) and load(body)
    model = ollama.model()
    start = time.monotonic()
    assert [refused(model) for _ in range(4)] == ["loading"] * 4
    assert time.monotonic() - start < 2
    done.set()
    assert loaded(ollama)
    assert ollama.paths().count("/api/generate") == 1


def test_loading_fails_and_is_tried_again(ollama, monkeypatch):
    ollama.loaded, crashed = None, []
    monkeypatch.setattr(threading, "excepthook", crashed.append)
    load, failed = ollama.replies["/api/generate"], threading.Event()
    ollama.replies["/api/generate"] = lambda _: failed.set() or (500, {}, {"error": "CUDA error"})
    model = ollama.model()
    assert refused(model) == "loading"
    assert failed.wait(5)
    ollama.replies["/api/generate"] = load
    until, reasons, found = time.monotonic() + 5, set(), None
    while found is None and time.monotonic() < until:
        try:
            found = model.propose("好了吗")
        except Unavailable as problem:
            reasons.add(str(problem))
            time.sleep(0.02)
    assert found is not None and reasons <= {"loading"} and not crashed


def test_another_context_size_means_loading_again(ollama):
    ollama.loaded = {"name": MODEL, "context_length": 32768}
    model = ollama.model()
    assert refused(model) == "loading"


def test_loading_on_purpose(ollama):
    ollama.loaded = None
    model = ollama.model()
    model.load()
    assert ollama.paths() == ["/api/tags", "/api/show", "/api/generate"]
    assert model.propose("来点刺激的").kind == "search"
    ollama.replies["/api/tags"] = {"models": []}
    with pytest.raises(Unavailable, match="^missing$"):
        model.load()


def test_nothing_is_logged(ollama, caplog):
    caplog.set_level(logging.DEBUG)
    ollama.says(proposal(want=[("喜剧", "秘密")]) | {"extra": "秘密"})
    refused(ollama.model(), "秘密的一句话")
    assert "秘密" not in caplog.text
