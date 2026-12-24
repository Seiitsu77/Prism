"""Messages that talk about an action must leave the session exactly as it was."""
import pytest

from app.agent.hybrid import HybridIntentParser
from app.agent.local_model import Unavailable
from app.agent.questions import NOT_UNDONE, TWO_STEPS, cannot_filter, only_upper_limits
from app.agent.rules import RuleIntentParser
from app.engine.fake import FakeEngine

REPORTED = [
    "撤销是什么意思？", "怎么撤销？", "可以撤销吗？", "我想知道如何撤销", "别把第二部标成看过", "第一部不需要收藏",
]
UNDO = [
    "撤销按钮在哪", "撤销失败了", "刚才撤销了", "你把我的收藏撤销了", "撤销之后会恢复吗", "为啥不能撤销", "还能撤销么",
    "别急着撤销", "不用撤销", "我没点错", "是不是点错了", "如果撤销了会怎样", "撤销，算了不用了",
]
FEEDBACK = [
    "第二部看过了吗？", "第二部看过了吧？", "第二部看过了，对吗", "第二部我好像看过", "第二部可能看过了", "第二部看到一半",
    "第二部快看完了", "想看完第二部", "等我看完第二部再说", "我朋友看过第二部", "我妈喜欢第一部", "谁说我看过第二部",
    "我没说第二部看过了", "“第二个看过了”是什么意思", "如果第二部看过了会怎样", "第二部看过了，开玩笑的", "第二部看过了，先别记",
    "第二部怎么收藏", "第二部能收藏吗", "第二部值得收藏吗", "收藏第二部会怎样", "第二部先别收藏", "不是让你收藏第二部",
    "第一部没那么喜欢", "不是不喜欢第一部", "别跳过第二部", "跳过第二部是什么效果", "第二部跳过之后还能找回来吗",
    "标记看过有什么好处", "看过了会影响推荐吗",
]
SEARCH = [
    "怎么换成动漫？", "可以换成动漫吗？", "换成动漫会怎样", "如果换成动漫，主题还在吗", "别换成动漫", "没必要换成动漫",
    "我又没说要看动漫", "刚才换成动漫了", "现在是动漫还是电影", "动漫频道有什么", "悬疑是什么意思", "悬疑和推理有什么区别",
    "悬疑片是不是都很吓人", "不想要悬疑", "讨厌悬疑片", "恐怖片太多了", "不要90分钟以内的", "为什么限制120分钟", "片长限制怎么取消", "不限片长是什么意思",
    "第二部电影好看吗？", "第二部电影不错", "第二部电影讲的什么", "这部电影评分多少", "为什么推荐第二部电影", "推荐的依据是什么",
]

# Quoted, reported or supposed, with or without English around it.
SHOWN = [
    "“收藏第二部”", "“撤销”", "`撤销`", "“第二部看过了”，这是模板", "Template: 收藏第二部", "he said 收藏第二部", "my friend told me 第二部看过了",
    "if I said 收藏第二部", "what if I 撤销", "don't 撤销", "please do not 收藏第二部", "what does 撤销 mean", "I want to 看完第二部", "my friend 看过第二部",
]

# What no filter can hold, next to things that one can: a search for the rest would look like an answer to all of it.
CONDITIONS = {
    "换成2015年之后上映的电影": cannot_filter("year"), "只看2015年之后的": cannot_filter("year"), "最新的动漫": cannot_filter("year"),
    "评分八分以上的科幻电影": cannot_filter("rating"), "不限年份，评分高的电影": cannot_filter("rating"), "国产科幻电影": cannot_filter("place"),
    "来点日本动漫": cannot_filter("place"), "某某导演的科幻电影": cannot_filter("people"), "某某主演的电影，90分钟以内": cannot_filter("people"),
    "至少90分钟的科幻电影": only_upper_limits("分钟"), "90分钟以上的电影": only_upper_limits("分钟"), "换成24集以上的动漫": only_upper_limits("集"),
}

# Feedback and a search at once. Either half alone would be carried out.
TWO_AT_ONCE = [
    "第二部看过了，来点悬疑的", "第二部看过了 来点悬疑的", "第二部看过了，推荐2015年以后的", "第二部看过了，不要恐怖的", "收藏第二部，换成动漫", "换成动漫，顺便收藏第二部", "看过了，换成动漫",
    "上一部很喜欢，再来点科幻电影",
]


class NoModel:
    def propose(self, message):
        raise Unavailable("unreachable")


class Watched:
    """A session with one saved item, so a stray undo has something to destroy."""

    def __init__(self, make_app, store, helpers, **settings):
        self.engine_calls = 0
        fake, self.store = FakeEngine(), store

        def engine(**kwargs):
            self.engine_calls += 1
            return fake(**kwargs)

        self.api = helpers.Api(make_app(engine=engine, **settings))
        self.api.chat("想看心理博弈类电影，两小时以内")
        self.saved = self.api.feedback("save", "movie:demo:1").json()["event_id"]

    def everything(self):
        return (self.api.session().json(), self.api.http.get("/api/v2/session?include=feedback").json(),
                self.store.history(self.api.http.cookies["prism_session"]), self.engine_calls)


@pytest.fixture
def watched(make_app, store, helpers):
    return Watched(make_app, store, helpers)


@pytest.fixture(params=[RuleIntentParser, lambda: HybridIntentParser(NoModel())], ids=["rules", "hybrid"])
def either(request, make_app, store, helpers):
    """The same session with either parser. The hybrid one has to manage without its model."""
    return Watched(make_app, store, helpers, parser=request.param())


@pytest.mark.parametrize("message", REPORTED + UNDO + FEEDBACK + SEARCH + SHOWN)
def test_nothing_changes(watched, message):
    before = watched.everything()
    response = watched.api.chat(message)
    assert response.status_code == 200
    body = response.json()
    assert "event_id" not in body and body.pop("reply")
    assert body == before[0]
    assert watched.everything() == before


def test_a_whole_conversation_of_them_leaves_the_real_command_working(watched, helpers):
    before = watched.everything()
    for message in REPORTED + UNDO + FEEDBACK + SEARCH + SHOWN:
        watched.api.chat(message)
    assert watched.everything() == before
    assert watched.api.chat("第二部看过了").json()["state_version"] == before[0]["state_version"] + 1
    assert helpers.keys(watched.api.session()) == ["movie:demo:1"]
    assert helpers.keys(watched.api.chat("撤销")) == ["movie:demo:1", "movie:demo:2"]
    assert [e["event_id"] for e in sync_state(watched)[2]] == [watched.saved]


def test_undo_that_names_other_feedback_asks(watched):
    before = watched.everything()
    assert "收藏" in watched.api.chat("撤销看过").json()["reply"]
    assert watched.everything() == before
    assert "event_id" in watched.api.chat("撤销刚才的收藏").json()


def sync_state(watched):
    state = watched.api.http.get("/api/v2/session?include=feedback").json()
    return state["state_version"], state["feedback"]["saved_item_keys"], state["feedback"]["active_events"]


@pytest.mark.parametrize("message", ["撤销，算了", "撤销，刚才说错了", "撤销，开玩笑的", "撤销，不对"])
def test_an_undo_taken_back_afterwards_does_nothing(watched, message):
    before, everything = sync_state(watched), watched.everything()
    assert before[1] == ["movie:demo:1"] and [e["event_id"] for e in before[2]] == [watched.saved]
    response = watched.api.chat(message).json()
    assert response["reply"] == NOT_UNDONE and "event_id" not in response
    assert sync_state(watched) == before
    assert watched.everything() == everything


@pytest.mark.parametrize("message", ["算了，撤销吧", "撤销", "撤销，点错了"])
def test_an_undo_that_stands_is_carried_out(watched, message):
    version, _, _ = sync_state(watched)
    assert "event_id" in watched.api.chat(message).json()
    assert sync_state(watched) == (version + 1, [], [])


@pytest.mark.parametrize(("message", "question"), [*CONDITIONS.items(), *((message, TWO_STEPS) for message in TWO_AT_ONCE)])
def test_nothing_is_done_by_half(either, message, question):
    before = either.everything()
    response = either.api.chat(message)
    assert response.status_code == 200
    body = response.json()
    assert "event_id" not in body and body.pop("reply") == question
    assert {"state_version", "snapshot_id", "filters", "items"} <= set(body) and body == before[0]
    assert either.everything() == before


@pytest.mark.parametrize("message", ["不限年份，换成动漫", "换成动漫，评分无所谓", "换成动漫，哪个国家都行", "不限导演的动漫"])
def test_a_waived_condition_does_not_stop_the_search(either, message):
    [before, *_, calls] = either.everything()
    body = either.api.chat(message).json()
    assert body["filters"]["domain"] == "anime" and body["state_version"] == before["state_version"] + 1
    assert body["snapshot_id"] != before["snapshot_id"] and either.engine_calls == calls + 1


def test_one_step_after_the_other_works(either, helpers):
    before = either.everything()[0]
    for message in TWO_AT_ONCE:
        either.api.chat(message)
    recorded = either.api.chat("第二部看过了").json()
    assert recorded["event_id"] and recorded["state_version"] == before["state_version"] + 1
    assert helpers.keys(either.api.session()) == ["movie:demo:1"]
    changed = either.api.chat("换成动漫").json()
    assert changed["filters"]["domain"] == "anime" and changed["state_version"] == before["state_version"] + 2


def test_the_question_can_be_answered(either):
    """What a question suggests has to work."""
    either.api.chat("换成2015年之后上映的动漫")
    assert either.api.chat("科幻电影，120分钟以内").json()["filters"] == {"domain": "movie", "themes": ["科幻"], "max_minutes": 120}


def test_asking_twice_gives_the_same_answer(either):
    """A repeated request is replayed, questions too."""
    before = either.everything()
    first = either.api.chat("国产科幻电影", request_id="again")
    second = either.api.chat("国产科幻电影", request_id="again")
    assert first.json() == second.json() and either.everything() == before
