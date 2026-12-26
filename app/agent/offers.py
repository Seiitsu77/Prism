"""Meeting somebody half way who says how they feel instead of what they want to see.

"今天有点累" is no instruction. So the answer proposes one search and asks, and only a plain yes in the very next
message carries it out. Both are fixed rules, in every mode: no model decides that somebody agreed.
"""
from __future__ import annotations

import re
import unicodedata
from typing import Any

from pydantic import ValidationError

from app.agent.intents import SearchIntent
from app.agent.lexicon import any_of
from app.schemas import LIMIT_FIELD, AnimeFilters, MovieFilters

# How it feels, and what goes with it: the opening, and for each channel an upper limit and themes in order of preference.
_LIGHT, _LIVELY = "light", "lively"
_FEELS = {
    _LIGHT: re.compile(r"累|疲惫|疲倦|困|没精神|没力气|压力[有好很太真]*[点些]?大|放松|解压|轻松|心情不(?:太|是很)?好|难过|郁闷|不开心|心烦"),
    _LIVELY: re.compile(r"无聊(?!的)"),
}
_OPENING = {_LIGHT: "那今晚咱们看点轻松的吧。", _LIVELY: "那来点带劲的。"}
_IDEAS = {
    (_LIGHT, "movie"): (90, ("喜剧", "冒险", "奇幻")), (_LIVELY, "movie"): (120, ("动作", "冒险", "科幻")),
    (_LIGHT, "anime"): (12, ("喜剧", "治愈", "日常")), (_LIVELY, "anime"): (12, ("热血", "冒险", "科幻")),
}
_CHANNEL = {"movie": re.compile("电影|影片"), "anime": re.compile("动漫|动画|番剧")}
# All that may stand next to a feeling. Anything else ("不累", "我朋友很累", "如果累了", "累吗") says something of its
# own, so then this is left to the parser.
_AROUND = re.compile(any_of("""
    我 今天 今晚 今日 最近 这几天 这两天 这周 刚 刚刚 下班 上班 加班 工作 学习 忙 一天 一整天 完 了 啊 呀 哦 唉 哎 啦 诶 嗯 好 有点 有点儿
    有些 有 点 些 很 太 真 真的 死 特别 超级 超 非常 比较 实在 感觉 觉得 心里 身心 都 想 想要 就想 看 看看 来 部 一部 一下 一点 儿 的
    推荐 给我 帮我 片子 片 电影 影片 动漫 动画 番剧 作品"""))
_ASKS_FOR_SOME = re.compile(r"(?:有没有|有什么)(.*?)吗?\??$")  # The one kind of question that asks for something to watch.
_YES = re.compile(r"(?!要是)(?:(?:好|行|可以|嗯|要|想看?|来|成|对|是|没问题|就看?这[个样]|试试|看看|ok|okay|yes|yeah|yep|sure)[的啊呀吧啦哦呢嘛]*)+")
_NO = re.compile(r"(?:(?:先?不用?|不要|不想看?|不看|不必|算|下次|没兴趣|no|nope)[的啊呀吧啦哦了]*)+(?:谢谢|thanks)?")
_SIGNS = re.compile(r"[\s,.!;:~、。…·]+")

LEFT_AS_IT_IS = "好，那先不换。想看什么直接告诉我就行。"


def _plain(message: str) -> str:
    return _SIGNS.sub("", unicodedata.normalize("NFKC", message).casefold())


def feeling(message: str) -> str | None:
    """Which one, if the message says nothing else."""
    text = _ASKS_FOR_SOME.sub(r"\1", _plain(message))
    for name, words in _FEELS.items():
        rest, found = words.subn(" ", text)
        if found and not _AROUND.sub("", rest).strip():
            return name
    return None


def propose(message: str, filters: AnimeFilters | MovieFilters, avoided: tuple[str, ...], listed: bool
            ) -> tuple[str, SearchIntent | None] | None:
    """What to answer, and what a yes would mean. None if this is not about a feeling, or there is nothing to propose.

    `filters` are those of the page. `listed` says whether there is something on it.
    """
    if (name := feeling(message)) is None:
        return None
    domain = next((domain for domain, words in _CHANNEL.items() if words.search(message)), filters.domain)
    limit, themes = _IDEAS[name, domain]
    theme = next((theme for theme in themes if domain != "movie" or theme not in avoided), None)
    if theme is None:
        return None
    current = filters.length_limit if filters.domain == domain else None
    limit = min(limit, current or limit)
    kind = (f"{limit} 分钟以内的{theme}" + "片" * (theme != "喜剧")) if domain == "movie" else f"{limit} 集以内的{theme}动漫"
    if listed and filters.domain == domain and filters.themes == (theme,) and current == limit:
        return f"{_OPENING[name]}眼前这些就是 {kind}，挑一部就好。", None
    return f"{_OPENING[name]}想看 {kind}吗？", SearchIntent(domain=domain, themes=(theme,), **{LIMIT_FIELD[domain]: limit})


def answer(message: str, offer: Any) -> SearchIntent | bool | None:
    """What was offered if this is a plain yes to it, False if it is a plain no, and None if it is anything else."""
    text = _plain(message)
    if _NO.fullmatch(text):
        return False
    if not _YES.fullmatch(text):
        return None
    try:
        return SearchIntent.model_validate(offer)
    except ValidationError:
        return None  # Offered by another version. Better not to act on it.
