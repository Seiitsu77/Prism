"""How long something may be, as said in Chinese, English or both.

The sums are done here and nowhere else: "under two hours" is at most 119 minutes, and "两小时以内" is 120. Lower
bounds, ranges, rough numbers and "短一点" are recognised as such, because none of them is an upper limit.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from app.agent.lexicon import AFTER, ANY_WORK, BEFORE, NUM, en, number

_ONES = "one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split()
_TENS = "twenty thirty forty fifty sixty seventy eighty ninety".split()
_WORD_VALUE = {w: i for i, w in enumerate(_ONES, 1)} | {w: 10 * i for i, w in enumerate(_TENS, 2)} | {"a": 1, "an": 1}
_WORD_NUM = rf"(?:(?:{'|'.join(_TENS)})(?:[- ](?:{'|'.join(_ONES[:9])}))?|{'|'.join(_ONES[::-1])})"
_EN_NUM = rf"(?:\d+(?:\.\d+)?|(?:(?:an?|one|two|three) hundred(?: (?:and )?{_WORD_NUM})?)|{_WORD_NUM})"
_ANY_NUM = rf"(?:{_EN_NUM}|{NUM})"
_HOURS, _MINUTES, _EPISODES = "hours?|hrs?|h", "minutes?|mins?|min|m", "episodes?|eps?"
_LENGTH = re.compile("|".join((
    # Nobody can say how much these are.
    rf"(?<![\d.])(?:\d+\+|(?:{NUM}个?|[十百])多个?|{NUM}?[十百]几个?|几十|{NUM}来个?|(?<![a-z])(?:(?:half )?a )?(?:dozen|couple(?: of)?|few)"
        r"|several)[- ]?"
    rf"(?:(?P<some_episodes>集|话|(?:{_EPISODES})(?![a-z]))|(?P<some_minutes>小时|钟头|分钟|(?:{_HOURS}|{_MINUTES})(?![a-z])))",
    r"(?P<half>(?<![a-z])half (?:an )?hour|半个?(?:小时|钟头|钟))",
    rf"(?<![a-z\d.])(?P<hours_and_half>{_EN_NUM}) and a half[- ](?:{_HOURS})(?![a-z])",
    rf"(?<![a-z\d.])(?P<hours>an?|{_EN_NUM})[- ]?(?:{_HOURS})(?![a-z])(?:(?P<and_half> and a half)"
        rf"|(?:,? ?(?:and )?)(?P<extra>{_EN_NUM})(?:[- ]?(?:{_MINUTES})(?![a-z])|(?<=\d)(?!\d)|(?<=ty|en|ve)(?![- a-z]*(?:movies?|films?))))?",
    rf"(?P<zh_hours>{NUM})\s*个?(?P<zh_half>半)?\s*(?:小时|钟头|钟(?!头))(?P<zh_half_after>半)?(?:\s*零?(?P<zh_extra>{NUM})\s*分钟?)?",
    rf"(?<![a-z\d.])(?P<minutes>{_ANY_NUM})[- ]?(?:分钟|(?:{_MINUTES})(?![a-z]))",
    rf"(?<![a-z\d.])(?P<episodes>{_ANY_NUM})[- ]?(?:集|话(?!说|题)|(?:{_EPISODES})(?![a-z]))",
)))
_RANGE = re.compile(rf"{_ANY_NUM}\s*(?:到|至|~|-|–|—|" + en('to|and') + r")\s*$")
_PER_EPISODE = re.compile(rf"(?:每|一|单)[集话]\D{{0,4}}$|" + en('per|each|every'))
_EACH = re.compile(r"\s*(?:(?:per|each|an) (?:episodes?|eps?)|[一每][集话])")

_BEFORE_ZH = BEFORE | {
    "不超": "max", "别超": "max", "不要超": "max", "不能超过": "max", "不得超过": "max", "不可超过": "max", "不想超过": "max", "不超出": "max",
    "顶多": "max", "最长": "max", "限制在": "max", "限定在": "max", "压在": "max", "卡在": "max", "上限": "max", "上限是": "max", "上限为": "max",
    "小于等于": "max", "不高于": "max", "不长于": "max", "最短": "min", "不止": "min", "超": "min", "大于等于": "min", "不小于": "min",
    "大概": "about", "大约": "about", "差不多": "about", "约": "about", "将近": "about", "接近": "about",
}
_AFTER_ZH = AFTER | {
    "里": "max", "为限": "max", "为上限": "max", "顶天": "max", "打住": "max", "能看完": "max", "内能看完": "max", "以内能看完": "max", "就能看完": "max",
    "不到": "below", "起步": "min", "打底": "min", "往上": "min", "开外": "min", "出头": "about", "来": "about", "多": "min", "多一点": "min",
}
_BEFORE_EN = {
    "max": r"(?:no|not|nothing|none) (?:(?:go|run|be|last) )?(?:(?:more|longer|greater|over) than|over|above|beyond|past)"
        r"|at (?:the )?(?:very )?most|up to|max(?:imum)?(?: (?:of|is|length(?: of)?))?"
        r"|within|tops|not exceed(?:ing)?|capped at|cap (?:it )?at|limit(?:ed)?(?: it)? to|keep it (?:to|at)|<=|≤",
    "below": r"under|less than|below|shorter than|fewer than|sub|<|not (?:hit|reach)",
    "min": r"at least|more than|over|longer than|(?:no|not|nothing) (?:be )?(?:less|fewer|shorter) than|(?:not"
        r"|nothing) (?:be )?under|above|min(?:imum)?(?: of)?"
        r"|exceed(?:s|ing)?|greater than|beyond|>=|≥|>",
    "about": r"about|around|roughly|approximately|approx\.?|nearly|almost|close to|some|~|like",
}
_AFTER_EN = {
    "max": r"or (?:less|under|shorter|fewer|below)|and under|tops|max(?:imum)?|at (?:the )?(?:very )?most|limit|and below|cap",
    "below": r"or so but under",
    "min": r"or (?:more|longer|over|above)|and (?:up|over|above)|plus|\+|min(?:imum)?|at least",
    "about": r"or so|ish|-ish|give or take",
}
_NEAR = 40  # Characters before a number that may say what it is.
_AROUND = r"(?:\s|看|片长|时长|长度|是|在|的|the|it|is|a|an|of|just|only)*"
_BEFORE_CUES = [(kind, re.compile(rf"(?:{cues}){_AROUND}$")) for kind, cues in (
    *((kind, "|".join(re.escape(c) for c, k in _BEFORE_ZH.items() if k == kind)) for kind in ("max", "below", "min", "about")),
    *((kind, rf"(?<![a-z])(?:{cues})") for kind, cues in _BEFORE_EN.items()))]
_AFTER_CUES = [(kind, re.compile(rf"\s*(?:的|long|in length|total)?\s*(?:{cues})")) for kind, cues in (
    *((kind, "|".join(re.escape(c) for c in sorted((c for c, k in _AFTER_ZH.items() if k == kind), key=len, reverse=True)))
      for kind in ("max", "below", "min", "about")),
    *((kind, rf"(?:{cues})(?![a-z])") for kind, cues in _AFTER_EN.items()))]


@dataclass(frozen=True)
class Length:
    unit: str  # max_episodes or max_minutes.
    value: float | None  # None if the number cannot be read, such as "二三十".
    bound: str | None  # max, below, min, about, range or each (episode). None if the message does not say.

    @property
    def limit(self) -> int | None:
        """The largest whole number that keeps to it, if it is an upper bound at all."""
        if self.value is None or self.bound not in ("max", "below"):
            return None
        whole = int(self.value)
        whole -= self.bound == "below" and whole == self.value
        return whole if whole > 0 else None


def lengths(text: str) -> list[Length]:
    found = []
    for match in _LENGTH.finditer(text):
        before, after = text[:match.start()], text[match.end():]
        unit, value = _amount(match)
        if _RANGE.search(before):
            bound = "range"
        elif _PER_EPISODE.search(before[-12:]) or _EACH.match(after):
            bound = "each"
        else:
            bound = _bound(before, after)
        found.append(Length(unit, value, bound))
    return found


def _bound(before: str, after: str) -> str | None:
    """What the words right next to a number make of it. The longest cue on each side wins."""
    kinds = set()
    for cues, find in ((_BEFORE_CUES, lambda cue: cue.search(before, max(0, len(before) - _NEAR))), (_AFTER_CUES, lambda cue: cue.match(after))):
        hits = [(len(match[0]), kind) for kind, cue in cues if (match := find(cue))]
        if hits:
            kinds.add(max(hits)[1])
    if kinds == {"max", "below"}:
        return "below"
    return kinds.pop() if len(kinds) == 1 else None


def _amount(match: re.Match[str]) -> tuple[str, float | None]:
    parts = {name: words for name, words in match.groupdict().items() if words}
    if some := {"some_episodes", "some_minutes"} & {*parts}:
        return some.pop().replace("some", "max"), None
    if "episodes" in parts:
        return "max_episodes", _value(parts["episodes"])
    if "minutes" in parts:
        return "max_minutes", _value(parts["minutes"])
    if "half" in parts:
        return "max_minutes", 30
    hours = _value(parts.get("hours_and_half") or parts.get("hours") or parts["zh_hours"])
    extra = _value(parts.get("extra") or parts.get("zh_extra") or "0")
    if hours is None or extra is None:
        return "max_minutes", None
    half = any(name in parts for name in ("hours_and_half", "and_half", "zh_half", "zh_half_after"))
    return "max_minutes", hours * 60 + 30 * half + extra


def _value(words: str) -> float | None:
    if not words.isascii() or words[0].isdigit():
        return number(words)
    count, total = re.split(r"[- ]", words), 0
    for word in count:
        total = total * 100 if word == "hundred" else total + _WORD_VALUE.get(word, 0)
    return float(total)


_NAMES = {"max_episodes": r"集数|多少集|几集|" + en('episodes?(?: (?:count|limit|cap|number))?'),
          "max_minutes": r"时长|片长|多少分钟|" + en('run ?times?|minutes?(?: limit)?|time limit'),
          None: r"长度|长短|多长|时间|" + en('lengths?|durations?|how long(?: it is)?|limits?')}
_LIMIT_WORD = r"(?:的?(?:限制|要求|条件|限定|门槛|上限))"
_LIFT = (r"不限制?|不设限?|取消|去掉|不管|不用管|别管|撤掉|放开|解除|拿掉|别限制?|不用限制?|不再限制|无所谓|不在乎|不考虑|"
    + en(r"any|remove|drop|forget(?: about)?|ignore|lift|clear|regardless of|no matter|do not (?:care about|mind)|never mind"))
_LIFTED = (r"不在乎|不在意|(?:都|全)?(?:取消|去掉|撤掉|放开|解除|拿掉|删掉)|不限制?|不设限|随意|随便|都行|都可以|都成|无所谓|不重要|不管|不用管|别管|别限制?|不要限制?|没关系"
    r"|没有?(?:限制|要求)|(?: limit)? ?" + en("do(?:es)? not matter|is not important|whatever"))
# "不要时间太长" is a wish for something short, and so is "no long episodes".
_NOT_LIFTED = r"(?!\s*(?:太|超|过|多|短|长|在|低|高|under|below|over|longer|shorter))"
_FREE = {name: re.compile(
    rf"(?:{_LIFT})\s*(?:掉|了|什么|the|a|on|any)?\s*(?:{words}){_LIMIT_WORD}?{_NOT_LIFTED}"
        rf"|(?:不要|没有?|别有?)\s*(?:什么|任何)?(?:{words}){_LIMIT_WORD}"
        r"|" + en('no|without(?: any?)?') + rf" (?=(?:[a-z]+ )?(?:limits?|cap)(?![a-z]))(?:{words})(?: (?:limits?|cap))?(?![a-z])"
        rf"|(?:{words}){_LIMIT_WORD}?\s*(?:什么的|就|也|方面|上|给我|我|真的|其实|完全)*\s*(?:{_LIFTED})")
    for name, words in _NAMES.items()}


def freed(text: str) -> set[str | None]:
    """The limits that the message takes back. None stands for the length of whatever is looked for."""
    return {name for name, cue in _FREE.items() if cue.search(text)}


_VAGUE = re.compile(
    r"[太很偏过]长(?!了|的话)|短一?[点些]|短的|较短|短片|很短|超短|别长|长一?[点些]|长片|不长|不用太久|太久(?!了)|快速看完|一口气|一下子看完|碎片时间|"
        + en(rf"(?:short|long|quick|brief|lengthy|bite-?sized)(?:er|est)? {ANY_WORK}|shorter|longer|bite-?sized"
        r"|(?:not (?:too |that |so |very )?|too |keep it |make it |something |nothing (?:too )?|be |is )(?:short|long|quick"
        r"|brief|lengthy)"))


def is_vague_length(text: str) -> bool:
    """ "短一点" without a number to go by."""
    return bool(_VAGUE.search(text)) and not lengths(text) and not freed(text)


def without_lengths(text: str) -> str:
    """The text without numbers and limits, and without the words that belong to them."""
    for match in reversed([*_LENGTH.finditer(text)]):
        before, after = text[:match.start()], text[match.end():]
        starts = [found.start() for _, cue in _BEFORE_CUES if (found := cue.search(before, max(0, len(before) - _NEAR)))]
        ends = [match.end() + found.end() for _, cue in _AFTER_CUES if (found := cue.match(after))]
        text = f"{text[:min(starts, default=match.start())]} {text[max(ends, default=match.end()):]}"
    for cue in _FREE.values():
        text = cue.sub(" ", text)
    return text
