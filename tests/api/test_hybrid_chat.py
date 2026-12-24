"""Chat with the hybrid parser and a fake Ollama: what changes in the session, and what never does."""
import json
import threading
from pathlib import Path

import pytest

from app.agent.hybrid import HybridIntentParser
from app.agent.local_model import MODEL
from tests.agent.fake_ollama import FakeOllama, proposal

BRAINY = proposal([("心理博弈", "烧脑")])


@pytest.fixture
def ollama():
    fake = FakeOllama()
    yield fake
    fake.close()


@pytest.fixture
def app(make_app, ollama):
    return make_app(parser=HybridIntentParser(ollama.model()))


def page(api):
    """Everything that a question must leave as it is."""
    state = api.session().json()
    return {name: state[name] for name in ("state_version", "snapshot_id", "filters", "items")}


def test_from_anime_to_a_movie_and_back_to_the_list(api, helpers):
    start = api.chat("想看 12 集以内的心理博弈番").json()
    assert start["filters"] == {"domain": "anime", "themes": ["心理博弈"], "max_episodes": 12}
    film = api.chat("Same vibe, but make it a movie under two hours.").json()
    assert film["filters"] == {"domain": "movie", "themes": ["心理博弈"], "max_minutes": 119}
    assert helpers.keys(api.session()) == ["movie:demo:1", "movie:demo:2"]

    before = page(api)
    for message in ("我只是问如果收藏第二部会怎样", "只看 2020 年以后上映的电影", "he said 收藏第二部", "“收藏第二部”"):
        asked = api.chat(message)
        assert asked.status_code == 200 and "event_id" not in asked.json()
        assert page(api) == before
    assert "上映年份" in api.chat("只看 2020 年以后上映的电影").json()["reply"]

    saved = api.chat("收藏第二部").json()
    assert saved["event_id"] and saved["state_version"] == before["state_version"] + 1
    undone = api.chat("撤销").json()
    assert undone["event_id"] != saved["event_id"] and undone["items"] == before["items"]
    assert "没有可以撤销的反馈" in api.chat("撤销").json()["reply"]


def test_the_contract_flow_needs_no_model(make_app, ollama, sequential_ids, helpers):
    ollama.replies["/api/tags"] = (500, {}, {})
    api = helpers.Api(make_app(parser=HybridIntentParser(ollama.model()), new_id=sequential_ids))
    for step in json.loads((Path(__file__).parents[2] / "contracts/flow.json").read_text("utf-8")):
        if step["path"] == "chat":
            assert api.post("chat", step["request"]).json() == helpers.contract(step["response"])
        elif step["path"] != "session":
            assert api.post(step["path"], step["request"]).status_code == 200
    assert ollama.asked == []


def test_a_proposal_is_carried_out(api, ollama, helpers):
    ollama.says(BRAINY)
    answer = api.chat("来部烧脑的电影").json()
    assert answer["filters"] == {"domain": "movie", "themes": ["心理博弈"]}
    assert helpers.keys(api.session()) == ["movie:demo:1", "movie:demo:2"]
    # The question holds the message and nothing about the session.
    assert ollama.questions == [{"message": "来部烧脑的电影"}]
    api.chat("再来点烧脑的")
    sent = json.dumps(ollama.asked, ensure_ascii=False)
    cookie, snapshot = api.http.cookies["prism_session"], answer["snapshot_id"]
    assert not any(secret in sent for secret in (cookie, snapshot, "movie:demo", "倒数第七步", "弈局尽头", "chat-1", "request_id"))
    assert {"message": "来部烧脑的电影"} != ollama.questions[-1]


@pytest.mark.parametrize("answer", [
    lambda o: o.says(proposal([("恐怖", "可怕")])), lambda o: o.says(BRAINY | {"kind": "clarify"}), lambda o: o.says(BRAINY | {"kind": "feedback"}),
    lambda o: o.says(BRAINY | {"action": "save", "ordinal": 1}), lambda o: o.says("已收藏第二部。"), lambda o: o.says(BRAINY | {"other": ["机器人"]}),
    lambda o: o.replies.update({"/api/chat": (500, {}, {})}), lambda o: o.replies.update({"/api/tags": {"models": []}}),
    lambda o: o.replies.update({"/api/chat": (307, {"Location": "http://127.0.0.1:9/api/chat"}, {})}),
    lambda o: o.replies.update({"/api/tags": {"models": [{"name": MODEL, "digest": "d", "remote_host": "https://ollama.com"}]}}),
    lambda o: setattr(o, "loaded", None),
])
def test_whatever_goes_wrong_is_a_question(movies, ollama, answer):
    answer(ollama)
    before = page(movies)
    reply = movies.chat("来点烧脑的")
    assert reply.status_code == 200 and "event_id" not in reply.json()
    assert "没有改动推荐条件" in reply.json()["reply"]
    assert page(movies) == before


def test_a_repeated_request_is_not_asked_again(movies, ollama):
    ollama.says(BRAINY)
    body = {"request_id": "again", "state_version": 1, "domain": "movie", "message": "来点烧脑的", "snapshot_id": movies.state["snapshot_id"]}
    first = movies.post("chat", body)
    ollama.says(proposal(kind="clarify"))
    assert movies.post("chat", body).json() == first.json()
    assert first.json()["state_version"] == 2 and len(ollama.questions) == 1


def test_a_repeated_question_stays_a_question(movies, ollama):
    """The same request always has the same answer, also when the model is back."""
    ollama.replies["/api/chat"] = (500, {}, {})
    body = {"request_id": "again", "state_version": 1, "domain": "movie", "message": "来点烧脑的", "snapshot_id": movies.state["snapshot_id"]}
    first = movies.post("chat", body)
    ollama.says(BRAINY)
    assert movies.post("chat", body).json() == first.json()
    assert movies.post("chat", body | {"request_id": "new"}).json()["state_version"] == 2


def test_what_is_out_of_date_or_somebody_elses_is_not_asked(movies, app, ollama, helpers):
    ollama.says(BRAINY)
    other = helpers.Api(app)
    other.chat("想看心理博弈类电影")
    theirs = other.state["snapshot_id"]
    assert helpers.error_code(movies.chat("来点烧脑的", state_version=0)) == (409, "STALE_STATE")
    assert helpers.error_code(movies.chat("来点烧脑的", snapshot_id=theirs)) == (404, "SNAPSHOT_NOT_FOUND")
    assert ollama.questions == []


def test_a_change_during_the_wait_wins(movies, ollama, helpers):
    """Somebody taps a button while the model thinks. No lock keeps them from it, and the late answer is refused."""
    answer = {}

    def meanwhile(_):
        answer["tap"] = movies.http.post("/api/v2/feedback", json={
            "event_id": "tap", "state_version": 1, "action": "watched", "item_key": "movie:demo:1", "snapshot_id": movies.state["snapshot_id"]})
        return ollama_says
    ollama.says(BRAINY)
    ollama_says, ollama.replies["/api/chat"] = ollama.replies["/api/chat"], meanwhile
    body = {"request_id": "slow", "domain": "movie", "message": "来点烧脑的", "snapshot_id": movies.state["snapshot_id"]}
    assert helpers.error_code(movies.http.post("/api/v2/chat", json={**body, "state_version": 1})) == (409, "STALE_STATE")
    assert answer["tap"].status_code == 200
    assert (page(movies)["state_version"], helpers.keys(movies.session())) == (2, ["movie:demo:2"])
    # Nothing was recorded for it, so the same request may come again.
    ollama.says(BRAINY)
    assert movies.http.post("/api/v2/chat", json={**body, "state_version": 2}).json()["state_version"] == 3


def test_others_are_served_during_the_wait(movies, app, ollama, helpers):
    asked, done, slow = threading.Event(), threading.Event(), {}
    ollama.says(BRAINY)
    ready = ollama.replies["/api/chat"]
    ollama.replies["/api/chat"] = lambda _: asked.set() or done.wait(5) and ready
    waiting = threading.Thread(target=lambda: slow.update(answer=movies.chat("来点烧脑的")))
    waiting.start()
    assert asked.wait(5)
    other = helpers.Api(app)
    assert other.chat("想看心理博弈类电影").json()["state_version"] == 1  # Needs no model.
    assert other.chat("收藏第二部").json()["event_id"]
    busy = other.chat("来点烧脑的")  # Needs one, and does not queue for it.
    assert busy.status_code == 200 and "没有改动推荐条件" in busy.json()["reply"]
    assert "answer" not in slow
    done.set()
    waiting.join(5)
    assert slow["answer"].json()["state_version"] == 2
