"""What the hybrid parser takes a message to say for certain. All sentences are made up."""
import pytest

from app.agent import doubt, evidence, instruction
from app.agent.evidence import AGAINST, EITHER, FOR
from app.agent.lengths import Length, freed, is_vague_length, lengths, without_lengths

EPISODES, MINUTES = "max_episodes", "max_minutes"


def read(message, *titles):
    return evidence.prepare(message, titles)


# --- Lengths -----------------------------------------------------------------------------------------------------

@pytest.mark.parametrize(("message", "unit", "limit"), [
    ("under two hours", MINUTES, 119), ("a film under 2 hours", MINUTES, 119), ("less than ninety-five minutes", MINUTES, 94), ("sub 90 min", MINUTES, 89),
    ("shorter than two hrs", MINUTES, 119), ("<120分钟", MINUTES, 119), ("不到两小时", MINUTES, 119), ("fewer than 13 episodes", EPISODES, 12), ("under two hours max", MINUTES, 119),
    ("2 hours or less", MINUTES, 120), ("two hours max", MINUTES, 120), ("two hours tops", MINUTES, 120), ("at most 13 episodes", EPISODES, 13),
    ("no more than 90 minutes", MINUTES, 90), ("nothing over 2.5 hours", MINUTES, 150), ("not longer than 100 mins", MINUTES, 100),
    ("don't go over 100 minutes", MINUTES, 100), ("don’t go over 100 minutes", MINUTES, 100), ("within ninety minutes", MINUTES, 90),
    ("an hour and a half max", MINUTES, 90), ("two and a half hours max", MINUTES, 150), ("half an hour at most", MINUTES, 30),
    ("1h40 max", MINUTES, 100), ("1h 30m or less", MINUTES, 90), ("one hour forty tops", MINUTES, 100), ("one hundred and twenty minutes max", MINUTES, 120),
    ("两小时以内", MINUTES, 120), ("两个半钟头以内", MINUTES, 150), ("不要超过一个半小时", MINUTES, 90), ("别超过100分钟", MINUTES, 100),
    ("一百分钟封顶", MINUTES, 100), ("1小时40分以内", MINUTES, 100), ("一小时零五分钟以内", MINUTES, 65), ("最多 2h", MINUTES, 120),
    ("1.5小时内", MINUTES, 90), ("２小时以内", MINUTES, 120), ("二十四集以下", EPISODES, 24), ("12 eps max", EPISODES, 12), ("十二集封顶", EPISODES, 12),
])
def test_an_upper_limit(message, unit, limit):
    [found] = lengths(read(message))
    assert (found.unit, found.limit) == (unit, limit)


@pytest.mark.parametrize("message", [
    "at least two hours", "over two hours", "not under two hours", "两小时以上", "至少90分钟", "不少于12集", "超过两小时",  # Lower bounds.
    "about 90 min", "大概两小时", "两小时出头", "两小时左右", "a 90-minute movie", "12集",  # No bound that anybody could rely on.
    "between 90 and 120 minutes", "90到120分钟", "每集20分钟以内", "20 min per episode", "90到120分钟以内", "under 20 minutes per episode", "at least 90 minutes max",  # Neither is about the whole work.
    "90+ minutes", "up to a dozen episodes", "两个多小时以内", "几十集以内", "a few episodes max",  # Nobody can say how much.
])
def test_no_upper_limit(message):
    [*_, found] = lengths(read(message))
    assert found.limit is None


@pytest.mark.parametrize("message", ["the first two movies", "第二部", "2020 年", "评分 8 分", "one movie please", "说话的艺术", "am I late", "4 me"])
def test_no_length_at_all(message):
    assert lengths(read(message)) == []


def test_half_minutes_are_cut_off():
    assert Length(MINUTES, 100.5, "below").limit == 100
    assert Length(MINUTES, 1, "below").limit is None


@pytest.mark.parametrize(("message", "names"), [
    ("不限集数", {EPISODES}), ("取消时长限制", {MINUTES}), ("时长无所谓", {MINUTES}), ("时长我不在乎", {MINUTES}), ("片长不限", {MINUTES}), ("不限长度", {None}),
    ("多长都行", {None}), ("没有时长限制", {MINUTES}), ("drop the runtime limit", {MINUTES}), ("no time limit", {MINUTES}), ("no limits", {None}), ("no episode limit", {EPISODES}), ("without any runtime limit", {MINUTES}), ("any length", {None}),
    ("remove the episode cap", {EPISODES}), ("runtime does not matter", {MINUTES}), ("runtime doesn't matter", {MINUTES}),
    ("不要时间太长", set()), ("any length under two hours", set()), ("no long episodes", set()), ("别超过两小时", set()), ("没有时间看长的", set()),
])
def test_limits_that_are_taken_back(message, names):
    assert freed(read(message)) == names


@pytest.mark.parametrize(("message", "vague"), [
    ("短一点", True), ("别太长", True), ("不要太长", True), ("something short", True), ("a quick anime", True), ("not too long", True), ("keep it short", True),
    ("短一点，90分钟以内", False), ("太长了", False), ("想看很久了", False), ("long time no see", False),
])
def test_lengths_without_a_number(message, vague):
    assert is_vague_length(read(message)) is vague


def test_words_that_belong_to_a_number_go_with_it():
    assert without_lengths(read("电影，不要超过两小时")).strip() == "电影,"
    assert without_lengths(read("no more than 90 minutes, sci-fi")).strip() == ", sci-fi"
    assert evidence.unexplained(read("actually forget the genre, just give me something under an hour and a half")) == ""


# --- Themes and channels -----------------------------------------------------------------------------------------

@pytest.mark.parametrize(("message", "sides"), [
    ("喜剧", {"喜剧": FOR}), ("想看搞笑的", {"喜剧": FOR}), ("sci-fi please", {"科幻": FOR}), ("来点 romance", {"恋爱": FOR}),
    ("不要恐怖", {"恐怖": AGAINST}), ("no horror", {"恐怖": AGAINST}), ("horror-free", {"恐怖": AGAINST}), ("恐怖就算了", {"恐怖": AGAINST}),
    ("对恐怖片没兴趣", {"恐怖": AGAINST}), ("战争除外", {"战争": AGAINST}), ("without any war please", {"战争": AGAINST}), ("don't show me horror", {"恐怖": AGAINST}),
    ("喜剧，不要恐怖", {"喜剧": FOR, "恐怖": AGAINST}), ("no horror. comedy please", {"喜剧": EITHER, "恐怖": AGAINST}),
    ("no horror, romance or war", {"恐怖": AGAINST, "恋爱": EITHER, "战争": EITHER}),
    ("恐怖不要喜剧要", {"恐怖": EITHER, "喜剧": EITHER}), ("不是不想看恐怖片", {"恐怖": EITHER}), ("不要恐怖的喜剧", {"恐怖": AGAINST, "喜剧": EITHER}),
])
def test_what_is_asked_for_and_what_is_refused(message, sides):
    found = {theme: mention.side for mention in evidence.themes(read(message)) for theme in mention.means}
    assert found == sides


@pytest.mark.parametrize(("message", "means"), [
    ("mystery", {"悬疑", "推理"}), ("scary", {"恐怖", "惊悚"}), ("rom-com", {"恋爱", "喜剧"}), ("action", {"动作", "热血"}), ("slice of life", {"日常"}),
    ("high school", {"校园"}), ("wards", None), ("contraction", None), ("watch history", None),
])
def test_english_words_may_mean_several_themes(message, means):
    assert [{*mention.means} for mention in evidence.themes(read(message))] == ([means] if means else [])


@pytest.mark.parametrize(("message", "channels"), [
    ("换成电影", {"movie": FOR}), ("show me films", {"movie": FOR}), ("some anime", {"anime": FOR}), ("看番", {"anime": FOR}), ("来部电视剧", {"other": FOR}),
    ("from anime to movies", {"anime": AGAINST, "movie": FOR}), ("把动漫换成电影", {"anime": AGAINST, "movie": FOR}), ("not anime, a movie", {"anime": AGAINST, "movie": FOR}),
    ("为什么都是动漫？换成电影", {"movie": FOR}), ("看过太多动漫了，换成电影", {"movie": FOR}), ("sick of anime, give me films", {"anime": AGAINST, "movie": FOR}),
    ("mind games", {}), ("games", {"other": FOR}), ("a drama", {}), ("anime series", {"anime": FOR}),
])
def test_channels(message, channels):
    assert evidence.channels(read(message)) == channels


@pytest.mark.parametrize(("message", "kind"), [
    ("2020年以后上映的", "year"), ("只要九十年代的", "year"), ("movies from the 90s", "year"), ("最新的动漫", "year"), ("a recent film", "year"), ("newer movies", "year"),
    ("评分八分以上", "rating"), ("rated above 8", "rating"), ("豆瓣高分", "rating"), ("four-star films", "rating"), ("8.5分以上", "rating"),
    ("国产科幻", "place"), ("a korean film", "place"), ("日本动漫", "place"), ("japanese anime", "place"), ("中文配音", "language"), ("dubbed anime", "language"),
    ("某某导演的", "people"), ("starring somebody", "people"), ("得过奖项的", "award"), ("经典科幻", "popularity"), ("underrated films", "popularity"),
    ("小说改编", "source"), ("based on a novel", "source"), ("适合孩子看的", "audience"), ("family-friendly", "audience"), ("免费的", "platform"), ("已完结的", "status"),
    ("90分钟以内", None), ("第二部", None), ("一年级的故事", None), ("星期天看", None), ("I started again", None), ("time to relax", None),
])
def test_demands_that_no_field_can_hold(message, kind):
    assert evidence.unsupported(read(message)) == kind


@pytest.mark.parametrize(("message", "rest"), [
    ("不限年份，换成电影", "换成电影"), ("评分无所谓，换成电影", "换成电影"), ("取消评分限制", ""), ("any year", ""), ("movies, any year is fine", "movies"),
    ("I don't care about ratings, films please", None), ("年份不限的科幻片", "的科幻片"),
    ("科幻电影，哪年的都行", "科幻电影"), ("科幻电影，不管哪年的", "科幻电影"), ("新片老片都行，换成电影", "换成电影"), ("不限主题和年份", "不限主题"), ("不限年份和主题", "不限主题"), ("主题和年份不限", "主题不限"), ("年份和主题不限", "主题不限"), ("年份和评分都不限", ""), ("不限演员", ""), ("字幕无所谓", ""), ("评分高低都行", ""),
    ("any director is fine, films", None), ("收藏《不限年份》，评分无所谓", "收藏《不限年份》"),
])
def test_demands_that_are_waived(message, rest):
    found, waived = evidence.without_waived(message)
    assert waived and (rest is None or found == rest)
    assert evidence.unsupported(read(found)) is None


@pytest.mark.parametrize("message", ["不看评分低的", "年份要新一点", "no old movies", "any year after 2010", "取消2020年以前的", "2015年以后的都行", "8分以上都可以", "不要国产的"])
def test_demands_that_only_look_waived(message):
    found, _ = evidence.without_waived(message)
    assert evidence.unsupported(read(found))


def test_titles_are_no_words():
    text = read("第一部叫恐怖电影院吗，《喜剧之夜》呢", "恐怖电影院")
    assert evidence.themes(text) == [] and evidence.channels(text) == {}
    assert "恐怖" not in evidence.for_model(text) and "喜剧" not in evidence.for_model(text)
    # Short English titles are words more often than titles. In 《》 they are not.
    assert "up" in read("Up to 100 minutes", "Up")
    assert "up" not in read("《Up》好看", "Up")


@pytest.mark.parametrize(("said", "side", "means"), [
    ("笑出声", FOR, set()), ("吓人", AGAINST, {"恐怖"}), ("别太吓人", AGAINST, {"恐怖"}), ("喜剧", None, set()), ("", None, set()), ("，", None, set()),
])
def test_words_that_somebody_claims_to_have_found(said, side, means):
    words = evidence.quoted(read("换个能笑出声的，别太吓人"), said)
    assert (words.side, {*words.means}) == (side, means)


def test_the_name_of_a_theme_stands_for_its_other_names():
    assert evidence.quoted(read("想看打仗的片子"), "战争").side == FOR
    assert evidence.quoted(read("film about art"), "ar").side is None  # Part of a word is no word.


# --- What is left over -------------------------------------------------------------------------------------------

@pytest.mark.parametrize("message", [
    "Same vibe, but make it a movie under two hours.", "show me sci-fi movies", "movies tops 90 min, no horror", "我妈想看打仗的片子，两个小时之内", "let's watch a funny anime tonight",
    "来点 romance 的 anime，24集以内", "for my parents, a comedy film please",
])
def test_every_word_is_accounted_for(message):
    assert evidence.unexplained(read(message)) == ""


@pytest.mark.parametrize(("message", "word"), [
    ("a movie with robots", "robots"), ("想看讲厨师的电影", "厨师"), ("movies for my hamster", "hamster"), ("two hour movie marathon", "marathon")])
def test_words_that_somebody_has_to_interpret(message, word):
    assert word in evidence.unexplained(read(message))


# --- Instructions and talk ---------------------------------------------------------------------------------------

@pytest.mark.parametrize("message", [
    "“换成电影”", "\"show me movies\"", "`收藏第二部`", "「撤销」", "模板：换成电影", "Template: 换成电影", "example: switch to movies", "翻译一下：换成电影",
    "朋友说换成电影", "他让我换成电影", "he said switch to movies", "what if I asked for movies", "if I say 换成电影", "如果我想看电影呢", "假设现在换成电影",
    "how do I switch to movies?", "what does sci-fi mean?", "怎么换成电影？", "just asking, can you do movies?", "don't switch to movies", "never save anything",
    "Is sci-fi popular here?", "are these movies?", "为什么都是动漫？", "why anime",
])
def test_only_talk(message):
    assert instruction.only_talks(read(message))


@pytest.mark.parametrize("message", [
    "换成电影", "show me movies", "any good anime?", "can you find me a war film?", "what's a good comedy?", "what are some good fantasy anime?", "有没有科幻电影？",
    "有 funny 的 movie 吗？", "为什么都是动漫？换成电影", "if you have any war movies, show me those", "如果可以的话，来点喜剧", "how about a movie?",
    "do you have any war movies?", "is there a good comedy?", "movies, for example comedies", "I'm free tonight, something funny please", "不怎么喜欢恐怖片，来点喜剧",
])
def test_a_wish(message):
    assert not instruction.only_talks(read(message))


@pytest.mark.parametrize(("message", "about"), [
    ("第二部好看吗", True), ("the second movie was boring", True), ("save the second one", True), ("save the second one, show me comedies", True), ("undo that", True), ("《甲》讲什么", True),
    ("第二部太长了，换90分钟以内的", False), ("the second one is too long, show me shorter ones", False), ("last week I saw nothing", False), ("in the first place", False), ("把片长压到两小时以内，还是这个味儿", False),
])
def test_words_about_a_work_on_screen(message, about):
    assert instruction.is_about_an_item(read(message)) is about


@pytest.mark.parametrize("message", [
    "if I said 收藏第二部", "he said 收藏第二部", "Template: 收藏第二部", "“收藏第二部”，这是模板", "don't 收藏第二部", "收藏第二部 maybe", "收藏第二部 or whatever they call it",
    "please do not 收藏第二部", "translate 收藏第二部", "收藏第二部 is what the button does", "don’t 收藏第二部", "`收藏第二部`", "'收藏第二部'", "「撤销」",
    "my friends want to 收藏第二部", "according to him 收藏第二部", "I want to 看完第二部", "看完第二部 tonight", "can you 看完第二部", "nah 收藏第二部",
])
def test_a_write_that_may_be_none(message):
    assert doubt.is_doubtful_write(read(message))


@pytest.mark.parametrize("message", ["收藏第二部", "第二部看过了 nice", "please 收藏第二部, thanks", "OK 撤销", "收藏第二部，谢谢", "I already 看过了 第二部 last week",
    "could you please 收藏第二部", "I want to 收藏第二部", "I'd like to 跳过第二部", "收藏第二部 for later", "收藏第二部 tonight", "help me 收藏第二部 right now",
    "第二部看过了 omg", "第二部看过了, best movie ever", "thank you so much, 收藏第二部", "hi Prism, 撤销", "“第二部”收藏"])
def test_a_write_beyond_doubt(message):
    assert not doubt.is_doubtful_write(read(message))


@pytest.mark.parametrize(("message", "more"), [
    ("第二部看过了，来点悬疑的", True), ("收藏第二部，再来点 sci-fi", True), ("第二部看过了，推荐2010年以后的", True), ("收藏第二部，换成电影", True),
    ("第一部我看过，再推几部节奏快的", True), ("收藏第二部，再来几部讲厨师的", True),
    ("第二部看过了，换一个", False), ("第二部看过了，还有别的吗？", False), ("第二部看过了，给我换一批", False), ("第一部不喜欢，换个别的看看", False),
    ("收藏第二部，再推荐几部", False), ("第二部看过了，再推几部", False), ("第二部看过了，再来几部类似的", False), ("第二部跳过，太恐怖了", False), ("推荐的第二部悬疑片看过了", False), ("第二部电影看过了，挺无聊的", False),
])
def test_a_wish_next_to_a_write(message, more):
    assert instruction.wants_more_than_feedback(read(message)) is more
