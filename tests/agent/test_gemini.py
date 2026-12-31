"""The adapter for Gemini, against a server on this computer that answers in the form that Google documents.

No key, no account and no address of Google is used here, so this says nothing about how well the real one reads.
"""
import http.client
import json
import threading
import time
from dataclasses import replace
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from app.agent import choosing
from app.agent.gemini import HOST, GeminiModel
from app.agent.intents import IntentContext
from app.agent.providers import Request, Unavailable
from app.errors import Ended
from app.schemas import make_filters

USAGE = {"total_input_tokens": 1200, "total_output_tokens": 40, "total_thought_tokens": 25, "total_tokens": 1265}
CONTEXT = IntentContext(make_filters("movie", ["科幻"]), ("星门守卫",), (), ("星门守卫",))
PLAIN = Request("Be brief.", (("a", "b"),), "What?", None, 50)


def event(kind, **fields):
    return f"event: {kind}\ndata: {json.dumps({'event_type': kind} | fields)}\n\n".encode()


def text(*parts, status="completed", usage=USAGE):
    return [event("interaction.created"), event("step.start", index=0, step={"type": "model_output"}), *(event("step.delta", index=0, delta={"type": "text", "text": part}) for part in parts),
            event("step.stop", index=0), event("interaction.completed", interaction={"status": status, "usage": usage}), b"event: done\ndata: [DONE]\n\n"]


def call(name, *parts, arguments=None):
    return [event("step.start", index=0, step={"type": "thought"}), event("step.start", index=1, step={"type": "function_call", "id": "x1", "name": name, "arguments": arguments or {}}),
            *(event("step.delta", index=1, delta={"type": "arguments_delta", "arguments": part}) for part in parts), event("interaction.completed", interaction={"status": "requires_action", "usage": USAGE})]


class Fake:
    def __init__(self):
        self.status, self.pieces, self.asked, self.pause = 200, text("fine"), [], 0
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                body = self.rfile.read(int(self.headers["Content-Length"]))
                fake.asked.append((self.path, dict(self.headers), json.loads(body)))
                self.send_response(fake.status)
                self.send_header("Content-Type", "text/event-stream")
                self.end_headers()
                try:
                    for piece in fake.pieces:
                        time.sleep(fake.pause)
                        self.wfile.write(piece)
                        self.wfile.flush()
                except OSError:
                    pass

            def log_message(self, *_):
                pass
        self._server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self._server.daemon_threads = True
        threading.Thread(target=self._server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True).start()

    def model(self, timeout=5.0):
        return GeminiModel("not-a-key", "gemini-test", timeout, connect=lambda left: http.client.HTTPConnection("127.0.0.1", self._server.server_port, timeout=left))

    def close(self):
        self._server.shutdown()
        self._server.server_close()


@pytest.fixture
def gemini():
    fake = Fake()
    yield fake
    fake.close()


def test_a_text(gemini):
    gemini.pieces, seen = text("One", " two"), []
    answer = gemini.model().stream(PLAIN, seen.append)
    assert (answer.text, seen, answer.input_tokens, answer.output_tokens) == ("One two", ["One", " two"], 1200, 65)  # Thoughts are paid for, too.
    assert 0 < answer.first_ms <= answer.total_ms
    [(path, headers, body)] = gemini.asked
    assert path == "/v1beta/interactions?alt=sse" and headers["x-goog-api-key"] == "not-a-key" and "key" not in path
    assert body["store"] is False and body["stream"] is True and body["model"] == "gemini-test" and body["input"] == "What?" and "tools" not in body
    assert "temperature" not in body["generation_config"]


def test_the_last_look_comes_before_the_question(gemini):
    looks, model = [], gemini.model()

    def still():
        looks.append(len(gemini.asked))
        if len(looks) == 2:
            raise Ended()
    request = replace(PLAIN, still=still)
    assert model.complete(request) == "fine"
    with pytest.raises(Ended):
        model.complete(request)
    assert model.complete(request) == "fine" and looks == [0, 1, 1] and len(gemini.asked) == 2


@pytest.mark.parametrize("pieces", [
    call("get_item_details", '{"work":{"number":1,', '"title":""},"topic":"plot"}'), call("get_item_details", arguments={"work": {"number": 1, "title": ""}, "topic": "plot"})])
def test_a_tool(gemini, pieces):
    gemini.pieces = pieces
    answer = gemini.model().complete(choosing.request("第一部讲了个啥", CONTEXT, titles=False))
    assert choosing.read(answer) == choosing.GetItemDetails(tool="get_item_details", work=choosing.Pointer(number=1, title=""), topic="plot")
    body = gemini.asked[0][2]
    assert [tool["name"] for tool in body["tools"]] == list(choosing.NAMES) and body["generation_config"]["tool_choice"] == "any"
    assert "星门守卫" not in json.dumps(body, ensure_ascii=False)


@pytest.mark.parametrize("pieces", [
    call("run_sql", '{"query":"x"}'), call("chat", '{"about":'), call("chat", '{"tool":"undo_feedback"}'), text("I'd rather talk"), [*call("chat", '{"about":"other"}')[:-1]],
    [*call("chat", '{"about":"other"}')[:-1], *call("undo_feedback", '{"said":"x"}')], [event("error", error={"code": "gateway_timeout", "message": "secret"})], [b"data: nonsense\n\n"], []])
def test_no_tool_or_a_strange_one(gemini, pieces):
    gemini.pieces = pieces
    with pytest.raises(Unavailable):
        gemini.model().stream(choosing.request("第一部讲了个啥", CONTEXT))


@pytest.mark.parametrize("status", ["incomplete", "failed", "cancelled", "in_progress"])
def test_an_answer_that_did_not_end_well(gemini, status):
    gemini.pieces = text("half of", status=status)
    with pytest.raises(Unavailable, match="invalid"):
        gemini.model().stream(PLAIN)


@pytest.mark.parametrize(("status", "reason"), [(429, "busy"), (400, "refused"), (403, "refused"), (500, "refused"), (302, "refused")])
def test_a_refusal(gemini, status, reason):
    gemini.status = status
    with pytest.raises(Unavailable, match=reason):
        gemini.model().stream(PLAIN)
    assert len(gemini.asked) == 1  # Nothing is tried again, and no redirect is followed with the key.


def test_time_is_up_for_the_whole_answer(gemini):
    gemini.pieces, gemini.pause = text(*["word "] * 40), 0.05
    start = time.perf_counter()
    with pytest.raises(Unavailable, match="timeout"):
        gemini.model(timeout=0.4).stream(PLAIN)
    assert time.perf_counter() - start < 1.5


def test_the_address_is_fixed_and_the_key_stays_out_of_sight():
    model = GeminiModel("not-a-key", "gemini-test")
    assert HOST == "generativelanguage.googleapis.com" and "not-a-key" not in repr(model) and model.external
    for name in ("../x", "gemini-1?key=2", "http://example.com", ""):
        with pytest.raises(ValueError):
            GeminiModel("not-a-key", name)
