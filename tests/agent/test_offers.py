"""What counts as saying how one feels, as agreeing and as declining. No model takes part."""
import pytest

from app.agent import offers
from app.agent.intents import SearchIntent
from app.schemas import make_filters

MOVIE, ANIME = make_filters("movie"), make_filters("anime")
LIGHT = SearchIntent(domain="movie", themes=("喜剧",), max_minutes=90)


@pytest.mark.parametrize("message", [
    "今天有点累", "今天有点累。", "好累啊", "累死了", "最近压力好大", "心情不好", "想放松一下", "累了，想看点轻松的", "有什么轻松的吗？", "今天真的好累…",
    "加班一天，好累"])
def test_a_feeling_gets_an_offer_and_one_question(message):
    reply, offer = offers.propose(message, MOVIE, (), True)
    assert reply == "那今晚咱们看点轻松的吧。想看 90 分钟以内的喜剧吗？" and offer == LIGHT


@pytest.mark.parametrize("message", [
    "如果我今天很累呢？", "假如我累了", "我朋友今天有点累", "他很无聊", "我不累", "一点都不累", "没那么累", "累不累", "累吗", "你累吗？", "昨天很累",
    "今天有点累，想看喜剧", "有点累，90分钟以内", "不想看累的", "这部很无聊", "无聊的片子", "困难", "第二部看累了", "撤销", "想看科幻", "他说他累了", "",
    "别说我累", "今天有点累，第二部看过了", "主角很累的电影"])
def test_anything_else_is_left_to_the_parser(message):
    assert offers.propose(message, MOVIE, (), True) is None


@pytest.mark.parametrize("message, filters, avoided, question, offer", [
    ("今天有点累", ANIME, (), "想看 12 集以内的喜剧动漫吗？", {"domain": "anime", "themes": ("喜剧",), "max_episodes": 12}),
    ("今天有点累，看点动漫", MOVIE, (), "想看 12 集以内的喜剧动漫吗？", {"domain": "anime", "themes": ("喜剧",), "max_episodes": 12}),
    ("今天有点累", MOVIE, ("喜剧",), "想看 90 分钟以内的冒险片吗？", {"domain": "movie", "themes": ("冒险",), "max_minutes": 90}),
    ("今天有点累", make_filters("movie", length_limit=80), (), "想看 80 分钟以内的喜剧吗？",
     {"domain": "movie", "themes": ("喜剧",), "max_minutes": 80}),
    ("好无聊", MOVIE, (), "想看 120 分钟以内的动作片吗？", {"domain": "movie", "themes": ("动作",), "max_minutes": 120}),
])
def test_it_fits_what_is_already_known(message, filters, avoided, question, offer):
    reply, proposed = offers.propose(message, filters, avoided, True)
    assert reply.endswith("。" + question) and reply.count("？") == 1 and proposed == SearchIntent(**offer)


def test_nothing_is_offered_that_is_already_there():
    there = make_filters("movie", ["喜剧"], 90)
    reply, offer = offers.propose("今天有点累", there, (), True)
    assert offer is None and "？" not in reply
    assert offers.propose("今天有点累", there, (), False)[1] == LIGHT  # Nothing is there yet.
    assert offers.propose("今天有点累", MOVIE, ("喜剧", "冒险", "奇幻"), True) is None


@pytest.mark.parametrize("message", ["好", "好的", "好啊！", "可以", "行", "嗯嗯", "要", "想看", "来吧", "OK", "yes", "好，就看这个", "没问题"])
def test_yes(message):
    assert offers.answer(message, LIGHT.model_dump(mode="json")) == LIGHT


@pytest.mark.parametrize("message", ["不用了", "算了", "不", "不要", "不想看", "先不用", "不用了，谢谢", "No"])
def test_no(message):
    assert offers.answer(message, LIGHT.model_dump(mode="json")) is False


@pytest.mark.parametrize("message", [
    "好，但是要恐怖片", "可以吗", "好不好", "不好", "好看吗", "好累", "谢谢", "第一部", "如果我说好呢", "他说好", "想看科幻", "好的电影", "要恐怖片", "要是可以呢",
    "对不起", "不是", "是吗", "行不行", "", "。"])
def test_neither(message):
    assert offers.answer(message, LIGHT.model_dump(mode="json")) is None


@pytest.mark.parametrize("offer", [{"domain": "tv"}, {"kind": "undo"}, {"kind": "search", "themes": ["没有的主题"] * 30}, "x", 1])
def test_an_offer_nobody_understands_any_more_is_not_carried_out(offer):
    assert offers.answer("好", offer) is None


@pytest.mark.parametrize(("message", "more"), [
    ("有没有类似的？", True), ("那有类似的吗", True), ("再来点类似的", True), ("来几部差不多的", True), ("还有跟它差不多的吗", True), ("有类似的动漫吗", True),
    ("anything similar?", True), ("something like that", True), ("Do you have anything similar?", True),
    # These agree with something, name what it is to be like, or say something else.
    ("差不多吧", False), ("一样的", False), ("推荐类似第一部的", False), ("来点类似星门守卫的", False), ("没有类似的感觉", False), ("类似的不要", False), ("I like that", False)])
def test_more_of_the_same_kind(message, more):
    assert offers.similar(message) is more


@pytest.mark.parametrize(("message", "channel"), [("推荐几部犯罪片", None), ("犯罪电影", "movie"), ("犯罪番", "anime"), ("crime films", "movie"), ("电影或动漫", None), ("anime", "anime")])
def test_the_channel_that_a_message_names(message, channel):
    assert offers.channel(message) == channel
