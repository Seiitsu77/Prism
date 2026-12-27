"""Questions in the conversation, over HTTP: they are answered, and the list, the conditions and the feedback stay."""
import json

import pytest

from app.agent import questions as q
from app.config import Settings
from app.main import create_app
from tests.agent import world
from tests.api.conftest import STORAGE

CHAT = "chat?include=agent"


@pytest.fixture
def talk(store, helpers):
    app = create_app(Settings(), engine=world.recommend, library=world.library(), clock=world.clock, store=store)
    return helpers.Api(app)


def everything(api, store):
    state = api.http.get("/api/v2/session?include=feedback").json()
    return state, store.history(api.http.cookies["prism_session"])


def ask(api, message, **overrides):
    """With the way in which it was answered."""
    return api.post(CHAT, {"request_id": f"q-{message}-{api.state['state_version']}", "state_version": api.state["state_version"],
                           "domain": api.state["filters"]["domain"], "message": message, "snapshot_id": api.state["snapshot_id"], **overrides}).json()


def test_the_conversation_that_was_reported(talk, store):
    """It ended in "推荐条件没有改动。想调整的话直接说……"."""
    assert talk.chat("推荐科幻或犯罪电影").json()["filters"] == {"domain": "movie", "themes": ["科幻", "犯罪"]}
    assert talk.chat("换成动漫频道").json()["filters"]["domain"] == "anime"
    assert talk.chat("换成电影频道").json()["filters"]["domain"] == "movie"
    before = everything(talk, store)
    answer = ask(talk, "复仇者联盟的最新电影是哪个")
    assert answer["reply"] not in (q.NOT_CHANGED, q.HELP, q.UNCLEAR)
    assert "没找到这个系列" in answer["reply"] and "联网才能确认" in answer["reply"] and "还没上映" in answer["reply"]
    assert answer["agent"]["tool"] == "answer_question" and answer["agent"]["scope"] == ["unknown", "needs_live_check"]
    assert everything(talk, store) == before


QUESTIONS = ["星门守卫最新的电影是哪部", "它讲什么", "第一部多长", "那第二部呢", "第一部和第二部有什么区别", "哪部更长", "为什么推荐第一部", "为什么推荐这些", "谢谢", "你是谁", "第一部是谁导演的",
             "星门守卫系列先看哪部", "归途是哪年的", "帮我找找星门守卫", "雾港来信在哪能看", "第十一部多长", "它呢", "《不存在》讲什么", "what is the first one about?", "how long is it?", "hello"]


def test_no_question_changes_anything(talk, store):
    talk.chat("来点电影")
    talk.feedback("save", "movie:demo:2")
    before = everything(talk, store)
    for message in QUESTIONS:
        body = talk.chat(message).json()
        assert body.pop("reply") and body == {k: v for k, v in before[0].items() if k != "feedback"}, message
        assert everything(talk, store) == before, message
    # And the conversation goes on as if nobody had asked.
    assert talk.chat("第一部看过了").json()["state_version"] == before[0]["state_version"] + 1


def test_it_means_the_work_that_was_talked_about(talk):
    talk.chat("来点电影")
    assert "128 分钟" in talk.chat("第一部多长").json()["reply"]
    assert "110 分钟" in talk.chat("那第二部呢").json()["reply"]
    assert "2014" in talk.chat("它是哪年的").json()["reply"]
    talk.chat("谢谢")
    saved = talk.chat("收藏它").json()
    assert saved["event_id"] and talk.http.get("/api/v2/session?include=feedback").json()["feedback"]["saved_item_keys"] == ["movie:demo:8"]
    # A change ends it. Nothing is guessed after that.
    assert "哪一部" in talk.chat("它多长").json()["reply"]


def test_it_is_forgotten_after_a_while(talk):
    talk.chat("来点电影")
    talk.chat("第二部多长")
    for message in ("谢谢", "你好", "哈哈"):
        talk.chat(message)
    assert "哪一部" in talk.chat("它是哪年的").json()["reply"]


def test_feedback_for_what_is_not_on_the_list_is_refused(talk, store):
    talk.chat("来点动漫")
    talk.chat("雾港来信讲什么")
    before = everything(talk, store)
    assert "不在当前列表" in talk.chat("收藏它").json()["reply"]
    assert everything(talk, store) == before


def test_several_works_are_asked_about_and_not_picked_from(talk):
    talk.chat("来点电影")
    assert "哪一部" in talk.chat("星门讲什么").json()["reply"]
    assert "哪一部" in talk.chat("它多长").json()["reply"]  # Still several.
    assert "第几个" in talk.chat("收藏它").json()["reply"]


def test_a_copy_of_a_question_gets_the_same_answer(talk):
    talk.chat("来点电影")
    first, again = (talk.chat("第一部多长", request_id="same").json() for _ in range(2))
    assert first == again
    assert talk.chat("第二部多长", request_id="same").status_code == 409
    talk.chat("第二部多长")
    assert talk.chat("第一部多长", request_id="same").json() == first


def test_how_it_was_answered_is_only_said_on_request(talk):
    talk.chat("来点电影")
    assert "agent" not in talk.chat("第一部多长").json()
    assert ask(talk, "第一部讲什么")["agent"] == {"tool": "get_item_details", "source": "template", "scope": ["catalogue"], "route": "rules"}
    assert ask(talk, "换成动漫")["agent"]["tool"] == "recommend"
    assert ask(talk, "呜啦啦啦")["agent"]["tool"] == "ask_user"


def test_an_old_page_still_asks_about_what_it_shows(talk):
    first = talk.chat("来点电影").json()
    talk.recommend({"domain": "movie", "themes": ["喜剧"]})
    assert first["items"][0]["title"] in talk.chat("第一部多长", snapshot_id=first["snapshot_id"]).json()["reply"]


def test_nobody_can_ask_about_the_list_of_somebody_else(talk, helpers):
    mine = talk.chat("来点电影").json()
    other = helpers.Api(talk.http.app)
    other.chat("来点动漫")
    assert other.chat("第一部多长", snapshot_id=mine["snapshot_id"]).status_code == 404


def test_without_a_list_there_is_nothing_to_point_at(talk):
    assert "还没有作品" in talk.chat("第一部多长").json()["reply"]
    assert "还没有作品" in talk.chat("它讲什么").json()["reply"]
    assert "2001" in talk.chat("雾港来信是哪年的").json()["reply"]


def test_relaxing_a_limit_asks_first(talk):
    """From the trial patch. "放宽" does not say by how much."""
    before = talk.recommend({"domain": "movie", "themes": ["悬疑"], "max_minutes": 100}).json()
    answer = talk.chat("放宽片长限制").json()
    assert answer["state_version"] == before["state_version"] and "100 分钟" in answer["reply"]
    assert talk.chat("好").json()["filters"] == {"domain": "movie", "themes": ["悬疑"]}
    assert "悬疑" in talk.chat("放宽片长限制").json()["reply"]
    assert talk.chat("不用").json()["filters"]["themes"] == ["悬疑"]


def test_nothing_that_was_typed_is_kept_or_logged(talk, store, caplog):
    caplog.set_level("INFO")
    talk.chat("来点电影")
    for message in ("复仇者联盟的最新电影是哪个", "帮我找找绝密片名甲", "绝密片名甲讲什么"):
        talk.chat(message)
    written = "\n".join(r.getMessage() for r in caplog.records if r.name.startswith("prism"))
    assert "tool_call" in written and not any(word in written for word in ("复仇者", "绝密", "星门", "movie:demo"))
    if STORAGE == "memory":
        record = next(iter(store._sessions.values()))
        kept = json.dumps([answer.body for _, answer in record.answers.values()] + [record.state.offer], ensure_ascii=False)
        assert "复仇者" not in kept and "绝密" not in kept
