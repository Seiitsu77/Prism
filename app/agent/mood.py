"""Tells using a word apart from talking about it.

"撤销", "怎么撤销？", "别撤销" and "如果撤销了" share a keyword, but only the first is an instruction.
Every check here works on one clause at a time, because "为什么都是动漫？换成电影" holds both.
"""
from __future__ import annotations

import re

from app.agent.lexicon import DOMAIN, SWITCH, THEME

_BREAK = re.compile(r"[,。;!~…\s]+|\.{2,}|(?<=\?)(?!$)")

# About the app, an operation, a concept or somebody else. Never a request, whatever else it says.
_META = re.compile(
    r"怎|咋|如何|为什么|为啥|为何|(?<![好没有])(?<!没什么)(?<!没啥)意思|是什么|是啥|什么是|啥是|什么叫|叫什么|什么用|什么时候"
    r"|区别|差别|作用|用处|办法|方法|会(?:发生|不会)|解释|想(?:知道|了解|问)(?!有)|不(?:懂|明白|清楚)|谁|干嘛|干什么"
    r"|(?:他|她|人|朋友|同学|同事|家人|老婆|老公|你)们?(?:都|刚才|刚)?说")
_QUESTION = re.compile(
    r"\?|吗|(?<![那这])么$|没有?$|(.)不\1|是否|能否|可否|有没有|(?<!没)什么|啥|哪|多[少长久大]"
    r"|几(?=集|话|分钟|个?小时|季|点)")
_HYPOTHETICAL = re.compile(r"如果|假如|假设|假使|倘若|要是|万一|除非|的话|比如|例如|譬如|[说问]:?$")
_POLITE_ASIDE = re.compile(r"(?:如果|要是)?(?:可以|方便|行|有空)的话")
_ALREADY_SWITCHED = re.compile(r"(?:已经|刚才|刚刚|刚|之前|昨天|上次).*[换切改转].*了")

_DESIRE = r"(?:推荐(?!的|过|了)|找(?!不)|来[点部个几些一])"
_WORK = rf"(?:{DOMAIN}|{THEME}|片子?|作品|的|推荐|好看|别的|其[他它]|更多|类似)"
# Questions that are really requests for something to watch.
_CONTENT_QUESTION = re.compile(
    rf"(?:能|可以|可否)[^?]*{_DESIRE}|{_DESIRE}[^?]*(?:可以|行|好)吗\??$|随便"  # 能推荐几部悬疑动漫吗
    rf"|有(?!没?有?(?:人|看过))[^?]*{_WORK}(?:可以|能|值得|适合)?看?[啊呀呢吧]*(?:吗|没有?)?\??$"  # 有没有悬疑动漫
    rf"|(?:哪|什么)[^?]*(?:好看|推荐|值得看|可以看|都行|都可以)|{_WORK}有没有\??$"  # 什么电影好看
    rf"|^(?:那么?)?(?:{DOMAIN}|{THEME}|[的类片和])+呢\??$")  # 那电影呢
_REQUEST = re.compile(rf"想[看找要]|{_DESIRE}")
_MORE = re.compile(r"还有(?:没有|吗)?\??$|换[一几][个部批]|下一[个部批]")

_REFUSE = (r"(?:(?<![特区类性级分个差告鉴])别(?!的)|不(?:要|用|必|需要|想|许|准|能|该|应该)|无需|无须|先不|勿|甭"
           r"|禁止|停止|拒绝|没有?(?=想|要|让|叫|说))")
_REFUSED_WRITE = re.compile(
    rf"{_REFUSE}(?:[把将给我它的了吧啊呀]*$|.{{0,6}}(?:标|记|收藏|跳过|撤|存|加入|点赞|操作|执行|动))")
_TAKEN_BACK = re.compile(r"开玩笑|骗你|假的|才怪|[说搞弄]错|不对|不是$|算了")
_ORDER_NOT_TO = re.compile(_REFUSE)
_DANGLING_REFUSAL = re.compile(rf"{_REFUSE}(?:再|看|把|给我)*$")


def clauses(text: str) -> list[str]:
    return [c for c in _BREAK.split(text) if c]


def is_meta(clause: str) -> bool:
    """Asks how something works, supposes it, or reports it."""
    supposed = _HYPOTHETICAL.search(_POLITE_ASIDE.sub("", clause))
    return bool(_META.search(clause) or supposed or _ALREADY_SWITCHED.search(clause))


def is_question(clause: str) -> bool:
    """Asks for anything except something to watch."""
    return is_meta(clause) or bool(_QUESTION.search(clause) and not _CONTENT_QUESTION.search(clause))


def is_follow_up(clause: str) -> bool:
    """ "还有吗？" after a statement does not cast doubt on it."""
    return not is_meta(clause) and bool(_CONTENT_QUESTION.search(clause) or _MORE.search(clause))


def requests_content(clause: str) -> bool:
    return any(p.search(clause) for p in (_REQUEST, _CONTENT_QUESTION, SWITCH))


def refuses_write(clause: str) -> bool:
    """ "不用标记", or a "别" cut off from the instruction it belongs to."""
    return bool(_REFUSED_WRITE.search(clause))


def takes_back(clause: str) -> bool:
    """ "开玩笑的" after a statement."""
    return bool(_TAKEN_BACK.search(clause))


def is_dangling_refusal(clause: str) -> bool:
    return bool(_DANGLING_REFUSAL.search(clause))


def is_order_not_to(text: str) -> bool:
    """Whether the text opens with "别", "不许", "没让" and the like, as opposed to "心情不好"."""
    return bool(_ORDER_NOT_TO.match(text))
