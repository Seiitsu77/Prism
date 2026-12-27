"""Meeting somebody half way who says how they feel instead of what they want to see.

"今天有点累" is no instruction. So the answer proposes one search and asks, and only a plain yes in the very next
message carries it out. Both are fixed rules, in every mode: no model decides that somebody agreed.
"""
from __future__ import annotations

import re
import unicodedata
from typing import Annotated, Any, Literal, Union

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, ValidationError

from app.agent.intents import SearchIntent
from app.agent.lexicon import any_of
from app.schemas import LIMIT_FIELD, AnimeFilters, FeedbackAction, Identifier, MovieFilters


class ConfirmFeedback(BaseModel):
    """Feedback that only a model has read in a message. It says which work of which list, so a yes means nothing else."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    kind: Literal["confirm_feedback"] = "confirm_feedback"
    action: FeedbackAction
    item_key: Identifier
    snapshot_id: Identifier


class ConfirmUndo(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    kind: Literal["confirm_undo"] = "confirm_undo"
    target_event_id: Identifier


Offer = SearchIntent | ConfirmFeedback | ConfirmUndo
_offer: TypeAdapter[Offer] = TypeAdapter(Annotated[Union[SearchIntent, ConfirmFeedback, ConfirmUndo], Field(discriminator="kind")])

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
_NAMED = {"movie": re.compile(r"电影|影片|(?<![a-z])(?:movies?|films?)(?![a-z])", re.IGNORECASE), "anime": re.compile(r"动漫|动画|番|(?<![a-z])anime(?![a-z])", re.IGNORECASE)}
# All that may stand next to a feeling. Anything else ("不累", "我朋友很累", "如果累了", "累吗") says something of its
# own, so then this is left to the parser.
_AROUND = re.compile(any_of("""
    我 今天 今晚 今日 最近 这几天 这两天 这周 刚 刚刚 下班 上班 加班 工作 学习 忙 一天 一整天 完 了 啊 呀 哦 唉 哎 啦 诶 嗯 好 有点 有点儿
    有些 有 点 些 很 太 真 真的 死 特别 超级 超 非常 比较 实在 感觉 觉得 心里 身心 都 想 想要 就想 看 看看 来 部 一部 一下 一点 儿 的
    推荐 给我 帮我 片子 片 电影 影片 动漫 动画 番剧 作品"""))
_ASKS_FOR_SOME = re.compile(r"(?:有没有|有什么)(.*?)吗?\??$")  # The one kind of question that asks for something to watch.
_YES = re.compile(r"(?!要是)(?:(?:好|行|可以|嗯|要|想看?|来|成|对|是|没问题|就看?这[个样]|试试|看看|ok|okay|yes|yeah|yep|sure|please)[的啊呀吧啦哦呢嘛]*)+")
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


_RELAX = re.compile(r"(?:请|帮我|把|能不能|可以)*(?:放宽|放松)(?:一下|一点|点)?(?P<what>片长|时长|集数|长度)(?:的?(?:限制|上限|条件))?(?:一下|一点|点)?[吧吗呢?]*")


def relax(message: str, filters: AnimeFilters | MovieFilters) -> tuple[str, SearchIntent | None] | None:
    """"放宽片长限制" does not say by how much. So this asks whether to drop it, or what else there is to drop."""
    match = _RELAX.fullmatch(_plain(message))
    length, unit = ("片长", "分钟") if filters.domain == "movie" else ("集数", "集")
    if not match or (match["what"] == "集数") != (filters.domain == "anime") and match["what"] != "长度":
        return None
    if filters.length_limit:
        return (f"现在最多 {filters.length_limit} {unit}。要去掉{length}上限，保留其他条件吗？",
                SearchIntent(domain=filters.domain, drop_limit=LIMIT_FIELD[filters.domain]))
    if filters.themes:
        return f"{length}已经不限啦。现在还在筛选{'、'.join(filters.themes)}，要把主题也去掉吗？", SearchIntent(domain=filters.domain, themes=())
    return f"{length}已经不限啦。你想看什么类型？", None


_SIMILAR = re.compile(
    r"(?:那|还|再|也|你们?|这里|能不能|可以|帮我|给我|想看|想要|要|有没有|有|来|找|推荐|推)*(?:一?[点些]|几部|一部|更多|别的|其他的?)*(?:跟|和|像)?(?:它|这部|那部|这个|那个)?"
    r"(?:很|比较)?(?:差不多|类似|相似|相近|同类型?|一样)(?:类型)?的?(?:片子?|电影|影片|动漫|动画|番剧?|作品)?(?:吗|么|吧|呢|啊|没有?)*"
    r"|(?:doyouhave|isthere|arethere|show|find|giveme|recommend|me|and)*(?:any|some|any?thing|something|other|more|one|ones)*(?:similar|likeit|likethat|likethis)(?:one|ones|to(?:it|that|this)|films?|movies?|anime)?(?:one)?")


def similar(message: str) -> bool:
    """Whether somebody wants more like what was just talked about, and says nothing else."""
    text = _plain(message).rstrip("?")
    # "差不多吧" and "一样的" agree with something. They only ask for more with a word that says so.
    return _SIMILAR.fullmatch(text) is not None and re.search(r"类似|相[似近]|同类|similar|like|[有来找再还想]|推荐|更多", text) is not None


def channel(message: str) -> str | None:
    """The one that the message names, if it names one."""
    named = [domain for domain, words in _NAMED.items() if words.search(message)]
    return named[0] if len(named) == 1 else None


def propose(message: str, filters: AnimeFilters | MovieFilters, avoided: tuple[str, ...], listed: bool
            ) -> tuple[str, SearchIntent | None] | None:
    """What to answer, and what a yes would mean. None if this is not about a feeling, or there is nothing to propose.

    `filters` are those of the page. `listed` says whether there is something on it.
    """
    if found := relax(message, filters):
        return found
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


def answer(message: str, offer: Any) -> Offer | bool | None:
    """What was offered if this is a plain yes to it, False if it is a plain no, and None if it is anything else."""
    text = _plain(message)
    if _NO.fullmatch(text):
        return False
    if not _YES.fullmatch(text):
        return None
    try:
        return _offer.validate_python(offer)
    except ValidationError:
        return None  # Offered by another version. Better not to act on it.
