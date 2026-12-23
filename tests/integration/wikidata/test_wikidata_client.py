"""How the client deals with whatever a server, or the network, may do. Nothing here leaves this computer."""
import gzip
import http.client
import json
import socket
import ssl
import threading
import time
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from email.utils import format_datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.error import URLError

import pytest

from app.wikidata.client import Answer, Client, Stopped, TooMuch, Unusable, send

GOOD = Answer(200, {}, b'{"fine": 1}')


def client(*answers, **options):
    """A client that gets these answers, one per request. The last one repeats."""
    asked, slept = [], []

    def scripted(url, headers, timeout):
        asked.append((url, headers, timeout))
        answer = answers[min(len(asked), len(answers)) - 1]
        if isinstance(answer, BaseException):
            raise answer
        return answer
    made = Client("Test/1 (https://prism.test)", send=scripted, sleep=slept.append, clock=lambda: sum(slept),
                  jitter=lambda: 0.25, **options)
    made.asked, made.slept = asked, slept
    return made


def get(made, read=lambda data: data):
    return made.get("https://wikidata.test/", read)


def error(code):
    return Answer(200, {"Retry-After": "5"}, json.dumps({"error": {"code": code, "info": "secret detail"}}).encode())


@pytest.mark.parametrize("problem", [
    Answer(429, {}, b""), *(Answer(status, {}, b"<html>") for status in (500, 502, 503, 504)),
    TimeoutError(), URLError(TimeoutError()), URLError(socket.gaierror()), ConnectionResetError(),
    http.client.IncompleteRead(b"{"), http.client.RemoteDisconnected(), http.client.BadStatusLine("x"),
    Answer(200, {}, b'{"entities": {"Q1": '), Answer(200, {}, b""), Answer(200, {}, b"<html>busy</html>"),
    Answer(200, {}, b"[]"), Answer(200, {}, b"null"), Answer(200, {}, b'{"a": NaN}'), Answer(200, {}, b"\xff\xfe"),
    Answer(200, {}, b"[" * 100_000), Answer(200, {"Content-Encoding": "gzip"}, gzip.compress(GOOD.body)[:-9]),
    Answer(200, {"Content-Encoding": "gzip"}, GOOD.body),
    # What the query service sends when time runs out in the middle of a result.
    Answer(200, {}, b'{"results": {"bindings": [ {"item"\njava.util.concurrent.TimeoutException\n'),
    error("ratelimited"), error("readonly"), error("internal_api_error_DBQueryError"),
], ids=lambda value: repr(value)[:80])
def test_what_may_pass_is_tried_again_after_longer_and_longer_pauses(problem):
    made = client(problem, problem, problem, GOOD)
    assert get(made) == {"fine": 1}
    waits = made.slept
    given = 5 if isinstance(problem, Answer) and "Retry-After" in problem.headers else 0
    assert waits == [max(given, pause) + 0.25 for pause in (1, 2, 4)]
    made = client(problem)
    with pytest.raises(Stopped, match="5 attempts failed"):
        get(made)
    assert len(made.asked) == 5


def test_it_gives_up_after_the_attempts_that_were_allowed():
    for attempts in (1, 3):
        made = client(Answer(503, {}, b""), attempts=attempts)
        with pytest.raises(Stopped, match=f"{attempts} attempts failed, the last one with HTTP 503"):
            get(made)
        assert len(made.asked) == attempts


@pytest.mark.parametrize("problem, message", [
    (Answer(401, {}, b""), "refuses access .HTTP 401"), (Answer(403, {"Retry-After": "1"}, b""), "refuses access .HTTP 403"), (Answer(404, {}, b""), "HTTP 404"),
    (Answer(301, {"Location": "https://elsewhere.test"}, b""), "HTTP 301"), (Answer(400, {}, b""), "HTTP 400"),
    (Answer(204, {}, b""), "HTTP 204"), (error("no-such-entity"), "no-such-entity"), (error("badvalue"), "badvalue"),
    (error("evil\x1b[31m code"), "unknown"), (Answer(200, {}, b'{"error": "text"}'), "unknown"),
    (URLError(ssl.SSLCertVerificationError()), "certificate"), (ssl.SSLCertVerificationError(), "certificate"),
], ids=lambda value: repr(value)[:80])
def test_a_refusal_is_never_tried_again(problem, message):
    made = client(problem, GOOD)
    with pytest.raises(Stopped, match=message) as stopped:
        get(made)
    assert (len(made.asked), made.slept) == (1, [])
    assert "secret detail" not in str(stopped.value)


def test_the_server_decides_how_long_to_wait():
    soon = format_datetime(datetime.now(timezone.utc) + timedelta(seconds=100), usegmt=True)
    past = format_datetime(datetime.now(timezone.utc) - timedelta(days=1), usegmt=True)
    for given, low, high in (("30", 30, 30), (" 7 ", 7, 7), (soon, 95, 101), (past, 1, 1), ("0", 1, 1), ("-5", 1, 1),
                             ("nonsense", 1, 1), ("1.5", 1, 1), ("", 1, 1), ("900", 900, 900)):
        made = client(Answer(429, {"Retry-After": given}, b""), GOOD)
        assert get(made) == {"fine": 1}
        assert low <= made.slept[0] - 0.25 <= high, given


def test_it_does_not_wait_for_hours_and_does_not_ask_early_either():
    made = client(Answer(429, {"Retry-After": "901"}, b""), GOOD)
    with pytest.raises(Stopped, match="asks to wait 901 seconds"):
        get(made)
    assert (len(made.asked), made.slept) == (1, [])


def test_servers_that_are_behind_get_more_patience_but_not_forever():
    made = client(*[error("maxlag")] * 40, GOOD)
    assert get(made) == {"fine": 1}  # Far more often than --attempts.
    assert made.slept == [5.0] * 40
    made = client(error("maxlag"))
    with pytest.raises(Stopped, match="behind .maxlag. for 1800 seconds"):
        get(made)
    assert sum(made.slept) == 1800


def test_requests_keep_their_distance_and_say_who_sends_them():
    made = client(GOOD, interval=2.0, timeout=12)
    for _ in range(3):
        get(made)
    assert made.slept == [2.0, 2.0] and len(made.asked) == 3
    assert made.asked[0][1:] == ({"User-Agent": "Test/1 (https://prism.test)", "Accept-Encoding": "gzip",
                                  "Accept": "application/json"}, 12)


def test_an_answer_that_makes_no_sense_counts_as_a_failure():
    def read(data):
        raise Unusable("no entries")
    with pytest.raises(Stopped, match="5 attempts failed, the last one with an unusable answer .no entries."):
        get(client(GOOD), read)


# Against a real server on this computer.


@contextmanager
def server(handle):
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def do_GET(self):
            handle(self)
            self.close_connection = True

        def log_message(self, *args):
            pass
    running = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    running.daemon_threads = True
    threading.Thread(target=running.serve_forever, daemon=True).start()
    try:
        yield f"http://127.0.0.1:{running.server_port}/"
    finally:
        running.shutdown()
        running.server_close()


def reply(status, body=b"", **headers):
    def handle(request):
        request.send_response(status)
        for name, value in {"Content-Length": str(len(body)), **headers}.items():
            request.send_header(name.replace("_", "-"), value)
        request.end_headers()
        request.wfile.write(body)
    return handle


@pytest.mark.parametrize("status", [200, 301, 403, 429, 503])
def test_every_status_is_an_answer_and_no_redirect_is_followed(status):
    paths, answering = [], reply(status, b"x" * 200_000, Retry_After="7", Location="/other")
    with server(lambda request: (paths.append(request.path), answering(request))) as url:
        answer = send(url, {"User-Agent": "Test/1"}, 5)
    assert paths == ["/"]
    assert (answer.status, answer.headers.get("retry-after"), len(answer.body)) == (status, "7", 200_000)


def test_a_compressed_answer_is_read():
    with server(reply(200, gzip.compress(GOOD.body), Content_Encoding="gzip")) as url:
        assert Client("Test/1").get(url, lambda data: data) == {"fine": 1}


@pytest.mark.parametrize("headers", [{"Content_Length": "5000"}, {"Transfer_Encoding": "chunked"}])
def test_a_connection_that_breaks_off_is_no_answer(headers):
    with server(reply(200, b'{"entities": {', **headers)) as url:
        made = Client("Test/1", attempts=2, interval=0, sleep=lambda seconds: None)
        with pytest.raises(Stopped, match="2 attempts failed"):
            made.get(url, lambda data: data)


def test_an_answer_that_trickles_in_is_cut_off():
    def trickle(request):
        request.send_response(200)
        request.send_header("Content-Length", "100000")
        request.end_headers()
        try:
            for _ in range(150):  # For three seconds.
                request.wfile.write(b" ")
                time.sleep(0.02)
        except OSError:
            pass
    with server(trickle) as url:
        begin = time.monotonic()
        with pytest.raises(TimeoutError):
            send(url, {}, 0.4)
        assert time.monotonic() - begin < 2


def test_silence_and_a_closed_port_are_no_answers():
    with server(lambda request: time.sleep(1)) as url:
        with pytest.raises(OSError):
            send(url, {}, 0.2)
    with pytest.raises(OSError):
        send(url, {}, 1)


# What is noted about each attempt, and when a smaller request may help.


def test_every_attempt_is_noted_and_nothing_private_is():
    made, notes = client(ConnectionResetError(), Answer(503, {}, b"busy"), Answer(200, {}, b"{"), GOOD), []
    made.note = notes.append
    assert made.get("https://query.wikidata.org/sparql?query=secret", lambda data: data, what="candidates 1990-1999") == {"fine": 1}
    assert [note["problem"] for note in notes] == [
        "no complete answer (ConnectionResetError)", "HTTP 503", "not valid JSON, JSONDecodeError", None]
    assert [note["bytes"] for note in notes] == [0, 4, 1, len(GOOD.body)]
    assert all(note["what"] == "candidates 1990-1999" and note["host"] == "query.wikidata.org" for note in notes)
    assert not any(word in str(notes) for word in ("secret", "prism.test"))


def test_the_time_an_attempt_took_does_not_include_the_wait_before_it():
    now, notes = [0.0], []

    def send(url, headers, timeout):
        now[0] += 3
        return GOOD
    made = Client("Test/1 (x)", interval=2.0, send=send, sleep=lambda s: now.__setitem__(0, now[0] + s), clock=lambda: now[0])
    made.note = notes.append
    for _ in range(3):
        get(made)
    assert [note["seconds"] for note in notes] == [3, 3, 3] and now[0] == 9 + 2 * 2.0


@pytest.mark.parametrize("failure, helps", [
    (Answer(500, {}, b""), True), (Answer(502, {}, b""), True), (Answer(504, {}, b""), True), (TimeoutError(), True),
    (URLError(TimeoutError()), True), (Answer(200, {}, b'{"results": {"bindings": [\n java.util.concurrent.TimeoutException'), True),
    (ConnectionResetError(), False), (URLError(OSError()), False), (Answer(429, {}, b""), False), (Answer(200, {}, b"[]"), False),
])
def test_when_a_smaller_request_may_help(failure, helps):
    made = client(failure, attempts=4)
    with pytest.raises(TooMuch if helps else Stopped) as caught:
        made.get("https://query.wikidata.org/sparql", lambda data: data, patience=2)
    assert (type(caught.value), len(made.asked)) == ((TooMuch, 2) if helps else (Stopped, 4))
    with pytest.raises(Stopped) as caught:  # Unless the request cannot be made any smaller.
        get(client(failure, attempts=4))
    assert type(caught.value) is Stopped


def test_other_failures_in_between_do_not_count_as_too_much():
    made = client(Answer(500, {}, b""), ConnectionResetError(), Answer(500, {}, b""), attempts=9)
    with pytest.raises(TooMuch):
        made.get("https://query.wikidata.org/sparql", lambda data: data, patience=2)
    assert len(made.asked) == 3
