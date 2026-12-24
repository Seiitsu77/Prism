"""Conditions that no filter can hold, and two requests in one message. Neither may be carried out by half.

The default rules and the hybrid parser share these checks. All sentences are made up.
"""
import itertools
import time

import pytest

from app.agent.hybrid import HybridIntentParser
from app.agent.intents import ClarifyIntent, FeedbackIntent, IntentContext, SearchIntent, UndoIntent
from app.agent.local_model import Unavailable
from app.agent.questions import HELP, NOT_RECORDED, NOT_UNDONE, ONLY_TWO_CHANNELS, TWO_STEPS, UNCLEAR, WHICH_CHANNEL, cannot_filter, only_upper_limits
from app.agent.rules import RuleIntentParser
from app.schemas import make_filters

ANIME = IntentContext(make_filters("anime", ["心理博弈"], 12), ("纸上迷宫", "风的刻度"))
MOVIE = IntentContext(make_filters("movie", ["心理博弈"], 120), ("倒数第七步", "弈局尽头", "Up"))


class NoModel:
    def propose(self, message):
        raise Unavailable("unreachable")


RULES, HYBRID = RuleIntentParser(), HybridIntentParser(NoModel())
BOTH = pytest.mark.parametrize("parser", [RULES, HYBRID], ids=["rules", "hybrid"])

UNSUPPORTED = [
    ("year", ["换成2015年之后上映的电影", "2015年以前的科幻电影", "只看2015年之后的", "上映时间不早于2015年的电影", "八十年代的电影", "近几年的科幻电影", "最新的动漫", "想看老电影", "不要2015年以前的电影"]),
    ("rating", ["评分八分以上的电影", "评分高一点的科幻电影", "口碑好的电影", "豆瓣高分悬疑片", "不看评分低的", "评分不低于8分的电影", "8分以上都可以", "推荐四星以上的电影"]),
    ("place", ["国产科幻电影", "韩国电影", "想看美国的科幻电影", "来点日本动漫", "国产动漫", "欧美的悬疑电影"]),
    ("people", ["某某导演的电影", "某某主演的科幻电影", "推荐某某演的电影", "女导演拍的电影", "想看某个演员的电影"]),
    ("language", ["中文配音的动漫", "国语的科幻电影"]), ("award", ["得过奖项的电影"]), ("popularity", ["经典科幻", "冷门的悬疑电影"]),
    ("source", ["漫画改编的动漫"]), ("audience", ["适合孩子看的动漫"]), ("platform", ["能免费看的电影"]), ("status", ["已完结的动漫"]),
]


@BOTH
@pytest.mark.parametrize(("kind", "message"), [(kind, message) for kind, messages in UNSUPPORTED for message in messages])
def test_a_condition_that_cannot_be_kept_is_named(parser, kind, message):
    for context in (ANIME, MOVIE):
        assert parser.parse(message, context) == ClarifyIntent(question=cannot_filter(kind))


@BOTH
@pytest.mark.parametrize(("message", "unit"), [
    ("至少90分钟的电影", "分钟"), ("90分钟以上的科幻电影", "分钟"), ("片长大于100分钟的电影", "分钟"), ("两小时左右的电影", "分钟"), ("90到120分钟的电影", "分钟"),
    ("至少 90 分钟的科幻电影", "分钟"), ("24集以上的动漫", "集"), ("至少12集的科幻动漫", "集"), ("90到120分钟以内", "分钟"), ("几十集以内", "集"),
])
def test_there_are_upper_limits_only(parser, message, unit):
    assert parser.parse(message, MOVIE) == ClarifyIntent(question=only_upper_limits(unit))


@BOTH
@pytest.mark.parametrize("waiver", [
    "不限年份", "年份不限", "评分无所谓", "不限评分", "取消评分限制", "哪年的都行", "不管哪年的", "哪个国家都行", "不限国家", "导演不限", "演员无所谓", "谁演的都行", "字幕无所谓",
    "新片老片都行", "any year is fine",
])
def test_a_waived_condition_does_not_stand_in_the_way(parser, waiver):
    found = SearchIntent(domain="movie", themes=("科幻",))
    assert parser.parse(f"科幻电影，{waiver}", ANIME) == found
    assert parser.parse(f"{waiver}，科幻电影", ANIME) == found
    assert parser.parse(f"{waiver}，第二部看过了", ANIME) == FeedbackIntent(action="watched", ordinal=2)


@BOTH
@pytest.mark.parametrize("message", ["不限年份的科幻电影", "年份不限的科幻电影", "不限国家和地区的科幻电影", "不管评分的科幻电影"])
def test_a_waiver_may_describe_the_work(parser, message):
    assert parser.parse(message, ANIME) == SearchIntent(domain="movie", themes=("科幻",))


@pytest.mark.parametrize("message", ["怎么按年份筛选", "可以按年份筛选吗", "第二部是哪年的", "这部评分多少", "第二部评分很高"])
def test_a_question_about_a_condition_sets_none(message):
    question = RULES.parse(message, MOVIE).question
    assert question not in (cannot_filter("year"), cannot_filter("rating"))


@BOTH
def test_a_remark_on_a_listed_work_sets_none(parser):
    assert parser.parse("第二部没那么喜欢，口碑一般", MOVIE) == ClarifyIntent(question=NOT_RECORDED)


@pytest.mark.parametrize("message", ["不限年份", "评分无所谓"])
def test_a_waiver_alone_sets_nothing(message):
    assert RULES.parse(message, MOVIE) == ClarifyIntent(question=HELP)


@BOTH
@pytest.mark.parametrize(("message", "kind"), [
    ("不限年份，评分8分以上的科幻电影", "rating"), ("评分无所谓，2015年以后的科幻电影", "year"), ("不限年份的国产科幻电影", "place"),
])
def test_waiving_one_condition_waives_no_other(parser, message, kind):
    assert parser.parse(message, MOVIE) == ClarifyIntent(question=cannot_filter(kind))


@pytest.mark.parametrize(("message", "found"), [
    ("换成电影，两小时以内", dict(domain="movie", max_minutes=120)), ("想看 12 集以内的科幻番", dict(domain="anime", themes=("科幻",), max_episodes=12)),
    ("科幻电影，1 小时 30 分钟以内", dict(domain="movie", themes=("科幻",), max_minutes=90)), ("不超过 90 分钟的喜剧电影", dict(domain="movie", themes=("喜剧",), max_minutes=90)),
    ("换成电影，不限片长", dict(domain="movie", drop_limit="max_minutes")), ("喜欢 科幻 电影", dict(domain="movie", themes=("科幻",))),
    ("喜欢看科幻电影", dict(domain="movie", themes=("科幻",))), ("我喜欢科幻、悬疑", dict(themes=("科幻", "悬疑"))), ("看过太多科幻，换成喜剧", dict(themes=("喜剧",))),
    ("不想看了，换成电影", dict(domain="movie")), ("朋友喜欢，来点科幻的", dict(themes=("科幻",))), ("节奏快的科幻电影", dict(domain="movie", themes=("科幻",))),
])
def test_what_can_be_kept_is_still_searched_for(message, found):
    assert RULES.parse(message, ANIME) == SearchIntent(**found)


@pytest.mark.parametrize(("message", "question"), [("来部电视剧，悬疑的", ONLY_TWO_CHANNELS), ("来点 movie，悬疑的", WHICH_CHANNEL), ("来点 romance 的电影", UNCLEAR)])
def test_nothing_in_english_is_passed_over(message, question):
    assert RULES.parse(message, ANIME) == ClarifyIntent(question=question)


FEEDBACK_AND_SEARCH = [
    ("第二部看过了", "来点悬疑的"), ("来点悬疑的", "收藏第二部"), ("收藏第二部", "想看科幻电影"), ("看过了", "换成电影"), ("上一部喜欢", "来点科幻的"),
    ("第二部看过了", "推荐2015年以后的"), ("第二部看过了", "来点讲机器人的"),
]


@BOTH
@pytest.mark.parametrize(("first", "second"), FEEDBACK_AND_SEARCH)
@pytest.mark.parametrize("between", ["，", " ", "。", "、", "~", "...", "！", "\n", " - ", "/", "→", " and ", "，然后", "，顺便"])
def test_feedback_and_a_search_take_two_steps(parser, first, second, between):
    for context in (ANIME, MOVIE):
        assert isinstance(parser.parse(first + between + second, context), ClarifyIntent)


@BOTH
@pytest.mark.parametrize("message", [
    "第二部看过了，来点悬疑的", "收藏第二部，换成电影", "看过了，换成电影", "看过了换成电影", "我喜欢，换成电影", "换成动漫看过了", "上一部很喜欢，再来点科幻电影",
    "第二部看过了，不要恐怖的", "第二部看过了，要更短的", "第二部看过了，2015年以后的", "第二部看过了，评分高的", "第二部看过了，悬疑的", "第二部看过了，短一点的",
    "第二部跳过，别再推荐恐怖片", "第二部看过了 90 分钟以内的",
])
def test_the_question_says_to_take_two_steps(parser, message):
    assert parser.parse(message, MOVIE) == ClarifyIntent(question=TWO_STEPS)


@BOTH
@pytest.mark.parametrize("message", ["撤销，来点悬疑的", "撤销 换成电影", "撤销，来点2015年以后的", "撤销~要两小时以内的"])
def test_an_undo_with_a_search_undoes_nothing(parser, message):
    assert isinstance(parser.parse(message, MOVIE), ClarifyIntent)


@BOTH
@pytest.mark.parametrize(("message", "action"), [
    ("第二部看过了，换一个", "watched"), ("第二部看过了 还有别的吗", "watched"), ("收藏第二部，再推荐几部", "save"), ("第二部跳过，太恐怖了", "skip"),
    ("第二部看过了，挺悬疑的", "watched"), ("第二部看过了，跟朋友一起看的", "watched"), ("第二部跳过，别再推荐了", "skip"), ("第二部跳过，别再出现了", "skip"),
    ("第 2 部看过了", "watched"), ("第二部 看过了", "watched"), ("我要收藏第二部", "save"), ("顺便收藏第二部", "save"), ("could you please 收藏第二部", "save"),
])
def test_feedback_with_a_remark_is_still_feedback(parser, message, action):
    assert parser.parse(message, MOVIE) == FeedbackIntent(action=action, ordinal=2)


@BOTH
def test_words_of_a_title_are_no_conditions(parser):
    assert parser.parse("收藏《评分无所谓》", MOVIE) == FeedbackIntent(action="save", title="评分无所谓")
    assert parser.parse("《2015年以后的电影》看过了", MOVIE) == FeedbackIntent(action="watched", title="2015年以后的电影")
    assert parser.parse("收藏 Up", MOVIE) == FeedbackIntent(action="save", title="Up")


@BOTH
def test_undo_and_plain_questions_stay_as_they_were(parser):
    assert parser.parse("撤销", MOVIE) == UndoIntent()
    assert parser.parse("撤销 100%", MOVIE) == UndoIntent()
    assert parser.parse("“收藏第二部”", MOVIE) == ClarifyIntent(question=NOT_RECORDED)
    assert parser.parse("“撤销”", MOVIE) == ClarifyIntent(question=NOT_UNDONE)
    assert parser.parse("“收藏第二部，来点悬疑的”", MOVIE) == ClarifyIntent(question=NOT_RECORDED)


def test_long_messages_stay_cheap():
    """The checks read the whole message, so none of their patterns may take more than a moment for the longest one."""
    for prefix, unit in itertools.product(["", "第二部看过了 ", "换成电影，"], ["不限", "第二部", "年份", "a ", "- ", "90", "不要", "，的", "看过", "any year "]):
        started = time.perf_counter()
        RULES.parse((prefix + unit * 1000)[:1000], MOVIE)
        assert time.perf_counter() - started < 1, (prefix, unit)
