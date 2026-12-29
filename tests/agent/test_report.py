"""How a list is presented without a model: one title to start with, for reasons that anybody can check on the page."""
import re
from datetime import datetime, timezone

import pytest

from app.agent import report
from app.agent.asking import WithQuestions
from app.agent.intents import IntentContext, SearchIntent, UndoIntent
from app.agent.rules import RuleIntentParser
from app.agent.tools import Shortage
from app.schemas import AnimeItem, MovieItem, make_filters
from app.session import Proposal, ServingIdentity

NOW = datetime(2026, 12, 28, tzinfo=timezone.utc)
SEEDS = [str(n) for n in range(24)]


def film(title, minutes=None, *evidence):
    return MovieItem(item_key=f"movie:test:{title}", title=title, score=0.5, evidence=evidence, minutes=minutes)


def show(title, episodes=None, *evidence):
    return AnimeItem(item_key=f"anime:test:{title}", title=title, score=0.5, evidence=evidence, episodes=episodes)


def listed(items, domain="movie", themes=(), most=None, avoided=(), limit=10):
    return Proposal(make_filters(domain, themes, most), limit, tuple(items), ServingIdentity("test"), NOW, None, tuple(avoided), None)


def said(got, lang="zh", shortage=None):
    return {report.found(got, shortage, lang, seed) for seed in SEEDS}


def test_it_names_one_to_start_with_and_why():
    got = listed([film("甲", 128, "科幻"), film("乙", 96, "犯罪"), film("丙", 88, "科幻")], themes=["科幻", "犯罪"])
    for text in said(got):
        assert "《甲》" in text and "你要的科幻" in text and "128 分钟" in text, text
        # The other thing that was asked for is what helps to choose here.
        assert "犯罪" in text and "《乙》" in text and "96 分钟" in text, text
        assert "找到" not in text and "《丙》" not in text, text
    for text in said(got, "en"):
        assert "“甲”" in text and "sci-fi" in text and "128 minutes" in text and "crime" in text and "“乙”" in text, text


def test_both_themes_are_only_claimed_if_both_are_there():
    both = said(listed([film("甲", 100, "科幻", "犯罪"), film("乙", 101, "科幻")], themes=["科幻", "犯罪"]))
    assert all("科幻和犯罪都占了" in text for text in both)
    # What it is known for besides was not asked for, and may well come from likes.
    other = said(listed([film("甲", 100, "剧情")]))
    assert not any("剧情" in text for text in other)


def test_a_limit_is_named_with_the_length():
    assert all("104 分钟，在 120 分钟的上限内" in text for text in said(listed([film("甲", 104), film("乙", 100)], most=120)))
    assert all("12 集，在 13 集的上限内" in text for text in said(listed([show("甲", 12), show("乙", 12)], "anime", most=13)))
    assert all("runs 104 minutes, within the limit of 120" in text for text in said(listed([film("甲", 104), film("乙", 100)], most=120), "en"))
    assert all("has 12 episodes, within the limit of 13" in text for text in said(listed([show("甲", 12)], "anime", most=13), "en"))


def test_a_shorter_one_is_only_offered_if_it_makes_a_difference():
    assert all("短一点" in text and "《丙》" in text and "88 分钟" in text for text in said(listed([film("甲", 128), film("乙", 90), film("丙", 88)])))
    for items in ([film("甲", 100), film("乙", 95)], [film("甲", 100), film("乙")], [film("甲"), film("乙", 60)]):
        assert not any("短一点" in text for text in said(listed(items))), items


def test_nothing_is_made_up_about_an_unknown_length():
    for lang in ("zh", "en"):
        for text in said(listed([film("甲"), film("乙")]), lang):
            assert "None" not in text and not re.search(r"\d", text), text


def test_the_only_one_is_only_claimed_if_there_was_room_for_more():
    assert all("只有《甲》" in text for text in said(listed([film("甲", 100, "科幻")], themes=["科幻"])))
    assert not any("只有" in text for text in said(listed([film("甲", 100, "科幻")], themes=["科幻"], limit=1)))
    assert not any("only" in text.lower() for text in said(listed([film("甲", 100)], limit=1), "en"))


def test_what_is_left_out_is_always_said():
    got = listed([film("甲", 100), film("乙", 99)], avoided=("恐怖", "惊悚"))
    assert all(text.startswith("恐怖、惊悚已经避开了。") for text in said(got))
    assert all("horror, thriller" in text for text in said(got, "en"))


FORBIDDEN = re.compile("口味|偏好|你喜欢|你爱|为你量身|懂你|推荐指数|评分|%|最好看|经典|必看|your taste|you like|you love|rated|best")


def test_it_claims_nothing_about_the_person_or_the_quality():
    lists = [listed([film("甲", 128, "科幻"), film("乙", 90)]), listed([film("甲")]), listed([show("甲", 24), show("乙", 12)], "anime"),
             listed([film("甲", 100, "科幻"), film("乙", 90, "科幻")], themes=["科幻"], most=120, avoided=("恐怖",))]
    for got in lists:
        for lang in ("zh", "en"):
            for text in said(got, lang):
                assert not FORBIDDEN.search(text) and text.isprintable() and len(text) < 170 * (1 + (lang == "en")), text


def test_the_same_request_always_gets_the_same_words_and_others_vary():
    got = listed([film("甲", 128, "科幻"), film("乙", 90, "科幻")], themes=["科幻"])
    for lang in ("zh", "en"):
        assert [report.found(got, None, lang, "q1") for _ in range(5)] == [report.found(got, None, lang, "q1")] * 5
        assert len(said(got, lang)) == 3 and len({text[:2] for text in said(got, lang)}) >= 2


# --- An empty list -----------------------------------------------------------------------------------------------

EMPTY = listed([], themes=["科幻"], most=60, avoided=("恐怖",))


def test_only_what_was_tried_is_offered():
    known = Shortage(without=(("length", film("甲", 88, "科幻")), ("avoided", film("乙", 55, "科幻"))))
    [text] = said(EMPTY, shortage=known)
    assert "说“88 分钟以内”，就有《甲》" in text and "说“取消排除”，就有《乙》" in text and "不限主题" not in text
    [text] = said(EMPTY, "en", known)
    assert "88 minutes" in text and "“甲”" in text and "“乙”" in text and "horror" in text and "themes" not in text


def test_a_work_without_a_length_does_not_get_one():
    [text] = said(EMPTY, shortage=Shortage(without=(("length", film("甲")),)))
    assert "说“不限片长”，就有《甲》" in text and "资料里没写" in text and "None" not in text


def test_an_empty_channel_is_not_blamed_on_the_conditions():
    [text] = said(EMPTY, shortage=Shortage(bare=True))
    assert "电影频道现在没有可以展示的作品" in text and "放宽" not in text and "动漫" in text
    [text] = said(EMPTY, "en", Shortage(bare=True))
    assert "nothing to show" in text and "loosen" not in text


def test_works_that_feedback_hides_are_said_to_be_hidden():
    [text] = said(listed([]), shortage=Shortage(hidden=True))
    assert "看过、跳过或标过喜欢" in text and "撤销" in text and "放宽" not in text


def test_a_single_condition_is_not_told_to_be_several():
    one = listed([], themes=["科幻"])
    [text] = said(one, shortage=Shortage())
    assert text == "没有符合条件的电影。其他的你都看过、跳过或标过喜欢了。说“撤销”可以拿回最近的一部。"
    [text] = said(one)
    assert text == "没有符合条件的电影。要放宽主题（科幻，可以说“不限主题”）？"


@pytest.mark.parametrize("shortage", [None, Shortage()])
def test_without_evidence_no_reason_is_given(shortage):
    [text] = said(EMPTY, shortage=shortage)
    assert "没有符合条件的电影" in text and "《" not in text and "频道现在没有" not in text and "看过、跳过" not in text
    assert ("单独放宽哪一条都还是没有" in text) == (shortage is not None)


def test_every_command_that_a_reply_suggests_is_understood_by_the_default_mode():
    parser, context = WithQuestions(RuleIntentParser()), IntentContext(EMPTY.filters, (), EMPTY.avoided, ())
    for wanted, given in ((Shortage(without=(("length", film("甲", 88)), ("themes", film("乙", 50)), ("avoided", film("丙", 50)))), 3), (None, 3),
                          (Shortage(without=(("length", film("甲")),)), 1), (Shortage(), 3), (Shortage(bare=True), 1), (Shortage(hidden=True), 2)):
        [text] = said(EMPTY, shortage=wanted)
        commands = re.findall("说“([^”]+)”", text)
        assert len(commands) == given, text
        assert all(isinstance(parser.parse(command, context), (SearchIntent, UndoIntent)) for command in commands), commands


def test_feedback_is_confirmed_and_then_the_empty_list_explained():
    one, none = listed([film("乙", 90)]), listed([])
    assert "《" not in report.recorded("watched", one, None, "zh", "1") and "看过" in report.recorded("watched", one, None, "zh", "1")
    assert "撤销" in report.recorded("watched", none, Shortage(hidden=True), "zh", "1")
