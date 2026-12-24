import itertools
import re
import time

import pytest

from app.agent.intents import ClarifyIntent, FeedbackIntent, IntentContext, SearchIntent, UndoIntent
from app.agent.lexicon import NUM, number
from app.agent.questions import NOT_RECORDED, NOT_UNDONE
from app.agent.rules import _HELPER_WORDS, RuleIntentParser
from app.schemas import make_filters

ANIME = IntentContext(make_filters("anime", ["心理博弈"], 12), ("纸上迷宫",))
MOVIE = IntentContext(make_filters("movie", ["心理博弈"], 120), ("倒数第七步", "弈局尽头"))


def parse(message, context=MOVIE):
    return RuleIntentParser().parse(message, context)


@pytest.mark.parametrize("message, expected", [
    ("想看心理博弈类动漫，最多12集", dict(domain="anime", themes=("心理博弈",), max_episodes=12)),
    ("换成电影，两小时以内", dict(domain="movie", max_minutes=120)),
    ("从电影换成动漫", dict(domain="anime")),
    ("不看电影了，换成动漫", dict(domain="anime")),
    ("不想看动漫了，换成电影", dict(domain="movie")),
    ("切换到动漫频道", dict(domain="anime")),
    ("换成同类型的电影", dict(domain="movie")),
    ("喜欢悬疑类电影", dict(domain="movie", themes=("悬疑",))),
    ("再加点悬疑", dict(themes=("心理博弈", "悬疑"))),
    ("想看科幻和冒险", dict(themes=("科幻", "冒险"))),
    ("不要心理博弈", dict(themes=())),
    ("不要心理博弈，想看科幻", dict(themes=("科幻",))),
    ("不限主题", dict(themes=())),
    ("不限集数", dict(drop_limit="max_episodes")),
    ("时长不限", dict(drop_limit="max_minutes")),
    ("推荐几部吧", dict()),
])
def test_search(message, expected):
    assert parse(message) == SearchIntent(**expected)


@pytest.mark.parametrize("phrase, minutes", [
    ("两小时以内", 120), ("2小时以内", 120), ("２小时以内", 120), ("两个小时之内", 120), ("一个半小时以内", 90),
    ("1.5小时以内", 90), ("两小时半以内", 150), ("半小时内", 30), ("1小时30分钟以内", 90), ("九十分钟以下", 90),
    ("不超过一百二十分钟", 120), ("最多100分钟", 100), ("不到两小时", 119), ("别超过一百五分钟", 150),
    ("放宽到180分钟", 180),
])
def test_minutes(phrase, minutes):
    assert parse(phrase) == SearchIntent(max_minutes=minutes)


@pytest.mark.parametrize("phrase, episodes", [
    ("12集以内", 12), ("最多看十二集", 12), ("少于12集", 11), ("二十五集以下", 25), ("控制在24集", 24),
])
def test_episodes(phrase, episodes):
    assert parse(phrase, ANIME) == SearchIntent(max_episodes=episodes)


@pytest.mark.parametrize("message", [
    "至少12集", "12集以上", "超过两小时", "不少于90分钟", "12集左右", "12集的动漫", "8集到12集以内", "二三十集以内",
    "少于1集",
])
def test_bounds_the_contract_cannot_express_are_questions(message):
    assert isinstance(parse(message), ClarifyIntent)


@pytest.mark.parametrize("message, expected", [
    ("第二个看过了", dict(action="watched", ordinal=2)),
    ("第2部看过了。", dict(action="watched", ordinal=2)),
    ("第二部电影看过了", dict(action="watched", ordinal=2, domain="movie")),
    ("第一个收藏一下", dict(action="save", ordinal=1)),
    ("第一部我很喜欢", dict(action="like", ordinal=1)),
    ("第一个不想看", dict(action="skip", ordinal=1)),
    ("跳过第二个", dict(action="skip", ordinal=2)),
    ("最后一个看过了", dict(action="watched", ordinal=-1)),
    ("倒数第二个看过了", dict(action="watched", ordinal=-2)),
    ("《弈局尽头》看过了", dict(action="watched", title="弈局尽头")),
    ("倒数第七步看过了", dict(action="watched", title="倒数第七步")),
    ("这部看过了", dict(action="watched")),
    ("看过了", dict(action="watched")),
    ("第二个看过了，还有别的吗？", dict(action="watched", ordinal=2)),
])
def test_feedback(message, expected):
    assert parse(message) == FeedbackIntent(**expected)


@pytest.mark.parametrize("message", [
    "第二个没看过", "第二个还没看", "第二个不喜欢", "取消收藏第二个", "不要跳过第二个",
    "第二个看过了吗？", "第一个和第二个都看过了", "前两个看过了", "都看过了",
    "第一个看了一半", "看过的不要再推荐了", "想看第二个",
    "第二个看过了，很喜欢", "第二个看过了，换成动漫", "第零个看过了",
    "撤销第二个", "不要撤销", "撤销，换成动漫",
    "换成游戏", "动画电影", "动漫和电影都行", "想看侦探类的", "不要悬疑", "你好", "！！！",
])
def test_ambiguous_or_unsupported_messages_are_questions(message):
    assert isinstance(parse(message), ClarifyIntent)


@pytest.mark.parametrize("message", [
    "撤销", "撤回刚才的", "点错了", "撤销！", "撤销吧，谢谢", "算了，撤销吧", "帮我撤销一下", "我想撤销",
    "把刚才的撤销了", "撤销上一次反馈", "不小心点错了", "不好意思，点错了", "搞错了，撤销", "撤销，点错了",
])
def test_undo(message):
    assert parse(message) == UndoIntent()


def test_undo_may_name_the_feedback_it_expects():
    assert parse("撤销刚才的收藏") == UndoIntent(action="save")
    assert parse("标记看过点错了") == UndoIntent(action="watched")


# Wrapping an instruction in any of these turns it into something else. Every pair must ask.
NOT_INSTRUCTIONS = [
    "怎么{}？", "如何{}", "为什么{}", "什么是{}", "{}是什么意思？", "{}会怎样", "{}有什么用", "我想知道如何{}",
    "谁{}", "谁让你{}的", "什么时候{}", "有没有办法{}", "{}？", "{}了吗", "{}，对吗", "{}，可以吗？", "要不要{}", "是不是要{}",
    "别{}", "不要{}", "先别{}", "不用{}", "不需要{}", "千万别{}", "不许{}", "没必要{}", "别擅自{}", "我没让你{}", "我没说要{}",
    "不是要{}", "别 {}", "怎么 {}",
    "如果{}", "要是{}呢？", "万一{}怎么办", "如果，{}", "比如{}", "他说{}",
]
INSTRUCTIONS = [
    "撤销", "撤销刚才的反馈", "第二个看过了", "把第二部标成看过", "收藏第一个", "跳过第二个", "《弈局尽头》看过了", "这部很喜欢",
    "换成动漫", "切换到电影频道", "不限片长", "不限主题", "90分钟以内", "最多12集", "再加点悬疑", "想看悬疑", "推荐科幻动漫",
]


@pytest.mark.parametrize("frame", NOT_INSTRUCTIONS)
@pytest.mark.parametrize("context", [ANIME, MOVIE], ids=["anime", "movie"])
def test_talking_about_an_instruction_is_not_giving_it(frame, context):
    acted = {m: r for m in map(frame.format, INSTRUCTIONS)
             if not isinstance(r := parse(m, context), ClarifyIntent)}
    assert acted == {}


@pytest.mark.parametrize("command", INSTRUCTIONS)
def test_the_same_instructions_work_when_given(command):
    assert not isinstance(parse(command), ClarifyIntent)


WRITES = ["撤销", "第二部看过了", "收藏第二部", "跳过第一部", "《弈局尽头》很喜欢"]


@pytest.mark.parametrize("frame", [
    "“{}”", "\"{}\"", "'{}'", "‘{}’", "`{}`", "「{}」", "『{}』", "“{}”，这是模板", "{} is just an example", "he said {}", "my friend told me {}",
    "Template: {}", "if {}", "what if {}", "don't {}", "don’t {}", "please do not {}", "never {}", "translate {}", "what does {} mean",
    "the button says {}", "according to him {}", "maybe {}", "{} or whatever they call it"])
def test_a_command_that_is_only_shown_writes_nothing(frame):
    """In the default mode as well. The question says which write did not happen."""
    for command in WRITES:
        for context in (ANIME, MOVIE):
            intent = parse(frame.format(command), context)
            assert isinstance(intent, ClarifyIntent), command
            assert intent.question == (NOT_UNDONE if command == "撤销" else NOT_RECORDED)


@pytest.mark.parametrize("frame", ["{}", "ok {}", "please {}, thanks", "hey, {}!", "{} lol", "hi Prism, {}", "could you please {}", "{} asap"])
def test_a_command_with_harmless_english_still_writes(frame):
    for command in WRITES:
        if "please" in frame and "看过" in command:
            continue  # "Could you 看过" asks for nothing that has happened.
        assert parse(frame.format(command), MOVIE) == parse(command, MOVIE)
        assert not isinstance(parse(command, MOVIE), ClarifyIntent)
    for message in ("I’ve 看过了 第二部", "I've 看过了 第二部", "第二部看过了, it's good", "第二部看过了 with my friends", "thank you, 第二部看过了",
                    "第二部看过了 but 不好看", "not bad, 第二部看过了"):
        assert parse(message, MOVIE) == FeedbackIntent(action="watched", ordinal=2)


@pytest.mark.parametrize("message", ["my friend 看过第二部", "my wife 喜欢第一部", "you 看过第二部", "with luck 看过第二部", "she 收藏了第二部"])
def test_what_others_did_is_not_recorded(message):
    for context in (ANIME, MOVIE):
        assert isinstance(parse(message, context), ClarifyIntent)


def test_words_in_a_title_raise_no_doubt():
    context = IntentContext(make_filters("movie", []), ("He Said Maybe", "Up"))
    assert parse("收藏 He Said Maybe", context) == FeedbackIntent(action="save", title="He Said Maybe")
    assert parse("Up 看过了", context) == FeedbackIntent(action="watched", title="Up")
    assert parse("收藏《If I Said No》", context) == FeedbackIntent(action="save", title="If I Said No")


def test_ways_of_giving_feedback_that_must_keep_working():
    items = {"第二个": dict(ordinal=2), "第二部": dict(ordinal=2), "最后一个": dict(ordinal=-1),
             "《弈局尽头》": dict(title="弈局尽头"), "这部": {}}
    phrases = {
        "watched": ["{}看过了", "{}我已经看过了", "{}早就看完了", "{}去年看过", "{}三年前看过", "{}看过两遍了",
                    "{}跟朋友一起看过", "{}在电影院看过", "我看过{}", "把{}标成看过", "麻烦把{}标记为已看",
                    "嗯，{}看过了", "{}看过了，还有别的吗？", "{}看过了，换一个", "{}看过了，不好看", "{}看过了👍"],
        "save": ["收藏{}", "帮我收藏{}", "{}收藏一下", "把{}加入片单", "把{}放进收藏夹", "{}稍后看"],
        "like": ["{}很喜欢", "我特别喜欢{}", "{}真的很喜欢", "给{}点赞"],
        "skip": ["跳过{}", "{}跳过吧，谢谢", "{}不想看", "我不看{}了", "对{}没兴趣", "{}不感兴趣，换一个"],
    }
    for action, templates in phrases.items():
        for template, (item, reference) in itertools.product(templates, items.items()):
            result = parse(template.format(item))
            assert isinstance(result, FeedbackIntent), template.format(item)
            assert result.model_dump(exclude_none=True, exclude={"kind", "domain"}) == {"action": action, **reference}


@pytest.mark.parametrize("message, expected", [
    ("有没有悬疑动漫？", dict(domain="anime", themes=("悬疑",))),
    ("可以推荐两小时以内的电影吗？", dict(domain="movie", max_minutes=120)),
    ("能推荐几部科幻动漫吗", dict(domain="anime", themes=("科幻",))),
    ("什么悬疑电影好看", dict(domain="movie", themes=("悬疑",))),
    ("那动漫呢？", dict(domain="anime")),
])
def test_asking_for_something_to_watch_is_a_request(message, expected):
    assert parse(message) == SearchIntent(**expected)


@pytest.mark.parametrize("message, expected", [
    ("为什么都是电影？换成动漫", dict(domain="anime")),
    ("没什么好看的，换成动漫", dict(domain="anime")),
    ("没意思，换成科幻", dict(themes=("科幻",))),
    ("心情不好，来点治愈的", dict(themes=("治愈",))),
    ("心情不好来点治愈的", dict(themes=("治愈",))),
    ("如果可以的话，换成动漫", dict(domain="anime")),
    ("不如换成动漫", dict(domain="anime")),
    ("电影看腻了，换成动漫", dict(domain="anime")),
    ("不看电影看动漫", dict(domain="anime")),
    ("不要心理博弈要科幻", dict(themes=("科幻",))),
    ("心理博弈看腻了", dict(themes=())),
    ("换成动漫，不要太长", dict(domain="anime")),
    ("想看不太长的动漫", dict(domain="anime")),
    ("推荐点动漫，比如悬疑的", dict(domain="anime", themes=("悬疑",))),
])
def test_a_wish_survives_the_complaint_next_to_it(message, expected):
    assert parse(message) == SearchIntent(**expected)


@pytest.mark.parametrize("message", [
    "不想要悬疑", "别推荐悬疑片", "讨厌悬疑片", "对悬疑不感兴趣", "悬疑就算了", "来部不悬疑的电影", "不要恐怖 悬疑",
    "不是不想看悬疑", "除了悬疑还想看科幻", "不要90分钟以内的", "别取消片长限制", "不看电影了", "换成动漫，不要同类型的",
])
def test_what_is_refused_is_never_searched_for(message):
    assert isinstance(parse(message), ClarifyIntent)


def test_naming_a_work_that_is_not_listed_does_not_mark_the_only_one_that_is():
    assert isinstance(parse("弈局尽头看过了", ANIME), ClarifyIntent)


def test_theme_word_that_is_also_a_title_is_a_theme():
    context = IntentContext(make_filters("anime"), ("日常",))
    assert parse("喜欢日常类动漫", context) == SearchIntent(domain="anime", themes=("日常",))
    assert parse("《日常》看过了", context) == FeedbackIntent(action="watched", title="日常")


@pytest.mark.parametrize("text, value", [
    ("十", 10), ("十二", 12), ("二十", 20), ("一百二", 120), ("一百零二", 102), ("一百二十五", 125),
    ("半", 0.5), ("1.5", 1.5), ("二三十", None),
])
def test_number(text, value):
    assert number(text) == value


def test_a_number_is_not_tried_again_from_each_of_its_digits():
    """A thousand digits without a unit once took half a second, in every pattern that looks for a number."""
    assert [m.start() for m in re.finditer(f"(?={NUM})", "1234集")] == [0]
    assert [m[0] for m in re.finditer(NUM, "12.5小时，345分钟，第2部，二十四集")] == ["12.5", "345", "2", "二十四"]


def test_long_repetitive_messages_stay_cheap():
    """Nested repetition once made "不切换切换切换…" take seconds at 44 characters."""
    clashes = [(a, b) for a, b in itertools.permutations(_HELPER_WORDS, 2) if b.startswith(a)]
    assert clashes == []
    for prefix, unit in itertools.product(["不", "别", "有"], ["切换", "换成", "需要", "有电影", "第一", "1"]):
        started = time.perf_counter()
        parse((prefix + unit * 1000)[:1000])
        assert time.perf_counter() - started < 1, (prefix, unit)
