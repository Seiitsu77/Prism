"""The genres of movies: how people name them, rule them out, and what stays as it is for anime."""
import itertools
import time

import pytest

from app.agent import replies
from app.agent.genres import _SYNONYMS, MOVIE_GENRES
from app.agent.intents import ClarifyIntent, FeedbackIntent, IntentContext, SearchIntent, UndoIntent
from app.agent.lexicon import MARKS, THEMES
from app.agent.questions import WHICH_GENRE
from app.agent.rules import RuleIntentParser
from app.engine import EngineAdapter
from app.schemas import make_filters


def parse(message, domain="movie", themes=(), titles=(), avoided=()):
    return RuleIntentParser().parse(message, IntentContext(make_filters(domain, themes), titles, avoided))


def test_these_are_the_thirteen_agreed_with_the_recommendation_module():
    assert "、".join(MOVIE_GENRES) == "剧情、喜剧、纪录、恐怖、动作、冒险、奇幻、犯罪、恋爱、科幻、历史、战争、惊悚"
    assert set(MOVIE_GENRES) == {g for g in MOVIE_GENRES if g in THEMES} | set(MARKS.values())
    assert set(_SYNONYMS) <= set(MOVIE_GENRES)


@pytest.mark.parametrize("genre", MOVIE_GENRES)
def test_every_genre_can_be_asked_for_and_ruled_out(genre):
    for message in (f"想看{genre}片", f"来点{genre}的", f"{genre}类", f"{genre}题材", f"有没有{genre}片", f"想看{genre}"):
        assert parse(message) == SearchIntent(themes=(genre,)), message
    for message in (f"不要{genre}片", f"不要{genre}", f"不想看{genre}片", f"排除{genre}", f"{genre}片就算了"):
        assert parse(message) == SearchIntent(avoid=(genre,)), message
    # From the anime page, a message about movies gets the same words.
    assert parse(f"想看{genre}电影", "anime") == SearchIntent(domain="movie", themes=(genre,))
    assert parse(f"换成电影，不要{genre}片", "anime") == SearchIntent(domain="movie", avoid=(genre,))


@pytest.mark.parametrize("word, genre", [(word, genre) for genre, words in _SYNONYMS.items() for word in words.split()])
def test_every_synonym_means_its_genre(word, genre):
    assert parse(f"想看{word}的") == SearchIntent(themes=(genre,))
    assert parse(f"不要{word}的") == SearchIntent(avoid=(genre,))


@pytest.mark.parametrize("message, expected", [
    ("想看爱情片", dict(themes=("恋爱",))),
    ("来部鬼片", dict(themes=("恐怖",))),
    ("搞笑电影，别太长", dict(domain="movie", themes=("喜剧",))),
    ("想看动作冒险片，两小时以内", dict(themes=("动作", "冒险"), max_minutes=120)),
    ("动作和剧情", dict(themes=("动作", "剧情"))),
    ("悬疑惊悚片", dict(themes=("悬疑", "惊悚"))),
    ("想看历史纪录片", dict(themes=("历史", "纪录"))),
    ("剧情紧凑的动作片", dict(themes=("动作",))),
    ("至少来点恐怖片", dict(themes=("恐怖",))),
    ("除恐怖片外还想看喜剧", dict(themes=("恐怖", "喜剧"))),
])
def test_genres_in_whole_messages(message, expected):
    assert parse(message) == SearchIntent(**expected)


@pytest.mark.parametrize("message", [
    "剧情好的电影", "推荐剧情好一点的电影", "想看动作场面多的电影", "历史上最好看的电影", "想看关于恐怖袭击的电影",
])
def test_words_that_only_look_like_a_genre(message):
    assert parse(message) == SearchIntent(domain="movie")


@pytest.mark.parametrize("message", ["快点动作", "动作快点", "我想记录一下", "看历史记录", "想看紧张刺激的"])
def test_other_uses_of_the_same_words_are_questions(message):
    assert isinstance(parse(message), ClarifyIntent)


@pytest.mark.parametrize("message", [
    "不太想看恐怖片", "不怎么喜欢恐怖片", "讨厌恐怖片", "我怕恐怖片", "不敢看恐怖片", "别推荐恐怖片", "别太恐怖", "拒绝恐怖片",
    "把恐怖片排除掉", "屏蔽恐怖片", "过滤恐怖片", "删掉恐怖片", "跳过恐怖片", "恐怖片除外", "除恐怖片外都行", "除了恐怖片都行",
    "恐怖片以外都行", "想看恐怖以外的", "恐怖片不要", "恐怖片看腻了", "恐怖片我不看", "恐怖片都不想看", "恐怖片不行",
    "对恐怖片没兴趣", "对恐怖片不感兴趣", "没有恐怖元素的", "不含恐怖片", "只要不是恐怖片就行", "只要不恐怖就行",
    "想看不吓人的", "推荐不是恐怖片的", "有没有不是恐怖片的", "不要恐怖电影", "什么都行，除了恐怖片", "不要恐怖片，谢谢",
])
def test_ways_to_rule_out_a_genre(message):
    assert parse(message) == SearchIntent(avoid=("恐怖",))


@pytest.mark.parametrize("message, expected", [
    ("来部不恐怖的电影", dict(domain="movie", avoid=("恐怖",))),
    ("想看喜剧，不要爱情片，两小时以内", dict(themes=("喜剧",), max_minutes=120, avoid=("恋爱",))),
    ("不看恐怖片看喜剧", dict(themes=("喜剧",), avoid=("恐怖",))),
    ("不要恐怖片看喜剧", dict(themes=("喜剧",), avoid=("恐怖",))),
    ("不喜欢恐怖片但喜欢惊悚片", dict(themes=("惊悚",), avoid=("恐怖",))),
    ("想看悬疑片，恐怖的除外", dict(themes=("悬疑",), avoid=("恐怖",))),
    ("不要惊悚和恐怖", dict(avoid=("恐怖", "惊悚"))),
    ("恐怖和惊悚都不要", dict(avoid=("恐怖", "惊悚"))),
    ("不要恐怖也不要惊悚", dict(avoid=("恐怖", "惊悚"))),
    ("不要恐怖不要惊悚，来点喜剧", dict(themes=("喜剧",), avoid=("恐怖", "惊悚"))),
])
def test_a_wish_and_a_refusal_in_one_message(message, expected):
    assert parse(message) == SearchIntent(**expected)


@pytest.mark.parametrize("message, avoided, expected", [
    ("不要恐怖片", ("喜剧",), dict(avoid=("喜剧", "恐怖"))),
    ("想看恐怖片", ("喜剧", "恐怖"), dict(themes=("恐怖",), avoid=("喜剧",))),
    ("想看喜剧", ("恐怖",), dict(themes=("喜剧",))),  # Says nothing about horror, so that stays ruled out.
    ("恐怖片也行", ("喜剧", "恐怖"), dict(avoid=("喜剧",))),
    ("恐怖片也行", (), dict(themes=("恐怖",))),
    ("可以看恐怖片了", ("喜剧", "恐怖"), dict(avoid=("喜剧",))),
    ("取消排除恐怖片", ("喜剧", "恐怖"), dict(avoid=("喜剧",))),
    ("不再排除恐怖", ("喜剧", "恐怖"), dict(avoid=("喜剧",))),
    ("取消排除", ("喜剧", "恐怖"), dict(avoid=())),
    ("不限类型", ("恐怖",), dict(themes=(), avoid=())),
    ("不限类型，不要恐怖", ("喜剧",), dict(themes=(), avoid=("恐怖",))),
])
def test_later_messages_change_what_is_ruled_out(message, avoided, expected):
    assert parse(message, avoided=avoided) == SearchIntent(**expected)


def test_filters_come_before_what_is_ruled_out():
    both = dict(themes=("恐怖", "喜剧"))
    assert parse("不要恐怖片", **both) == SearchIntent(themes=("喜剧",), avoid=("恐怖",))
    # Taking back a filter is not a refusal. Without such a filter, it can only be one.
    assert parse("去掉恐怖", **both) == SearchIntent(themes=("喜剧",))
    assert parse("去掉恐怖") == SearchIntent(avoid=("恐怖",))
    # "不限主题" is what a reply suggests for relaxing the filter, so it must not bring back horror.
    assert parse("不限主题", themes=("喜剧",), avoided=("恐怖",)) == SearchIntent(themes=())


@pytest.mark.parametrize("message", [
    "不介意恐怖片", "不是不喜欢恐怖片", "为什么不要恐怖片", "如果不要恐怖片", "可以不要恐怖片吗", "怎么取消排除恐怖", "这不是恐怖片",
    "我没让你推荐恐怖片", "恐怖片太多了", "少来点恐怖片", "我对恐怖片过敏", "没有恐怖片吧", "不搞笑的不要", "恐怖不要喜剧要",
    "想看恐怖片但不要太血腥", "恐怖片不要太血腥", "除了恐怖片还想看喜剧", "不要恐怖 惊悚", "不要恐怖动漫", "换成动漫，不要恐怖",
    "不要悬疑", "不要治愈的", "不要这种类型的", "不要没剧情的",
])
def test_what_is_not_clear_is_asked(message):
    assert isinstance(parse(message), ClarifyIntent)


def test_the_questions_name_the_genres():
    assert "都不要的话，可以说“不要恋爱和喜剧”" in parse("不要爱情喜剧").question
    assert parse("不要恋爱和喜剧") == SearchIntent(avoid=("喜剧", "恋爱"))
    for message in ("想看侦探类的", "不要这种类型的"):
        assert parse(message).question.endswith(WHICH_GENRE)
    assert all(genre in WHICH_GENRE for genre in MOVIE_GENRES)
    assert len(parse("不要" + "".join(MOVIE_GENRES) * 50).question) < 300


def test_feedback_and_undo_are_still_told_apart():
    titles = ("爱情", "弈局尽头")
    assert parse("第二部动作片看过了", titles=titles) == FeedbackIntent(action="watched", ordinal=2)
    assert parse("撤销刚才的动作", titles=titles) == UndoIntent()
    # A title that is also a genre only counts inside 《》.
    assert parse("想看爱情片", titles=titles) == SearchIntent(themes=("恋爱",))
    assert parse("《爱情》看过了", titles=titles) == FeedbackIntent(action="watched", title="爱情")


# What the assistant answered before it knew any genre of movies.
@pytest.mark.parametrize("message, expected", [
    ("想看恐怖动漫", dict(domain="anime", themes=("恐怖",))),
    ("想看恋爱番，12集以内", dict(domain="anime", themes=("恋爱",), max_episodes=12)),
    ("来点恐怖片", dict(themes=("恐怖",))),
    ("想看动作番", dict(domain="anime")),
    ("想看惊悚的动漫", dict(domain="anime")),
    ("来部搞笑动漫", dict(domain="anime")),
    ("想看爱情动漫", dict(domain="anime")),
    ("排除恐怖", dict(themes=("恐怖",))),
    ("不要恐怖", None), ("不想看恐怖片", None), ("讨厌恐怖片", None), ("想看动作片", None), ("爱情片", None), ("纪录片", None),
    ("动漫不要恐怖的", None), ("取消排除", None),
])
def test_anime_is_as_it_was(message, expected):
    found = parse(message, "anime", avoided=("恐怖",))
    assert isinstance(found, ClarifyIntent) if expected is None else found == SearchIntent(**expected)
    if expected is None:
        assert "惊悚" not in found.question


def test_the_inner_spelling_never_shows():
    for mark, message in itertools.product(MARKS, ("想看{}片", "{}", "不要{}", "想看{}动漫", "《{}》看过了")):
        for domain in ("movie", "anime"):
            found = parse(message.format(mark), domain, titles=(mark,))
            assert not isinstance(found, SearchIntent) or not (found.themes or found.avoid)
    for word in MARKS.values():
        assert not set(MARKS) & set(parse(f"不要{word}喜剧").question)


def test_long_repetitive_messages_stay_cheap():
    for prefix, unit in itertools.product(["不要", "想看", "除"], ["恐怖", "剧情动作", "恐怖片、", "不要恐怖片", "以外", "没有恐怖"]):
        started = time.perf_counter()
        parse((prefix + unit * 1000)[:1000], avoided=("恐怖",))
        assert time.perf_counter() - started < 1, (prefix, unit)


def test_replies_say_what_is_left_out():
    movies, anime = make_filters("movie", ["喜剧"]), make_filters("anime")
    items = EngineAdapter(lambda **_: [
        {"item_key": "movie:test:1", "title": "甲", "score": 0.5, "evidence": [], "minutes": 90}]).recommend(movies, 5, []).items
    assert replies.found(movies, items, ("恐怖", "惊悚")) == "已排除恐怖、惊悚。试试《甲》。"
    assert replies.found(movies, items) == "试试《甲》。"
    assert "主题（喜剧，可以说“不限主题”），还是排除的类型（恐怖，可以说“取消排除”）" in replies.found(movies, (), ("恐怖",))
    assert "排除" not in replies.found(anime, (), ("恐怖",))


class Shelf:
    """An engine that brings its own works and knows nothing of ruling out, as contracts/README.md describes it."""

    def __init__(self, works):
        self.works, self.calls = works, []

    def __call__(self, *, filters, limit, excluded):
        self.calls.append(filters["themes"])
        found = [{"item_key": key, "title": key, "score": score, "evidence": [], "minutes": 90}
                 for key, score, themes in self.works
                 if key not in excluded and (not filters["themes"] or set(themes) & set(filters["themes"]))]
        return sorted(found, key=lambda i: (-i["score"], i["item_key"]))[:limit]


def test_an_engine_with_its_own_catalogue_is_asked_what_to_leave_out():
    horror = [(f"movie:test:h{n}", 0.9, ("恐怖", "喜剧")) for n in range(120)]
    shelf = Shelf([*horror, ("movie:test:c", 0.5, ("喜剧",)), ("movie:test:d", 0.4, ("剧情",))])
    adapter = EngineAdapter(shelf)
    keys = [i.item_key for i in adapter.recommend(make_filters("movie"), 10, [], avoided=("恐怖",)).items]
    assert keys == ["movie:test:c", "movie:test:d"]
    keys = [i.item_key for i in adapter.recommend(
        make_filters("movie", ["喜剧"]), 10, ["movie:test:c"], avoided=("恐怖",)).items]
    assert keys == []
    shelf.calls.clear()
    assert len(adapter.recommend(make_filters("movie"), 10, []).items) == 10 and shelf.calls == [[]]
