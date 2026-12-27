"""What is said about works, how far it reaches, and what the next message may refer to."""
from datetime import date

import pytest

from app import knowledge
from app.agent import voice
from app.agent.memory import LONGEST, Memory
from app.knowledge import Statement
from app.library import MediaLibrary, Work
from tests.agent import world

LIBRARY, TODAY = world.library(), world.TODAY.date()


def about(topic, subject, sources=(), today=TODAY, domain=None):
    return knowledge.about(LIBRARY, sources, topic, subject, domain, None, today)


def titles(facts):
    return [work.title for work in facts.works]


def test_the_latest_tells_what_is_out_from_what_is_not():
    facts = about("latest", "星门守卫")
    assert titles(facts) == ["星门守卫：归途", "星门守卫：长夜", "星门守卫：新纪元"] and facts.scope == ("catalogue", "needs_live_check")
    said = voice.tell(facts, "zh", "1")
    assert "《星门守卫：长夜》（2023），这个已经上映了" in said and "上没上映我说不准" in said and "2028 年，按年份看还没上映" in said
    assert said.endswith(voice.scope_note(facts, "zh")) and "不能保证它就是全球最新" in said
    assert "can't promise it's the newest one anywhere" in voice.tell(facts, "en", "1")
    assert facts.about[0].title == "星门守卫：归途"


def test_the_years_are_compared_with_today():
    said = voice.tell(about("latest", "星门守卫", today=date(2024, 1, 1)), "zh", "1")
    assert "已经上映的，最新是《星门守卫：长夜》" in said and "2028 年" in said and "归途" not in said.partition("另外")[0]


@pytest.mark.parametrize("lang", ["zh", "en"])
def test_what_is_not_in_the_catalogue_is_not_made_up(lang):
    for topic in ("latest", "order", "people", "year", "plot", "rating", "where", "other", "overview"):
        facts = about(topic, "复仇者联盟")
        assert facts.outcome == "none" and not facts.works and "catalogue" not in facts.scope
        said = voice.tell(facts, lang, "1")
        assert "《" not in said and "“" not in said and not any(c.isdigit() for c in said)
        assert "复仇者" not in said  # Answers are kept, and what somebody typed is not.


def test_nobody_is_named_as_director():
    """There are names of creators on record, and nothing about what they did."""
    said = voice.tell(about("people", "雾港来信"), "zh", "1")
    assert "没有标明" in said and "某甲" not in said and "某乙" not in said


def test_a_synopsis_needs_its_permission():
    assert "落款日期是明天" in voice.tell(about("plot", "雾港来信"), "zh", "1")
    said = voice.tell(about("plot", "Echo Bay"), "zh", "1")
    assert "没有获准" not in said and "没有《Echo Bay》的剧情简介" in said


@pytest.mark.parametrize("topic", ["rating", "where", "other", "people"])
def test_what_nobody_here_can_know(topic):
    facts = about(topic, "第九码头")
    assert facts.scope == (("needs_live_check",) if topic == "where" else ("unknown",))


def test_a_name_that_fits_several():
    facts = about("plot", "星门")
    assert facts.outcome == "several" and "哪一部" in voice.tell(facts, "zh", "1")
    assert titles(about("year", "归途")) == ["归途"]  # The whole name counts more than a part of one.


def test_an_animated_film_may_be_asked_for_as_a_film():
    assert titles(about("overview", "云端车站", domain="movie")) == ["云端车站"]


class Approved:
    def __init__(self):
        self.asked = []

    def look_up(self, topic, subject, locale):
        self.asked.append((topic, subject, locale))
        return Statement("最新一部于 2025 年上映。", "示例资料库", date(2026, 12, 1)) if topic == "latest" else None


def test_an_approved_source_is_quoted_with_its_name_and_date():
    source = Approved()
    facts = about("latest", "复仇者联盟", [source])
    assert facts.scope == ("approved_source",) and source.asked == [("latest", "复仇者联盟", "zh-CN")]
    assert voice.tell(facts, "zh", "1") == "据示例资料库（2026-12-01）：最新一部于 2025 年上映。"
    assert voice.scope_note(facts, "zh") is None


@pytest.mark.parametrize("title, base", [("星门守卫：长夜", "星门守卫"), ("星门守卫 2", "星门守卫"), ("星门守卫 第三季", "星门守卫"), ("Dune: Part Two", "Dune"), ("Rocky IV", "Rocky"), ("1917", "1917"),
                                         ("归途", "归途")])
def test_the_name_of_a_series(title, base):
    assert knowledge.series(title) == base


def work(key, length=None, year=None, genres=()):
    return Work(key, key.split(":")[-1], key.split(":")[0], year, length, tuple(genres))


def test_comparing():
    a, b = work("movie:x:a", 100, 2001, ["剧情", "悬疑"]), work("movie:x:b", 90, 2010, ["悬疑"])
    assert voice.tell(knowledge.compare("length", [a, b]), "zh", "1") == "《b》90 分钟，《a》100 分钟，后者更长。"
    assert voice.tell(knowledge.compare("length", [a, work("movie:x:c", 100)]), "zh", "1") == "《a》和《c》一样长：100 分钟。"
    assert voice.tell(knowledge.compare("year", [a, b]), "en", "1") == "“b” is the more recent one: “a” (2001), “b” (2010)."
    assert "没法直接比" in voice.tell(knowledge.compare("length", [a, work("anime:x:d", 12)]), "zh", "1")
    assert "没有《e》的长度" in voice.tell(knowledge.compare("length", [a, work("movie:x:e")]), "zh", "1")
    said = voice.tell(knowledge.compare("better", [a, b]), "zh", "1")
    assert "没有评分" in said and "共同点是悬疑" in said and "短 10 分钟" in said and "想看剧情就选《a》" in said


def test_every_answer_exists_in_both_languages():
    """And without any gap in it, whatever is missing on record."""
    full, bare = LIBRARY.get(["movie:demo:5"])["movie:demo:5"], work("movie:x:bare")
    for one in (full, bare):
        for topic in voice.SINGLE_TOPICS:
            for lang in ("zh", "en"):
                said = voice.tell(knowledge.details("get_item_details", topic, one, TODAY), lang, "1")
                assert said and "None" not in said and "，，" not in said and "  " not in said and said.count("《") == said.count("》")


def test_memory_holds_works_for_a_while_and_no_words():
    works = [work("movie:x:a"), work("movie:x:b")]
    memory = Memory().about(works, "plot")
    assert memory.stored() == {"kind": "memory", "offer": None, "works": [["movie:x:a", "a"], ["movie:x:b", "b"]], "topic": "plot", "age": 0}
    for age in range(1, LONGEST):
        memory = Memory.of(memory.stored()).asking(None)
        assert memory.titles == ("a", "b") and memory.age == age
    assert memory.asking(None) == Memory() and memory.asking(None).stored() is None


def test_memory_reads_what_earlier_versions_left():
    offer = {"kind": "search", "domain": "movie", "themes": ["喜剧"]}
    assert Memory.of(offer).offer == offer and Memory(offer=offer).stored() == offer
    assert Memory.of({"kind": "memory", "works": 3}) == Memory.of({"kind": "memory"}) == Memory.of(None) == Memory()


def test_bundled_records_can_be_asked_about():
    from app.library import bundled
    assert bundled("fake").find("纸上迷宫").whole[0].length == 12
    assert bundled("domains").find("", None).works == ()
    assert MediaLibrary(tuple).find("星门守卫").works == ()
