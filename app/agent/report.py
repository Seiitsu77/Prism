"""How a change is reported, in every mode and without a model.

A new list gets one title to start with, and what is said for it is on the list itself: the conditions that it meets and
its length. An empty one gets the conditions that were tried without, and nothing is said about what was not tried.
Nobody's taste comes into it. What put a title first is for the explanations to say, which can prove it.
"""
from __future__ import annotations

from app.agent.replies import DOMAIN_NAME, LIMIT_NAME
from app.agent.tools import Shortage
from app.agent.voice import joined, labels, length, pick
from app.schemas import LENGTH_FIELD, Item
from app.session import Proposal

# From here on somebody who is short of time would care. In minutes for films, and in episodes for anime.
_SHORTER = {"movie": 10, "anime": 6}

_DONE = {
    "zh": {"watched": ("记下啦，这部你看过了。", "好，标记成看过了。"), "save": ("帮你收藏好了。", "收藏啦，想看的时候再来找它。"),
           "like": ("记住啦，你喜欢这部。", "好眼光！记下你喜欢它了。"), "skip": ("好，这部先跳过。", "没问题，换掉它。"), "undo": ("撤销好了，跟刚才没点一样。", "好，已经撤销了。")},
    "en": {"watched": ("Got it, marked as watched.",), "save": ("Saved for later.",), "like": ("Noted, you like this one.",), "skip": ("Okay, skipping it for now.",),
           "undo": ("Done, I've undone that.",)},
}


def found(got: Proposal, shortage: Shortage | None, lang: str, seed: str) -> str:
    if not got.items:
        return nothing(got, shortage, lang)
    zh, first = lang == "zh", got.items[0]
    # Said every time, because nothing else in the answer shows that something is left out.
    without = "" if not got.avoided or got.filters.domain != "movie" else (
        f"{labels(got.avoided, lang)}已经避开了。" if zh else f"I've kept out {labels(got.avoided, lang)}. ")
    named, why = _named(first, lang), _why(first, got, lang)
    if len(got.items) == 1 and got.limit > 1:
        if zh:
            return without + f"现在符合的只有{named}这一部" + (f"，{why}。" if why else "。") + ("想多几部可选，可以试着放宽条件。" if _conditions(got) else "")
        return without + f"Only {named} fits right now." + (f" It {why}." if why else "") + (" You could try loosening a condition to find more." if _conditions(got) else "")
    if zh:
        why = why or "它排在这份列表的第一个"
        opening = pick(seed, f"先看{named}怎么样？{why}。", f"可以从{named}看起，{why}。", f"拿不定主意的话，先试试{named}：{why}。")
    else:
        why = why or "is the first on this list"
        opening = pick(seed, f"How about starting with {named}? It {why}.", f"You could start with {named}. It {why}.", f"If you can't decide, try {named} first. It {why}.")
    return without + opening + ("" if zh else " ") + _next(got, lang)


def _named(item: Item, lang: str) -> str:
    return f"《{item.title}》" if lang == "zh" else f"“{item.title}”"


def _long(item: Item) -> int | None:
    return getattr(item, LENGTH_FIELD[item.item_key.partition(":")[0]])


def _conditions(got: Proposal) -> int:
    return bool(got.filters.themes) + (got.filters.length_limit is not None) + bool(got.avoided and got.filters.domain == "movie")


def _met(item: Item, got: Proposal) -> list[str]:
    """What was asked for and is there. Whatever else an engine names was not asked for."""
    return [theme for theme in got.filters.themes if theme in item.evidence]


def _why(item: Item, got: Proposal, lang: str) -> str:
    zh, domain, most, value, met, parts = lang == "zh", got.filters.domain, got.filters.length_limit, _long(item), _met(item, got), []
    if met:
        whole = len(met) > 1 and len(met) == len(got.filters.themes)
        named = joined([labels([theme], lang) for theme in met], lang)
        parts.append((f"{named}都占了" if whole else f"是你要的{named}") if zh else f"covers {'all of ' * (len(met) > 2)}{named}" if whole else f"matches {named}")
    if value:
        long = length(value, domain, lang)
        if zh:
            parts.append(f"{long}，在 {length(most, domain, lang)}的上限内" if most else f"片长 {long}" if domain == "movie" else f"一共 {long}")
        else:
            parts.append(f"{'runs' if domain == 'movie' else 'has'} {long}" + (f", within the limit of {most}" if most else ""))
    return ("，" if zh else " and ").join(parts)


def _next(got: Proposal, lang: str) -> str:
    """What helps to choose: another one that differs in what was asked for, a shorter one, or a question."""
    zh, domain, first, others = lang == "zh", got.filters.domain, got.items[0], got.items[1:]
    met = _met(first, got)
    for theme in got.filters.themes:
        other = next((item for item in others if theme in item.evidence), None) if met and theme not in met else None
        if other:
            named, long = _named(other, lang), length(value, domain, lang) if (value := _long(other)) else ""
            if zh:
                return f"更想看{theme}的话，列表里还有{named}" + (f"，{long}。" if long else "。")
            return f"If you're more in the mood for {labels([theme], lang)}, {named} is on the list too" + (f", at {long}." if long else ".")
    value, known = _long(first), [item for item in others if _long(item)]
    shortest = min(known, key=_long, default=None)
    if value and shortest and value - _long(shortest) >= _SHORTER[domain]:
        named, long = _named(shortest, lang), length(_long(shortest), domain, lang)
        return f"想要短一点的，列表里还有{named}，{long}。" if zh else f"For something shorter, {named} is on the list too, at {long}."
    if not got.filters.themes:
        return "有想看的类型，也可以直接告诉我。" if zh else "If you have a genre in mind, you can add it."
    if not got.filters.length_limit:
        name = LIMIT_NAME[domain][0]
        return f"时间有限的话，再给我一个{name}上限就行。" if zh else "If you're short of time, you can set a limit on the length as well."
    return "不合适的话，换个类型或者长度都行。" if zh else "If it isn't right, try another genre or length."


# --- Nothing on the list -----------------------------------------------------------------------------------------

def nothing(got: Proposal, shortage: Shortage | None, lang: str) -> str:
    zh, domain = lang == "zh", got.filters.domain
    channel, other = DOMAIN_NAME[domain], DOMAIN_NAME["anime" if domain == "movie" else "movie"]
    if shortage and shortage.bare:
        return (f"{channel}频道现在没有可以展示的作品，跟你的条件没关系。可以说“换成{other}”去那边看看。" if zh else
                f"There's nothing to show in {'films' if domain == 'movie' else 'anime'} right now, whatever the conditions. You could try {'anime' if domain == 'movie' else 'films'} instead.")
    hidden = shortage is not None and shortage.hidden
    if zh:
        lead = f"符合条件的{channel}，你都看过、跳过或标过喜欢了。" if hidden and _conditions(got) else f"能推荐的{channel}，你都看过、跳过或标过喜欢了。" if hidden else f"没有符合条件的{channel}。"
    else:
        lead = "You've already watched, skipped or liked everything that fits. " if hidden else "Nothing fits all of that. "
    if shortage and shortage.without:
        return lead + _tried(got, shortage, lang)
    if hidden:
        return lead + (f"说“撤销”可以拿回最近的一部，也可以说“换成{other}”。" if zh else "You can undo your last feedback, or try the other channel.")
    if not _conditions(got):
        return f"暂时没有可以推荐的{channel}。可以说“换成{other}”去那边看看。" if zh else "There's nothing to recommend here right now. You could try the other channel."
    if shortage and _conditions(got) == 1:
        # The channel has works, but none are left without the only condition. So it is the feedback that hides them.
        return lead + ("其他的你都看过、跳过或标过喜欢了。说“撤销”可以拿回最近的一部。" if zh else "You've already watched, skipped or liked all the others. You can undo your last feedback.")
    return lead + _options(got, shortage is not None, lang)


def _tried(got: Proposal, shortage: Shortage, lang: str) -> str:
    """One condition less, and a work that is there then."""
    zh, domain, said, unknown = lang == "zh", got.filters.domain, [], ""
    name = LIMIT_NAME[domain][0]
    for condition, item in shortage.without:
        named, value = _named(item, lang), _long(item)
        if condition == "length" and value:
            long = length(value, domain, lang)
            said.append(f"说“{long}以内”，就有{named}" if zh else f"with up to {long} there is {named}")
        elif condition == "length":
            said.append(f"说“不限{name}”，就有{named}" if zh else f"without a limit on the length there is {named}")
            unknown = "不过资料里没写它多长。" if zh else " I don't know how long that one is, though."
        elif condition == "themes":
            said.append(f"说“不限主题”，就有{named}" if zh else f"without the themes ({labels(got.filters.themes, lang)}) there is {named}")
        else:
            said.append(f"说“取消排除”，就有{named}" if zh else f"without leaving out {labels(got.avoided, lang)} there is {named}")
    if zh:
        return "；".join(said) + "。" + unknown + ("想放宽哪一条？" if len(said) > 1 else "")
    text = "; ".join(said)
    return text[0].upper() + text[1:] + "." + unknown + (" Which one shall we loosen?" if len(said) > 1 else "")


def _options(got: Proposal, tried: bool, lang: str) -> str:
    """The conditions in force. If each was tried without on its own, that is said as well."""
    zh, domain, filters, options = lang == "zh", got.filters.domain, got.filters, []
    name = LIMIT_NAME[domain][0]
    if filters.length_limit is not None:
        long = length(filters.length_limit, domain, lang)
        options.append(f"{name}上限（最多 {long}，可以说“不限{name}”）" if zh else f"the limit of {long}")
    if filters.themes:
        options.append(f"主题（{labels(filters.themes, lang)}，可以说“不限主题”）" if zh else f"the themes ({labels(filters.themes, lang)})")
    if got.avoided and domain == "movie":
        options.append(f"排除的类型（{labels(got.avoided, lang)}，可以说“取消排除”）" if zh else f"what is left out ({labels(got.avoided, lang)})")
    if zh:
        return ("单独放宽哪一条都还是没有，可能要多放宽几条：" + "，".join(options) + "。") if tried else f"要放宽{'，还是'.join(options)}？"
    return (f"Loosening just one of them doesn't help either, so it may take several: {', '.join(options)}." if tried else f"Shall we loosen {' or '.join(options)}?")


# --- Feedback ----------------------------------------------------------------------------------------------------

def recorded(action: str, got: Proposal, shortage: Shortage | None, lang: str, seed: str) -> str:
    return pick(seed, *_DONE[lang][action]) + ("" if got.items else " " * (lang == "en") + nothing(got, shortage, lang))
