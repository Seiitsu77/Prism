"""The genres of movies, and how people name them or say that they do not want one.

Only used when a message is about movies. Everything here rewrites it into words that the parser in rules.py
already understands, so there is one grammar, and messages about anime never get here.
"""
from __future__ import annotations

import re

from app.agent.lexicon import MARKS, THEME

# The first genres that the recommendation module maps, as it writes them. Only these can be ruled out.
MOVIE_GENRES = ("剧情", "喜剧", "纪录", "恐怖", "动作", "冒险", "奇幻", "犯罪", "恋爱", "科幻", "历史", "战争", "惊悚")

_SYNONYMS = {
    "喜剧": "搞笑 爆笑 幽默",
    "纪录": "纪录片 记录片 纪实片 纪实",
    "恐怖": "鬼片 吓人",
    "动作": "武打 打斗",
    "冒险": "探险 历险",
    "奇幻": "魔幻",
    "犯罪": "罪案 警匪 黑帮",
    "恋爱": "爱情 浪漫 言情",
    "科幻": "科学幻想",
    "战争": "打仗",
    "惊悚": "惊悚 惊栗 惊慄",
}
_NAMES = {name: genre for genre, names in _SYNONYMS.items() for name in names.split()}
# A title on screen that is also one of these only counts inside 《》.
WORDS = frozenset(MOVIE_GENRES) | _NAMES.keys()

_NAME = re.compile("|".join(sorted(map(re.escape, _NAMES), key=len, reverse=True)))
# "剧情好的电影" and "快点动作" are not about a genre, so these need something next to them that says so.
_ALSO_PLAIN = "剧情|动作|纪录"
_AS_GENRE = re.compile(
    rf"(?:{_ALSO_PLAIN})(?=片|类|型|题材|向(?!来)|电影|影片|元素)"
    rf"|(?:^|(?<=[,。;!?~…\s看要爱欢找含怕部些除加是厌和、或跟与及/{''.join(MARKS)}])|(?<=来点|看点|要点|有点|排除|屏蔽|过滤|取消|去掉|{'|'.join(MOVIE_GENRES)}))"
    rf"(?:{_ALSO_PLAIN})(?=$|[,。;!?~…\s和、或跟与及/呢吧吗]|的(?:$|[,。;!?~…\s])|不要|不看|不想|除外|以?外|之外|就?算了|[看听]?[腻烦够]了"
    rf"|{_ALSO_PLAIN}|{THEME}|{_NAME.pattern})")
# "历史上最好看的" is a superlative, and a film about an attack need not be a horror film.
_NO_GENRE = re.compile(r"历(?=史上)|历史(?=记录(?!片))|恐怖(?=分子|主义|袭击|组织)")
# "不太想看" and "不怎么喜欢" refuse, and no more politely than "不想看".
_HARDLY = re.compile(r"不(?:太|大|怎么|是很|是特别|那么|很|特别)?敢(?=看)|不(?:太|大|怎么|是很|是特别|那么|很|特别)(?=想|喜欢|爱)")


def mark(text: str) -> str:
    """The text with every genre in the parser's own spelling."""
    text = _HARDLY.sub(lambda m: "不想" if m[0].endswith("敢") else "不", _NO_GENRE.sub("", text))
    text = _NAME.sub(lambda m: _mark(_NAMES[m[0]]) + "片" * m[0].endswith("片"), text)
    while (marked := _AS_GENRE.sub(lambda m: _mark(m[0]), text)) != text:
        text = marked  # In "动作剧情片" the second word is what makes the first one a genre.
    # "不要恐怖也不要惊悚" is two refusals. The grammar would find a wish in the second one.
    return _REFUSED_TWICE.sub(r"\1,", text)


def _mark(genre: str) -> str:
    return next((mark for mark, name in MARKS.items() if name == genre), genre)


def named(text: str) -> list[str]:
    """The themes in a marked text, as they are written in filters."""
    return [MARKS.get(word, word) for word in _THEME_WORD.findall(text)]


_THEME_WORD = re.compile(THEME)
# "恐怖片和惊悚片"
_ONE = rf"(?:{THEME})+(?:片子?|类型?|题材)?"
_LIST = rf"{_ONE}(?:[和、或跟与及/]{_ONE})*"
_RULE_OUT = "(?:排除|屏蔽|过滤|移除|剔除|去除|删除|删掉)掉?"
_NO = "(?:不要|不想?看|不想要|别看|别推荐|不喜欢|讨厌|排除)"
_REFUSED_TWICE = re.compile(rf"({_NO}{_LIST})[也又且]*(?={_NO}(?:{THEME}))")

_REWRITES = [(re.compile(pattern), new) for pattern, new in (
    (rf"({_LIST})的?(?:一律|统统|全部|全都|都)?(?:{_RULE_OUT}|除外)", r"不要\1"),
    (_RULE_OUT, "不要"),
    (rf"除(?![了去开外])({_LIST})(?:以|之)?外(?!.*[还也])", r"不要\1"),
    (rf"^([^除]*?)({_LIST})的?(?:以|之)外", r"\1不要\2"),
    (rf"(?<![有没])(?:没有?|不[含带])({_LIST})的?(?:元素|情节|内容|成分|镜头|画面|场面)的?", r"不要\1"),
    (rf"(?:只要它?)?不是({_LIST})的?(?:电影|影片)?(?:的?就(?:行|好|可以|成)|的?都(?:行|好|可以|成))", r"不要\1"),
    (rf"只要不(?:会|太|那么)?(?={_ONE})", "不要"),
    (rf"({_LIST})的?(?:就|可)?不行(?=$|[了吧啊])", r"不要\1"),
    # "来部不恐怖的电影": what it is not, said before what it is.
    (rf"(?:不(?:是|那么|太)?|非)({_LIST})的?(电影|影片|片子)", r"\2不要\1"),
    (rf"取消(?={_ONE})", "去掉"),
    (rf"(?:跳过|略过)(?={_ONE})", "不要"),
    (rf"({_LIST})(?:跳过|略过)", r"不要\1"),
)]


def rewrite(text: str) -> str:
    """The ways to rule out a genre that the grammar does not know, in one that it does."""
    for pattern, new in _REWRITES:
        text = pattern.sub(new, text)
    return text


# "可以看恐怖片了", "恐怖片也行", "不介意恐怖片", "取消排除恐怖片". Without a genre it means all of them.
_ALLOWED = re.compile(
    rf"(?:不用|不要|不必|不再|不|别|取消|解除|去掉|撤掉)再?{_RULE_OUT}(?P<ruled>{_LIST})?了?"
    rf"|(?:不介意|不排斥|不抗拒|能接受|可以接受|可以看|能看)(?P<fine>{_LIST})(?:的?(?:电影|影片))?了?"
    rf"|(?P<also>{_LIST})(?:的?(?:电影|影片))?(?:也|又)(?:行|可以看?|能看|能接受|没关系|没事|无所谓)了?")
# What sounds like a refusal and is not one.
_TOLERATED = re.compile(
    rf"不(?:介意|排斥|抗拒|嫌弃?|在乎|在意|担心|忌讳)[^,]*?(?:{THEME})"
    rf"|(?:[这那它]|这部|那部|[这那]个|第.部)(?:片子?|电影)?(?:又|可|并|根本|明明|其实)?不(?:是|算)[^,]*?(?:{THEME})")  # A remark.


def allowed(clause: str, avoided: tuple[str, ...]) -> tuple[str, set[str]]:
    """The clause without the part that allows genres again, and which ones of those ruled out it means."""
    again: set[str] = set()

    def take(match: re.Match[str]) -> str:
        words = match["ruled"] or match["fine"] or match["also"]
        meant = set(named(words)) if words else set(avoided)
        if not (words is None or match["ruled"]) and not meant & set(avoided):
            return match[0]  # "恐怖片也行" is a wish unless it was ruled out before.
        again.update(meant)
        return ""

    return _ALLOWED.sub(take, clause), again


# Something against a genre, or against the lack of one, that does not say to leave it out.
_GRUMBLE = re.compile(
    rf"(?<![多至不])少(?:来|推荐|推|放|看|给|一?点|一?些)[^,]*?(?:{THEME})"
    rf"|{_ONE}[^,]{{0,3}}?(?:[太过]多|过敏|退散|免了|走开|无聊|没劲|难看|恶心|劝退)"
    rf"|(?<!有)(?:没有?|无)(?:{THEME})"
    rf"|不(?:{THEME})[^,]*?(?:不|别|算了)"
    rf"|不[要看]{_ONE}(?:要|看|可以|行)$")  # "恐怖不要喜剧要"


def is_tolerated(clause: str) -> bool:
    return bool(_TOLERATED.search(clause))


def is_grumble(clause: str) -> bool:
    return bool(_GRUMBLE.search(clause))


# "不要浪漫喜剧" may mean one, the other or only films that are both.
_COMPOUND = re.compile(rf"(?:{THEME}){{2,}}")
# After "恐怖片不要" or "对恐怖片没兴趣" nothing is left. After "恐怖片不要太血腥" something is.
_NOTHING_ELSE = re.compile(r"(?:了|的|吧|啊|呀|啦|哦|感?兴趣|意思|必要|再|来|看|推荐|给我|我)*")
_DROPPED = re.compile(rf"(?:去掉|取消)({_LIST})")


def compound(text: str) -> list[str]:
    """The genres that are written as one word, if there are several."""
    both = [list(dict.fromkeys(named(match[0]))) for match in _COMPOUND.finditer(text)]
    return next((names for names in both if len(names) > 1), [])


def is_complete(rest: str) -> bool:
    return bool(_NOTHING_ELSE.fullmatch(rest))


def dropped(text: str) -> set[str]:
    """"去掉恐怖" takes back a filter, if there is one."""
    return {genre for words in _DROPPED.findall(text) for genre in named(words)}
