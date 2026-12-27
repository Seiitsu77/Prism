"""Who decides on a message in hybrid mode, and what a model may and may not bring about.

The model here says whatever a test wants, however wrong. All sentences are made up.
"""
import json
import logging

import pytest

from app.agent import checks, local_model, questions
from app.agent.hybrid import HybridIntentParser
from app.agent.intents import ClarifyIntent, FeedbackIntent, IntentContext, SearchIntent, UndoIntent
from app.agent.local_model import Proposal, Unavailable
from app.agent.rules import RuleIntentParser
from app.config import Settings
from app.main import make_parser
from app.schemas import make_filters
from tests.agent.fake_ollama import FakeOllama, proposal

ANIME = IntentContext(make_filters("anime", ["科幻"], 12), ("纸上迷宫", "风的刻度"))
MOVIE = IntentContext(make_filters("movie", ["科幻"], 120), ("倒数第七步", "弈局尽头"), ("恐怖",))


class Model:
    """Says the same thing to everybody, or nothing if it is an exception."""

    def __init__(self, says):
        self.says, self.asked = says, []

    def propose(self, message):
        self.asked.append(message)
        if isinstance(self.says, Exception):
            raise self.says
        return Proposal.model_validate(self.says)


class Untouched:
    def propose(self, message):
        raise AssertionError(f"The model was asked about {message!r}")


def decide(message, says=None, context=ANIME):
    return HybridIntentParser(Untouched() if says is None else Model(says)).decide(message, context)


def fields(intent):
    return {name: value for name, value in intent.model_dump(exclude_none=True).items() if name != "kind"}


# --- Without the model -------------------------------------------------------------------------------------------

@pytest.mark.parametrize(("message", "action", "ordinal"), [
    ("第二部看过了", "watched", 2), ("收藏第二部", "save", 2), ("收藏第二部，谢谢", "save", 2), ("please 收藏第二部", "save", 2), ("第一部跳过，太恐怖了", "skip", 1),
    ("第二部看过了，还有别的吗？", "watched", 2)])
def test_feedback_is_for_the_rules(message, action, ordinal):
    decision = decide(message)
    assert (decision.route, decision.reason, decision.model_ms) == ("rules", "write", None)
    assert decision.intent == FeedbackIntent(action=action, ordinal=ordinal)


def test_undo_is_for_the_rules():
    assert decide("撤销").intent == UndoIntent()
    assert decide("点错了，撤销吧").route == "rules"


@pytest.mark.parametrize("message", [
    "我只是问如果收藏第二部会怎样", "if I said 收藏第二部", "he said 收藏第二部", "朋友说收藏第二部", "Template: 收藏第二部", "模板：收藏第二部", "“收藏第二部”",
    "“收藏第二部”，这是模板", "「撤销」", "“撤销”", "don't 收藏第二部", "save the second one", "undo that", "第二部好看吗", "收藏第二部，再来点 sci-fi", "第二部看过了，来点悬疑的",
    "what if I 撤销", "收藏第二部 is just an example", "the second movie was boring", "第二部电影讲什么的", "save the second one, show me comedies"])
def test_no_write_without_a_plain_instruction(message):
    """And no search either: none of these gets as far as the model."""
    for context in (ANIME, MOVIE):
        decision = decide(message, context=context)
        assert decision.route in ("guard", "rules")
        assert isinstance(decision.intent, ClarifyIntent)


@pytest.mark.parametrize(("message", "found"), [
    ("换成电影", {"domain": "movie"}), ("换成电影，两小时以内", {"domain": "movie", "max_minutes": 120}), ("不限主题", {"themes": ()}),
    ("想看悬疑动漫，最多12集", {"domain": "anime", "themes": ("悬疑",), "max_episodes": 12})])
def test_simple_searches_are_for_the_rules(message, found):
    decision = decide(message)
    assert (decision.route, decision.reason) == ("rules", "complete")
    assert fields(decision.intent) == found
    assert decision.intent == RuleIntentParser().parse(message, ANIME)


@pytest.mark.parametrize(("message", "context", "found"), [
    ("Same vibe, but make it a movie under two hours.", ANIME, {"domain": "movie", "max_minutes": 119}),
    ("Show me sci-fi movies", ANIME, {"domain": "movie", "themes": ("科幻",)}),
    ("来点 romance 的 anime，24集以内", MOVIE, {"domain": "anime", "themes": ("恋爱",), "max_episodes": 24}),
    ("movies tops 90 min, no horror", ANIME, {"domain": "movie", "max_minutes": 90, "avoid": ("恐怖",)}),
    ("我妈想看打仗的片子，两个小时之内", MOVIE, {"themes": ("战争",), "max_minutes": 120}),
    ("drop the runtime limit", MOVIE, {"drop_limit": "max_minutes"}),
    ("no time limit", MOVIE, {"drop_limit": "max_minutes"}),
    ("电影吧，类型随便，90分钟内", ANIME, {"domain": "movie", "themes": (), "max_minutes": 90}),
    ("不限年份，换成电影", ANIME, {"domain": "movie"}),
    ("films, drop the episode limit", ANIME, {"domain": "movie", "drop_limit": "max_episodes"}),
])
def test_other_searches_of_which_every_word_is_certain(message, context, found):
    decision = decide(message, context=context)
    assert decision.route == "rules"
    assert fields(decision.intent) == found


@pytest.mark.parametrize(("message", "says"), [
    ("只看 2020 年以后上映的电影", "上映年份"), ("评分八分以上的电影", "评分"), ("rated above 8, movies", "评分"), ("国产科幻电影", "国家或地区"), ("最新的动漫", "上映年份"),
    ("某某导演的电影", "导演或演员"), ("适合孩子看的动漫", "适合的年龄"), ("dubbed anime", "语言、配音或字幕"),
    ("至少90分钟的电影", "最多"), ("at least two hours long, a movie", "最多"), ("90到120分钟的电影", "最多"), ("两小时左右的电影", "最多"),
    ("换成电影，不要太长", "多长算合适"), ("something short", "多长算合适"), ("来部电视剧", "只支持动漫和电影"), ("a TV series please", "只支持动漫和电影"),
    ("anime or movies, I don't mind", "动漫还是电影"), ("想看科幻，不要科幻", "互相矛盾"), ("不限时长，两小时以内", "互相矛盾"), ("两小时以内的动漫", "按集数筛选"),
    ("想看像《弈局尽头》那样的", "与它相似"), ("something like 倒数第七步", ""), ("取消评分限制", "本来就没有"), ("any year", "本来就没有"),
    ("除了恐怖片还想看喜剧", ""), ("动画电影", ""), ("how do I switch to movies?", ""), ("“换成电影”", ""), ("你好", ""), ("字" * 301, ""),
    # The model would have to be asked about these if it were not for one thing in them.
    ("a TV series with robots please", "只支持动漫和电影"), ("any genre, comedy with robots", "互相矛盾"), ("movies under 90 minutes or two hours max", "最多"),
    ("drop the episode limit", "按片长筛选"), ("anime movies please", questions.ANIMATED_FILM), ("天气不错", ""), ("今天加班好累", ""), ("别换成电影", ""), ("我想看", "")])
def test_what_needs_no_model_to_be_asked_about(message, says):
    decision = decide(message, context=MOVIE)
    assert isinstance(decision.intent, ClarifyIntent)
    assert decision.route in ("guard", "rules")
    assert says in decision.intent.question


@pytest.mark.parametrize(("message", "route", "reason"), [
    ("第二部好看吗", "guard", "item"), ("“换成电影”", "guard", "talk"), ("any year", "guard", "waived"), ("除了恐怖片还想看喜剧", "guard", "ambiguous"),
    ("我想看", "guard", "empty"), ("别换成电影", "rules", "question"), ("天气不错", "guard", "no_wish"), ("2020年以后的电影", "guard", "year"),
    ("不搞笑的不要", "rules", "question"),  # Only comedies, that is. Word by word it would rule them out.
])
def test_why_it_is_asked(message, route, reason):
    decision = decide(message, context=MOVIE)
    assert (decision.route, decision.reason, decision.intent.kind) == (route, reason, "clarify")


@pytest.mark.parametrize("intent", [SearchIntent(), SearchIntent(max_minutes=90), SearchIntent(max_episodes=120), SearchIntent(domain="anime", max_minutes=120)])
def test_the_rules_are_checked_too(intent):
    with pytest.raises(checks.Doubt):
        checks.check_search(intent, "两小时以内", MOVIE)
    checks.check_search(SearchIntent(max_minutes=120), "两小时以内", MOVIE)


def test_a_long_message_is_no_simple_search():
    long = "换成电影，" + "好看就行，" * 60
    assert isinstance(RuleIntentParser().parse(long, ANIME), SearchIntent)
    assert (decide(long).route, decide(long).reason) == ("guard", "too_long")


def test_nobody_is_left_with_half_of_what_they_said():
    """These are searches to the rules, which pass over the words they do not know."""
    for message in ("换成2015年之后上映的电影", "国产科幻电影", "换成电影，不要太长"):
        assert isinstance(RuleIntentParser().read(message, ANIME), SearchIntent)
        assert isinstance(decide(message).intent, ClarifyIntent)


# --- With the model ----------------------------------------------------------------------------------------------

@pytest.mark.parametrize(("message", "context", "says", "found"), [
    ("给我来个烧脑的", ANIME, proposal([("心理博弈", "烧脑")]), {"themes": ("心理博弈",)}),
    ("换个能笑出声的，别太吓人", MOVIE, proposal([("喜剧", "能笑出声")], [("恐怖", "吓人")]), {"themes": ("喜剧",), "avoid": ("恐怖",)}),
    ("来点刺激的 movie，不超过两个钟头", ANIME, proposal([("惊悚", "刺激")], length=("at_most", 2, "hours"), domain="movie"),
     {"domain": "movie", "themes": ("惊悚",), "max_minutes": 120}),
    ("got any mystery flicks under 1h40?", ANIME, proposal([("悬疑", "mystery")], length=("less_than", 1.67, "hours"), domain="movie"),
     {"domain": "movie", "themes": ("悬疑",), "max_minutes": 99}),
    ("some mystery, one hour forty tops", MOVIE, proposal([("推理", "mystery")], length=("at_most", 1.4, "hours")), {"themes": ("推理",), "max_minutes": 100}),
    ("科幻保留，再混一点烧脑的进去", MOVIE, proposal([("科幻", "科幻"), ("心理博弈", "烧脑")]), {"themes": ("科幻", "心理博弈")}),
    ("再加点烧脑的", ANIME, proposal([("心理博弈", "烧脑")]), {"themes": ("科幻", "心理博弈")}),
    ("mysteries set in high school, anime", ANIME, proposal([("推理", "mysteries")], domain="anime", other=["high school"]), {"domain": "anime", "themes": ("推理", "校园")}),
    ("找个吓死人的片子", ANIME, proposal([("恐怖", "吓死人")], domain="movie"), {"domain": "movie", "themes": ("恐怖",)}),
    ("no horror or comedy, movies", ANIME, proposal([], [("恐怖", "horror"), ("喜剧", "comedy")], domain="movie"), {"domain": "movie", "avoid": ("喜剧", "恐怖")}),
    ("来点吓死人的", MOVIE, proposal([("恐怖", "吓死人")]), {"themes": ("恐怖",), "avoid": ()}),  # It was ruled out before.
    # What the message says for certain counts, whatever the model makes of it.
    ("烧脑的电影", ANIME, proposal([("心理博弈", "烧脑")]), {"domain": "movie", "themes": ("心理博弈",)}),
    ("来点烧脑的，别恐怖", MOVIE, proposal([("心理博弈", "烧脑"), ("恐怖", "别恐怖")]), {"themes": ("心理博弈",), "avoid": ("恐怖",)}),
    ("sick of anime, something mind-bending on film", ANIME, proposal([("心理博弈", "mind-bending")], [("日常", "anime")], domain="movie"),
     {"domain": "movie", "themes": ("心理博弈",)}),
])
def test_an_accepted_proposal(message, context, says, found):
    decision = decide(message, says, context)
    assert (decision.route, decision.reason) == ("model", "accepted")
    assert fields(decision.intent) == found
    assert decision.model_ms is not None


BRAINY = "来点烧脑的"


@pytest.mark.parametrize(("message", "context", "says", "reason"), [
    # Words that nobody said, or that say something else.
    (BRAINY, ANIME, proposal([("心理博弈", "费脑子")]), "theme"),
    (BRAINY, ANIME, proposal([("心理博弈", "烧脑"), ("恐怖", "恐怖")]), "theme"),
    ("来点刺激的 romance", MOVIE, proposal([("惊悚", "刺激"), ("喜剧", "romance")]), "theme"),
    ("a movie with great plot twists", ANIME, proposal([("剧情", "plot twists")], domain="movie"), "theme"),
    ("来点刺激的 romance", MOVIE, proposal([("惊悚", "刺激"), ("恋爱", "romance"), ("喜剧", "romance")]), "theme"),
    ("no gore but spooky, brainy stuff please", MOVIE, proposal([("恐怖", "spooky")], [("恐怖", "gore")]), "conflict"),
    # Themes that the target does not know, or that cannot be left out there.
    (BRAINY, ANIME, proposal([("惊悚", "烧脑")]), "theme"),
    ("别太虐的 romance", ANIME, proposal([("恋爱", "romance")], [("剧情", "虐")]), "theme"),
    # The wrong side.
    ("换个能笑出声的", MOVIE, proposal(avoid=[("喜剧", "笑出声")]), "theme"),
    (BRAINY, MOVIE, proposal([("心理博弈", "烧脑")], [("心理博弈", "烧脑")]), "theme"),
    # Something is missing.
    ("来点刺激的 romance", MOVIE, proposal([("惊悚", "刺激")]), "theme"),
    ("刺激一点的电影，不要 horror", ANIME, proposal([("惊悚", "刺激")], domain="movie"), "theme"),
    ("想看惊悚又烧脑的动漫", ANIME, proposal([("心理博弈", "烧脑")], domain="anime"), "theme"),
    ("科幻换成烧脑的", ANIME, proposal([("心理博弈", "烧脑")]), "theme"),
    ("something with robots", ANIME, proposal(), "unexplained"),
    ("something with robots", ANIME, proposal(other=["robots"]), "other"),
    # A channel that nobody asked for.
    ("something thrilling please", ANIME, proposal([("热血", "thrilling")], domain="movie"), "channel"),
    ("something thrilling please", ANIME, proposal([("热血", "thrilling")], domain="other"), "channel"),
    ("烧脑的电影", MOVIE, proposal([("心理博弈", "烧脑")], domain="anime"), "channel"),
    ("not anime, something mind-bending", ANIME, proposal([("心理博弈", "mind-bending")]), "channel"),
    # Numbers, units and directions.
    ("烧脑的，90分钟以内", MOVIE, proposal([("心理博弈", "烧脑")], length=("at_most", 80, "minutes")), "length"),
    ("烧脑的，90分钟以内", MOVIE, proposal([("心理博弈", "烧脑")], length=("at_most", 90, "episodes")), "length"),
    ("烧脑的，90分钟以内", MOVIE, proposal([("心理博弈", "烧脑")], length=("at_most", 90, "hours")), "length"),
    ("烧脑的，90分钟以内", MOVIE, proposal([("心理博弈", "烧脑")], length=("at_least", 90, "minutes")), "length"),
    ("烧脑的，90分钟以内", MOVIE, proposal([("心理博弈", "烧脑")], length=("remove_limit", None, None)), "length"),
    ("烧脑的，90分钟以内", MOVIE, proposal([("心理博弈", "烧脑")]), "length"),
    ("烧脑的，90分钟以内", ANIME, proposal([("心理博弈", "烧脑")], length=("at_most", 90, "minutes")), "length"),
    (BRAINY, MOVIE, proposal([("心理博弈", "烧脑")], length=("at_most", 90, "minutes")), "length"),
    (BRAINY, MOVIE, proposal([("心理博弈", "烧脑")], length=("vague", None, None)), "length"),
    (BRAINY, MOVIE, proposal([("心理博弈", "烧脑")], length=("remove_limit", None, None)), "length"),
    ("烧脑的，时长不限", MOVIE, proposal([("心理博弈", "烧脑")]), "length"),
    # The model would rather ask.
    (BRAINY, ANIME, proposal([("心理博弈", "烧脑")], kind="clarify"), "asked"),
])
def test_a_rejected_proposal(message, context, says, reason):
    decision = decide(message, says, context)
    assert (decision.route, decision.reason) == ("rejected", reason)
    assert isinstance(decision.intent, ClarifyIntent)


@pytest.mark.parametrize(("says", "question"), [
    (proposal([("心理博弈", "烧脑")], domain="other"), questions.ONLY_TWO_CHANNELS), (proposal([("心理博弈", "烧脑")], length=("vague", None, None)), questions.WHICH_LENGTH),
    (proposal([("惊悚", "烧脑")]), questions.WHICH_THEME), (proposal([("心理博弈", "费脑子")]), questions.UNCLEAR)])
def test_the_question_fits_what_is_missing(says, question):
    assert decide(BRAINY, says).intent == ClarifyIntent(question=question)


def test_a_wish_that_cannot_be_told_from_nothing():
    decision = decide("maybe a tad different", proposal(), MOVIE)
    assert decision.route in ("guard", "rejected") and isinstance(decision.intent, ClarifyIntent)


@pytest.mark.parametrize("says", [Unavailable("timeout"), Unavailable("busy"), Unavailable("loading"), Unavailable("missing")])
def test_no_answer_is_no_reason_to_guess(says):
    decision = decide("想看烧脑的电影，两小时以内", says)
    assert isinstance(RuleIntentParser().parse("想看烧脑的电影，两小时以内", ANIME), SearchIntent)  # Without "烧脑".
    assert (decision.route, decision.reason) == ("fallback", str(says))
    assert decision.intent == ClarifyIntent(question=questions.UNCLEAR)


def test_every_question_is_a_fixed_one():
    """Neither what was typed nor what the model wrote comes back as an answer."""
    secret = "机密"
    asked = {decide(message, says, context).intent.question for context in (ANIME, MOVIE) for message, says in [
        (f"烧脑的{secret}", proposal([("心理博弈", "烧脑")], other=[secret])), (f"烧脑的{secret}", proposal([("恐怖", secret)], kind="clarify")),
        (f"{secret}年份2020年以后", None), (f"“收藏{secret}”", None)]}
    assert asked and all(secret not in question for question in asked)
    fixed = {value for name, value in vars(questions).items() if name.isupper() and isinstance(value, str)}
    assert asked <= fixed | {questions.cannot_filter("year")}


def test_only_the_message_reaches_the_model_and_titles_do_not():
    model = Model(proposal([("心理博弈", "烧脑")]))
    HybridIntentParser(model).decide("《别人的片》和纸上迷宫看完了，来点烧脑的 Something", ANIME)
    [seen] = model.asked or ["guarded"]
    assert "纸上迷宫" not in seen and "别人的片" not in seen and "科幻" not in seen


# --- The whole way, with a fake Ollama ---------------------------------------------------------------------------

@pytest.fixture
def ollama():
    fake = FakeOllama()
    yield fake
    fake.close()


def test_with_a_server(ollama):
    ollama.says(proposal([("心理博弈", "烧脑")]))
    parser = HybridIntentParser(ollama.model())
    assert parser.parse(BRAINY, ANIME) == SearchIntent(themes=("心理博弈",))
    assert ollama.questions == [{"message": BRAINY}]
    sent = json.dumps(ollama.asked, ensure_ascii=False)
    assert not any(title in sent for title in ANIME.titles)
    parser.parse("收藏第二部", ANIME)
    parser.parse("撤销", ANIME)
    parser.parse("换成电影", ANIME)
    assert len(ollama.questions) == 1


def test_one_line_per_message_without_what_was_said(ollama, caplog):
    caplog.set_level(logging.DEBUG)
    ollama.says(proposal([("心理博弈", "烧脑")]))
    parser = HybridIntentParser(ollama.model())
    for message in (BRAINY, "换成电影", "“收藏第二部”", "烧脑的 romance"):
        parser.parse(message, ANIME)
    ollama.says("{")
    parser.parse(BRAINY, ANIME)
    lines = [json.loads(r.getMessage()) for r in caplog.records if r.name == "prism.metrics"]
    assert [(line["event"], line["route"], line["reason"], line["kind"]) for line in lines] == [
        ("intent", "model", "accepted", "search"), ("intent", "rules", "complete", "search"), ("intent", "guard", "talk", "clarify"),
        ("intent", "rejected", "theme", "clarify"), ("intent", "fallback", "invalid", "clarify")]
    assert [line["model_ms"] is not None for line in lines] == [True, False, False, True, True]
    assert all(line["total_ms"] >= (line["model_ms"] or 0) for line in lines)
    counts = [line["totals"] for line in lines]
    assert sum(counts[-1].values()) == sum(counts[0].values()) + 4
    assert not any(word in caplog.text for word in ("烧脑", "romance", "收藏", "电影"))


# --- Settings ----------------------------------------------------------------------------------------------------

def test_the_rules_are_the_default():
    for settings in (Settings(), Settings.from_env({})):
        assert (settings.intent_mode, settings.intent_timeout, settings.intent_concurrency) == ("rules", 8, 1)
        assert type(make_parser(settings).parser) is RuleIntentParser


def test_hybrid_has_to_be_chosen(monkeypatch):
    made = []
    monkeypatch.setattr(local_model, "LocalModel", lambda *args: made.append(args))
    settings = Settings.from_env({"PRISM_INTENT_MODE": "hybrid", "PRISM_INTENT_TIMEOUT_SECONDS": "5", "PRISM_INTENT_CONCURRENCY": "2"})
    assert type(make_parser(settings).parser) is HybridIntentParser
    assert made == [(5, 2)]


@pytest.mark.parametrize(("env", "problem"), [
    ({"PRISM_INTENT_MODE": "model"}, "^Unknown PRISM_INTENT_MODE: 'model'. Use rules or hybrid or llm_first or agent$"),
    ({"PRISM_INTENT_MODE": ""}, "^Unknown PRISM_INTENT_MODE"),
    *(({"PRISM_INTENT_TIMEOUT_SECONDS": value}, "^PRISM_INTENT_TIMEOUT_SECONDS must be a whole number from 1 to 60$") for value in ("0", "61", "", "1.5", "-1", "inf")),
    *(({"PRISM_INTENT_CONCURRENCY": value}, "^PRISM_INTENT_CONCURRENCY must be a whole number from 1 to 8$") for value in ("0", "9", "", "two")),
])
def test_settings_that_make_no_sense(env, problem):
    with pytest.raises(ValueError, match=problem):
        Settings.from_env(env).validate()
