"""Questions that are told without a model, in all modes. app/agent/asking.py"""
import pytest

from app.agent import asking
from app.agent.intents import CompareIntent, DetailsIntent, ExplainIntent, IntentContext, KnowledgeIntent, LookupIntent, TalkIntent, WorkRef
from app.agent.rules import RuleIntentParser
from app.schemas import make_filters

TITLES = ("星门守卫", "雾港来信", "Quiet Harbor")


def ask(message, focus=(), titles=TITLES):
    return asking.read(message, IntentContext(make_filters("movie", ["科幻"]), titles, (), tuple(focus)))


def at(place):
    return WorkRef(ordinal=place)


@pytest.mark.parametrize("message, subject, domain", [
    ("复仇者联盟的最新电影是哪个", "复仇者联盟", "movie"), ("最新的复仇者联盟电影是哪部？", "复仇者联盟", "movie"), ("复仇者联盟最新一部叫什么", "复仇者联盟", None),
    ("请问复仇者联盟系列最新的是哪一部呀", "复仇者联盟", None), ("复仇者联盟还有续集吗", "复仇者联盟", None), ("复仇者联盟出新的了吗", "复仇者联盟", None),
    ("《复仇者联盟》最新的电影是什么", "复仇者联盟", "movie"), ("星门守卫最新的是哪部", "星门守卫", None),
    ("what's the latest avengers movie?", "avengers", "movie"), ("what is the newest movie in the avengers series", "avengers", "movie"),
    ("which avengers movie is the latest", "avengers", "movie"), ("is there a new avengers movie", "avengers", "movie"),
])
def test_what_is_the_latest(message, subject, domain):
    assert ask(message) == KnowledgeIntent(topic="latest", subject=subject, domain=domain)


@pytest.mark.parametrize("message, topic, subject", [
    ("流浪地球是谁导演的", "people", "流浪地球"), ("谁导演了流浪地球", "people", "流浪地球"), ("who directed inception", "people", "inception"),
    ("流浪地球讲什么", "plot", "流浪地球"), ("what is inception about", "plot", "inception"), ("星际穿越多长", "length", "星际穿越"), ("how long is inception", "length", "inception"),
    ("流浪地球什么时候上映的", "year", "流浪地球"), ("when does dune 3 come out", "year", "dune 3"), ("流浪地球好看吗", "rating", "流浪地球"), ("流浪地球票房多少", "other", "流浪地球"),
    ("复仇者联盟先看哪部", "order", "复仇者联盟"), ("复仇者联盟有几部", "order", "复仇者联盟"), ("星门守卫系列先看哪部", "order", "星门守卫"),
    ("星门守卫：新纪元上映了吗", "year", "星门守卫:新纪元"),
])
def test_about_a_name(message, topic, subject):
    found = ask(message)
    assert isinstance(found, KnowledgeIntent) and (found.topic, found.subject) == (topic, subject)


@pytest.mark.parametrize("message, place, topic", [
    ("第二部讲什么", 2, "plot"), ("第一个多长？", 1, "length"), ("第一部多长", 1, "length"), ("第三部评分多少", 3, "rating"), ("第二部好看吗", 2, "rating"), ("介绍一下第一部", 1, "overview"),
    ("第二部怎么样", 2, "overview"), ("谢谢，那第二部讲什么？", 2, "plot"), ("第一部什么时候上映", 1, "year"), ("第一部在哪里能看", 1, "where"), ("最后一部讲什么", -1, "plot"),
    ("那第三部呢", 3, "same"), ("what about the third one?", 3, "same"), ("what is the second one about?", 2, "plot"), ("how long is the first one", 1, "length"),
    ("is the last one any good", -1, "rating"), ("tell me about number 2", 2, "overview"), ("when did the first one come out", 1, "year"),
])
def test_about_a_place_on_the_list(message, place, topic):
    assert ask(message) == DetailsIntent(work=at(place), topic=topic)


def test_about_a_listed_title_or_it():
    assert ask("雾港来信是谁演的") == DetailsIntent(work=WorkRef(title="雾港来信"), topic="people")
    assert ask("它是哪年的") == ask("这部是哪年的") == ask("what year is it from") == DetailsIntent(work=WorkRef(), topic="year")
    assert ask("第一部有续集吗") == KnowledgeIntent(topic="latest", work=at(1))


def test_only_goes_on_if_something_was_talked_about():
    assert ask("多长？", ["雾港来信"]) == DetailsIntent(work=WorkRef(), topic="length")
    assert ask("那第九码头呢", ["雾港来信"]) == DetailsIntent(work=WorkRef(title="第九码头"), topic="same")
    assert ask("哪部更短", ["雾港来信", "第九码头"]) == CompareIntent(topic="length")
    for message in ("多长？", "那第九码头呢", "哪部更短", "那动漫呢"):
        assert ask(message) is None
    assert ask("那动漫呢", ["雾港来信"]) is ask("多长都行", ["雾港来信"]) is None


@pytest.mark.parametrize("message, works, topic", [
    ("第一部和第三部有什么区别", (at(1), at(3)), "overview"), ("第一和第二部哪个更短", (at(1), at(2)), "length"), ("比较一下前两部", (at(1), at(2)), "overview"),
    ("这两部有什么不同", (), "overview"), ("compare the first and the second one", (at(1), at(2)), "overview"), ("第二部比第一部好看吗", (at(2), at(1)), "better"),
    ("which one is shorter, the first or the second?", (at(1), at(2)), "length"), ("第一部和第二部先看哪部", (at(1), at(2)), "better"),
    ("《甲之城》和《乙之城》哪个新", (WorkRef(title="甲之城"), WorkRef(title="乙之城")), "year"), ("第一部和第九码头哪个更长", (at(1), WorkRef(title="第九码头")), "length"),
])
def test_comparing(message, works, topic):
    assert ask(message) == CompareIntent(works=works, topic=topic)


@pytest.mark.parametrize("message, work", [
    ("为什么推荐第二部", at(2)), ("为什么给我推荐这部电影", WorkRef()), ("第一部的推荐理由是什么", at(1)), ("why did you recommend the first one?", at(1)), ("第一部为什么适合我", at(1)),
    ("为什么推荐这些", None), ("你是根据什么推荐的", None), ("推荐的依据是什么", None), ("why these?", None),
])
def test_why(message, work):
    assert ask(message) == ExplainIntent(work=work)


# The first five are from the trial patch, whose page these open a search in.
@pytest.mark.parametrize("message, query, domain", [
    ("帮我找找复仇者联盟的电影", "复仇者联盟", "movie"), ("找找电影《回声》", "回声", "movie"), ("帮我搜一下《悬疑》", "悬疑", None), ("搜 Echo Bay", "Echo Bay", None), ("找找回声", "回声", None),
    ("片库里有星际穿越吗", "星际穿越", None), ("有没有流浪地球这部电影", "流浪地球", "movie"), ("do you have Echo Bay", "Echo Bay", None), ("search for echo bay", "echo bay", None),
])
def test_looking_for_a_title(message, query, domain):
    assert ask(message) == LookupIntent(query=query, domain=domain)


@pytest.mark.parametrize("message, about", [
    ("你好", "greeting"), ("hello!", "greeting"), ("谢谢啦～", "thanks"), ("thank you so much", "thanks"), ("你是谁", "identity"), ("are you a bot?", "identity"), ("你能做什么", "abilities"),
    ("你会不会记住我说的话", "privacy"), ("你会保存我的聊天记录吗？", "privacy"), ("我说的话会被保存吗", "privacy"), ("你记得我的什么信息", "privacy"), ("我的隐私会泄露吗", "privacy"),
    ("Do you store my messages?", "privacy"), ("are my chats saved?", "privacy"), ("what do you know about me", "privacy"),
    ("好的", "ack"), ("ok", "ack"), ("晚安", "bye"), ("太棒了", "praise"), ("哈哈哈", "praise"),
])
def test_small_talk(message, about):
    assert ask(message) == TalkIntent(about=about)


# Instructions, talk about instructions, and wishes that some words of a question are in.
NOT_QUESTIONS = """推荐科幻或犯罪电影|换成动漫频道|换成电影频道|最新的动漫|最近有什么新片|第二部看过了吗？|第二部看过了|收藏第一个|怎么撤销？|撤销是什么意思？|动漫频道有什么
现在是动漫还是电影|找找科幻电影|放宽片长限制|找找90分钟以内的电影|找一部喜剧|帮我找找轻松的电影|搜《片名》并点赞|找找12集以内的动漫|有没有悬疑动漫|来点悬疑的|什么电影好看|为什么都是动漫？换成电影
为什么老是推荐恐怖片|第二部不错|the second one is good|不要恐怖片|今天有点累|第二部看过了，来点悬疑的|评分八分以上的科幻电影|某某导演的科幻电影|第一部没那么喜欢|片长限制怎么取消|怎么换成动漫？|想看完第二部
推荐一部类似第一部的|90分钟以内的喜剧|多长都行|不限片长|要最多多少分钟|有没有好看的电影|find me a comedy|show me something funny|any good sci-fi movies?|换成最新的电影|推荐最新的科幻电影|第二部收藏了吗|雾港来信|有什么推荐|那电影呢"""


@pytest.mark.parametrize("message", [m for line in NOT_QUESTIONS.split("\n") for m in line.split("|")])
def test_what_is_not_for_certain_a_question(message):
    assert ask(message) is None
    assert ask(message, ["雾港来信"]) is None


def test_no_question_out_of_anything_long_or_odd():
    for message in ("搜" + "甲" * 121, "《》讲什么" * 30, "？", "。。。", "  ", "第零部讲什么", "搜\x00甲乙"):
        assert ask(message) is None or not isinstance(ask(message), LookupIntent)


@pytest.mark.parametrize("message", ["收藏第二部", "第二部看过了", "跳过第一部", "撤销", "换成动漫", "来点悬疑的", "120分钟以内", "不要恐怖片"])
def test_instructions_are_never_taken_for_questions(message):
    assert RuleIntentParser().parse(message, IntentContext(make_filters("movie", ["科幻"]), TITLES, ())).kind != "clarify"
    assert ask(message) is None and ask(message, ["雾港来信"]) is None


def test_the_language_of_the_answer():
    assert [asking.language(m) for m in ("这部多长", "Quiet Harbor 讲什么", "how long is it", "???")] == ["zh", "zh", "en", "zh"]
    assert asking.language("compare 雾港来信 and 第九码头") == asking.language("what is 《讲故事的人》 about") == asking.language("is 讲故事的人 long", ("讲故事的人",)) == "en"
