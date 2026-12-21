"""Fixed Chinese intent parser for Phase 1. Deterministic, offline, and biased towards asking.

It covers a small vocabulary on purpose. Whatever it cannot express exactly in the contract
(lower bounds, two items at once, dislikes, other media) becomes a question, not a guess.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

from app.agent.intents import ClarifyIntent, FeedbackIntent, IntentContext, SearchIntent, UndoIntent
from app.schemas import LIMIT_FIELD

THEMES = (
    "心理博弈", "悬疑", "推理", "科幻", "奇幻", "冒险", "热血", "治愈", "恋爱", "喜剧",
    "日常", "校园", "运动", "音乐", "历史", "战争", "犯罪", "恐怖",
)
HELP = "我可以按频道、主题和长度推荐，也能记录反馈。比如“换成电影，两小时以内”或“第二个看过了”。"

_NUM = r"(?:\d+(?:\.\d+)?|[零一二两三四五六七八九十百半]+)"
_THEME = "|".join(THEMES)
_DOMAIN_WORDS = {
    "anime": r"动漫|动画|新番|番剧|番(?!茄)",
    "movie": r"电影|影片",
    "other": r"游戏|电视剧|剧集|美剧|韩剧|日剧|英剧|综艺|小说|漫画",
}
_ANY_DOMAIN = "|".join(f"(?P<{name}>{words})" for name, words in _DOMAIN_WORDS.items())
_SWITCH = re.compile(rf"(?:换|切换?|转|改)(?:成|到|为|看|个|部)?[^,。;!?换切转改]{{0,10}}?(?:{_ANY_DOMAIN})")
_MENTION = re.compile(_ANY_DOMAIN)
_REJECTED_DOMAIN = re.compile(rf"(?:不|别)(?:再|想|要|用)*看?(?:{_ANY_DOMAIN})")

_ACTIONS = {
    "watched": re.compile(r"(?:看过|看完|已看)(?!的)|(?<![不想])看了(?!看|一下|一半|一点|一些|几)"),
    "save": re.compile(r"收藏|存一下|存起来|稍后看|加入片单"),
    "like": re.compile(r"喜欢|爱看|点赞"),
    "skip": re.compile(r"跳过|略过|不想看|不看|不感兴趣|没兴趣"),
}
_NEGATED_ACTION = re.compile(r"(?:没有?|未|还没)看[过完]?|(?:不|别|取消|不要|不用)(?:太|是很|怎么)?(?:收藏|喜欢|爱看|点赞|跳过|略过)")
_QUESTION = re.compile(r"\?|吗|么$|没有$|是不是|有没有")
_UNDO = re.compile(r"撤[销消回]|[标点按]错")
_NEGATED_UNDO = re.compile(r"(?:不|别)(?:要|用)?撤")
_ORDINAL = re.compile(rf"(倒数)?第\s*({_NUM})\s*[个部条项款]")
_LAST = re.compile(r"最后一?[个部条项款]")
_MANY = re.compile(rf"(?<!最)[前后]\s*{_NUM}\s*[个部条项款]|都|全部|所有|[很好]多|不少(?!于)")
_DEICTIC = re.compile(r"[这那][个部]|它")

_KEEP_THEME = re.compile(r"同类型?|类似|(?:同样|一样|相同)的?(?:主题|题材|类型|风格)|(?:主题|题材|类型|风格)(?:不变|一样|照旧)|[这那]一?类型?")
_ANY_THEME = re.compile(r"(?:不限|取消|去掉)(?:主题|题材|类型)|(?:主题|题材|类型)(?:不限|随意|都行|都可以|无所谓)")
_THEME_LIKE = re.compile(r"类|题材|主题|风格")
_ADD_THEME = re.compile(r"再加|加上|加点|还要|也要|同时")
_REJECTED_THEME = re.compile(rf"(?:不要|别|不想看|不看|不喜欢|除了|去掉)太?(?:(?:{_THEME})[类的]*(?:和|、|或|跟|以及)?)+")

_EPISODES = re.compile(rf"({_NUM})\s*[集话]")
_DURATION = re.compile(rf"({_NUM})\s*个?(半)?\s*(?:小时|钟头)(半)?(?:\s*({_NUM})\s*分钟?)?|({_NUM})\s*分钟")
_DROP_LIMIT = {
    "max_episodes": re.compile(r"(?:不限|取消|去掉)集数|集数(?:不限|随意|都行|无所谓)"),
    "max_minutes": re.compile(r"(?:不限|取消|去掉)(?:时长|片长)|(?:时长|片长)(?:不限|随意|都行|无所谓)"),
}
_DROP_ANY_LIMIT = re.compile(r"(?:不限|取消|去掉)长度|长度(?:不限|随意|都行|无所谓)")
# The longest cue touching the number wins, so 不超过 (at most) is not read as 超过 (more than).
_BEFORE = {
    "最多": "max", "至多": "max", "不超过": "max", "不要超过": "max", "别超过": "max", "不多于": "max",
    "不大于": "max", "控制在": "max", "放宽到": "max", "<=": "max", "≤": "max",
    "少于": "below", "低于": "below", "小于": "below", "短于": "below", "不到": "below", "<": "below",
    "至少": "min", "最少": "min", "起码": "min", "不少于": "min", "不低于": "min", "不短于": "min",
    "超过": "min", "多于": "min", "大于": "min", "长于": "min", ">": "min", ">=": "min", "≥": "min",
}
_AFTER = {
    "以内": "max", "之内": "max", "内": "max", "以下": "max", "及以下": "max", "封顶": "max",
    "以上": "min", "及以上": "min", "起": "min", "左右": "about", "上下": "about",
}
_BROWSE = re.compile(r"(?:请|帮我|给我)?(?:随便(?:推荐|来)?|推荐|来)(?:几部|一部|一些|点|一下)?(?:看看)?吧?")


class _Ask(Exception):
    """Raised anywhere in parsing to stop and ask the user."""


@dataclass(frozen=True)
class _Reference:
    ordinal: int | None = None
    title: str | None = None


class RuleIntentParser:
    def parse(self, message: str, context: IntentContext) -> SearchIntent | FeedbackIntent | UndoIntent | ClarifyIntent:
        text = re.sub(r"\s+", " ", unicodedata.normalize("NFKC", message)).strip()
        try:
            return _undo(text) or _feedback(text, context) or _search(text, context)
        except _Ask as question:
            return ClarifyIntent(question=str(question))


def _undo(text: str) -> UndoIntent | None:
    if not _UNDO.search(text):
        return None
    if _NEGATED_UNDO.search(text) or _ORDINAL.search(text) or _LAST.search(text) or _switches(text):
        raise _Ask("我可以撤销最近一次反馈。需要的话，请只说“撤销”。")
    return UndoIntent()


def _feedback(text: str, context: IntentContext) -> FeedbackIntent | None:
    references, rest = _references(text, context.titles)
    explicit = bool(references or _DEICTIC.search(rest) or _MANY.search(rest))
    actions = [name for name, cue in _ACTIONS.items() if cue.search(rest)]
    negated = _NEGATED_ACTION.search(rest)
    if not actions and not negated:
        return None
    if not explicit and _has_search_signal(text):
        return None  # "喜欢悬疑类电影" describes what to look for, not an item on screen.
    if negated:
        raise _Ask("我没法直接记录这种说法。可以说“第二个跳过”，或用“撤销”取消最近一次反馈。")
    if len(actions) > 1:
        raise _Ask("一次只能记录一种反馈。请先告诉我最重要的一项，比如“第二个看过了”。")
    if len(references) > 1 or _MANY.search(rest):
        raise _Ask("一次只能处理一部作品。请告诉我先处理第几个。")
    clause = next(c for c in re.split(r"[,。;! ]", rest) if _ACTIONS[actions[0]].search(c))
    if _QUESTION.search(clause):
        raise _Ask("你是想记录反馈吗？可以直接说“第二个看过了”。")
    if _switches(rest) or _EPISODES.search(rest) or _DURATION.search(rest):
        raise _Ask("请分两步告诉我：先反馈这部作品，再调整推荐条件。")
    reference = references[0] if references else _Reference()
    return FeedbackIntent(action=actions[0], ordinal=reference.ordinal, title=reference.title,
                          domain=_mentioned_domain(rest))


def _references(text: str, titles: tuple[str, ...]) -> tuple[list[_Reference], str]:
    """Items the text points at, plus the text without titles so their words are not parsed."""
    found = [t.strip() for t in re.findall(r"《([^》]+)》", text)]
    rest = re.sub(r"《[^》]*》", " ", text)
    for title in sorted(set(titles), key=len, reverse=True):
        plain = unicodedata.normalize("NFKC", title)
        # A title that is also a theme word ("日常") only counts inside 《》.
        if len(plain) > 1 and plain not in THEMES and plain in rest:
            found.append(plain)
            rest = rest.replace(plain, " ")
    references = [_Reference(title=t) for t in dict.fromkeys(found)]
    for backwards, number in _ORDINAL.findall(rest):
        value = _number(number)
        if value is None or value != int(value) or value < 1:
            raise _Ask("没听清是第几个，请再说一次，比如“第二个看过了”。")
        references.append(_Reference(ordinal=-int(value) if backwards else int(value)))
    if _LAST.search(rest):
        references.append(_Reference(ordinal=-1))
    return list(dict.fromkeys(references)), rest


def _search(text: str, context: IntentContext) -> SearchIntent:
    domain = _target_domain(text)
    active = domain or context.filters.domain
    intent = SearchIntent(
        domain=domain,
        themes=_themes(text, context.filters.themes),
        max_episodes=_limit(text, _EPISODES, lambda m: _number(m[1]), "集"),
        max_minutes=_limit(text, _DURATION, _minutes, "分钟"),
        drop_limit=_dropped_limit(text, active),
    )
    if intent == SearchIntent() and not _KEEP_THEME.search(text) and not _BROWSE.fullmatch(text.rstrip("。!")):
        raise _Ask(HELP)
    return intent


def _has_search_signal(text: str) -> bool:
    return any(p.search(text) for p in (_MENTION, _EPISODES, _DURATION, re.compile(_THEME)))


def _switches(text: str) -> bool:
    return bool(_SWITCH.search(text))


def _mentioned_domain(text: str) -> str | None:
    names = {m.lastgroup for m in _MENTION.finditer(text)} - {"other"}
    return names.pop() if len(names) == 1 else None


def _target_domain(text: str) -> str | None:
    if re.search(r"(?:动画|动漫)(?:大)?电影|剧场版", text):
        raise _Ask("动画电影还没有单独的频道。你想看动漫还是电影？")
    switches = [m.lastgroup for m in _SWITCH.finditer(text)]
    if switches:
        names = {switches[-1]}
    else:
        names = {m.lastgroup for m in _MENTION.finditer(_REJECTED_DOMAIN.sub(" ", text))}
        if len(names) > 1:
            names.discard("other")
    if names == {"other"}:
        raise _Ask("目前只支持动漫和电影。要看哪一个？")
    if len(names) > 1:
        raise _Ask("你想看动漫还是电影？")
    return names.pop() if names else None


def _themes(text: str, current: tuple[str, ...]) -> tuple[str, ...] | None:
    """The full updated theme list, or None when the message leaves themes alone."""
    if _ANY_THEME.search(text):
        return ()
    rejected = {t for m in _REJECTED_THEME.finditer(text) for t in re.findall(_THEME, m[0])}
    if rejected - set(current):
        raise _Ask("目前还不能排除某个主题。你想看什么主题？")
    wanted = tuple(dict.fromkeys(re.findall(_THEME, _REJECTED_THEME.sub(" ", text))))
    if wanted:
        kept = current if _ADD_THEME.search(text) else ()
        return tuple(t for t in dict.fromkeys(kept + wanted) if t not in rejected)
    if rejected:
        return tuple(t for t in current if t not in rejected)
    if _THEME_LIKE.search(_KEEP_THEME.sub(" ", text)):
        raise _Ask(f"我还不认识这个主题。目前可以选：{'、'.join(THEMES)}。")
    return None


def _dropped_limit(text: str, domain: str) -> str | None:
    for name, cue in _DROP_LIMIT.items():
        if cue.search(text):
            return name
    return LIMIT_FIELD[domain] if _DROP_ANY_LIMIT.search(text) else None


def _limit(text: str, pattern: re.Pattern[str], read, unit: str) -> int | None:
    matches = list(pattern.finditer(text))
    if not matches:
        return None
    question = f"目前只能设置上限。最多多少{unit}？比如“{12 if unit == '集' else 120}{unit}以内”。"
    if len(matches) > 1:
        raise _Ask(question)
    match, value = matches[0], read(matches[0])
    before = text[:match.start()].rstrip().removesuffix("看").rstrip()
    after = text[match.end():].lstrip()
    cues = {
        kind for kind in (
            _longest((c for c in _BEFORE if before.endswith(c)), _BEFORE),
            _longest((c for c in _AFTER if after.startswith(c)), _AFTER),
        ) if kind
    }
    if value is None or len(cues) != 1 or not cues <= {"max", "below"}:
        raise _Ask(question)
    # "少于 12 集" leaves at most 11. A fractional bound rounds down so it is never exceeded.
    whole = int(value)
    bound = whole - 1 if cues == {"below"} and whole == value else whole
    if bound < 1:
        raise _Ask(question)
    return bound


def _longest(cues, kinds: dict[str, str]) -> str | None:
    cue = max(cues, key=len, default=None)
    return kinds[cue] if cue else None


def _minutes(match: re.Match[str]) -> float | None:
    hours, half_before, half_after, extra, only_minutes = match.groups()
    if only_minutes:
        return _number(only_minutes)
    base, more = _number(hours), _number(extra) if extra else 0
    if base is None or more is None:
        return None
    return base * 60 + (30 if half_before or half_after else 0) + more


def _number(text: str) -> float | None:
    """Arabic or simple Chinese numerals up to the hundreds. None when it is a range like 二三十."""
    if text[0].isdigit():
        return float(text)
    if text == "半":
        return 0.5
    digits = {c: i for i, c in enumerate("零一二三四五六七八九")} | {"两": 2}
    total, pending, last_unit = 0, None, 1
    for char in text:
        if char in digits:
            if pending:
                return None
            pending = digits[char]
            if char == "零":
                pending, last_unit = None, 1
        elif char in "十百":
            last_unit = 10 if char == "十" else 100
            total += (1 if pending is None else pending) * last_unit
            pending = None
        else:
            return None
    # 一百二 is 120, 一百零二 is 102.
    return float(total + (pending or 0) * (10 if last_unit == 100 else 1))
