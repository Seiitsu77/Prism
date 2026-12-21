import pytest

from app.agent.intents import ClarifyIntent, FeedbackIntent, IntentContext, SearchIntent, UndoIntent
from app.agent.rules import RuleIntentParser, _number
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
    ("漫画改编的动漫", dict(domain="anime")),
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
    "换成游戏", "动画电影", "动漫和电影都行", "想看侦探类的", "不要恐怖", "你好", "！！！",
])
def test_ambiguous_or_unsupported_messages_are_questions(message):
    assert isinstance(parse(message), ClarifyIntent)


@pytest.mark.parametrize("message", ["撤销", "撤回刚才的", "点错了"])
def test_undo(message):
    assert parse(message) == UndoIntent()


def test_theme_word_that_is_also_a_title_is_a_theme():
    context = IntentContext(make_filters("anime"), ("日常",))
    assert parse("喜欢日常类动漫", context) == SearchIntent(domain="anime", themes=("日常",))
    assert parse("《日常》看过了", context) == FeedbackIntent(action="watched", title="日常")


@pytest.mark.parametrize("text, value", [
    ("十", 10), ("十二", 12), ("二十", 20), ("一百二", 120), ("一百零二", 102), ("一百二十五", 125),
    ("半", 0.5), ("1.5", 1.5), ("二三十", None),
])
def test_number(text, value):
    assert _number(text) == value
