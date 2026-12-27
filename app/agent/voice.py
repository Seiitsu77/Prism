"""How answers sound, in Chinese and English, without a model. The persona is described in prompts/persona-1.md.

Everything said here comes from Facts, from the list or from the conditions in force. Whatever is not on record is
named as missing. The opening varies from one message to the next, and the same request always gets the same words.
"""
from __future__ import annotations

import hashlib
import re
from collections.abc import Sequence
from typing import Any

from app.agent import questions as q
from app.agent import replies
from app.agent.genres import MOVIE_GENRES
from app.agent.lexicon import THEMES
from app.knowledge import Facts
from app.library import Work
from app.schemas import MAX_THEMES, AnimeFilters, Item, MovieFilters

VERSION = "voice-1"  # Goes with the templates below. A test fails if they change without a new one.
# What a question about a single work can go on with: "那第三部呢".
SINGLE_TOPICS = ("overview", "plot", "length", "year", "people", "rating", "where", "other")

ENGLISH_LABELS = {
    "心理博弈": "mind games", "悬疑": "mystery", "推理": "detective stories", "科幻": "sci-fi", "奇幻": "fantasy", "冒险": "adventure",
    "热血": "high-energy action", "治愈": "heartwarming stories", "恋爱": "romance", "喜剧": "comedy", "日常": "slice of life", "校园": "school life",
    "运动": "sports", "音乐": "music", "历史": "history", "战争": "war", "犯罪": "crime", "恐怖": "horror", "剧情": "drama", "纪录": "documentary",
    "动作": "action", "惊悚": "thriller",
}
_CHANNEL = {"zh": {"movie": "电影", "anime": "动漫"}, "en": {"movie": "film", "anime": "anime"}}


def pick(seed: str, *options: str) -> str:
    """One of several ways to say the same."""
    return options[hashlib.sha256(f"{seed}:{len(options)}".encode()).digest()[0] % len(options)]


# --- Pieces ------------------------------------------------------------------------------------------------------

def _title(work: Work, lang: str) -> str:
    return f"《{work.title}》" if lang == "zh" else f"“{work.title}”"


def titles(works: Sequence[Work], lang: str, *, years: bool = False) -> str:
    named = [_title(w, lang) + ((f"（{w.year}）" if lang == "zh" else f" ({w.year})") if years and w.year else "") for w in works]
    return joined(named, lang)


def joined(words: Sequence[str], lang: str) -> str:
    if len(words) < 2:
        return "".join(words)
    if lang == "zh":
        return "、".join(words[:-1]) + "和" + words[-1]
    return ", ".join(words[:-1]) + " and " + words[-1]


def labels(names: Sequence[str], lang: str) -> str:
    return "、".join(names) if lang == "zh" else ", ".join(ENGLISH_LABELS.get(name, name) for name in names)


def length(value: int, domain: str, lang: str) -> str:
    if domain == "movie":
        return f"{value} 分钟" if lang == "zh" else f"{value} minutes"
    return f"{value} 集" if lang == "zh" else f"{value} episode" + "s" * (value != 1)


def described(work: Work, lang: str) -> str:
    """The year, kind and length of a work, as far as they are known."""
    kind = _CHANNEL[lang][work.domain]
    named = labels(work.labels[:4], lang)
    if lang == "zh":
        parts = [f"{work.year} 年的{kind}" if work.year else kind, f"类型有{named}" if named else "", length(work.length, work.domain, lang) if work.length else ""]
        return "，".join(filter(None, parts))
    article = "an" if kind == "anime" and not work.year else "a"
    parts = [f"{article} {work.year} {kind}" if work.year else f"{article} {kind}", f"tagged {named}" if named else "", length(work.length, work.domain, lang) if work.length else ""]
    return ", ".join(filter(None, parts))


def _is(work: Work, lang: str) -> str:
    known = described(work, lang)
    return f"{_title(work, lang)}是{' ' * known[0].isdigit()}{known}" if lang == "zh" else f"{_title(work, lang)} is {known}"


def written_in(text: str) -> str:
    return "zh" if re.search("[\u3400-\u9fff]", text) else "en"


def _synopsis(work: Work, lang: str) -> str:
    """As it is on record. Nobody has translated it, and no translation is made up here."""
    if written_in(work.synopsis) == lang:
        return work.synopsis
    return f"简介只有英文原文：{work.synopsis}" if lang == "zh" else f"The synopsis is only on record in Chinese: {work.synopsis}"


def _only_here(lang: str) -> str:
    """How far an answer from the catalogue reaches. It goes with every "latest", and no model gets to word it."""
    return ("这只代表我们片库里的情况。我没法联网核实，所以不能保证它就是全球最新的一部。" if lang == "zh" else
            "That's only what our catalogue has. I can't check online, so I can't promise it's the newest one anywhere.")


# --- Answers to questions ----------------------------------------------------------------------------------------

def tell(facts: Facts, lang: str, seed: str) -> str:
    text = {
        "search_catalog": _looked_up, "get_item_details": _details, "compare_items": _compared,
        "explain_recommendation": _explained, "answer_question": _answered,
    }[facts.tool](facts, lang, seed)
    if statement := facts.statement:
        said = (f"据{statement.source}（{statement.as_of.isoformat()}）：{statement.text}" if lang == "zh" else
                f"According to {statement.source} ({statement.as_of.isoformat()}): {statement.text}")
        return said if facts.outcome == "none" else f"{said}{'' if lang == 'zh' else ' '}{text}"
    return text


def scope_note(facts: Facts, lang: str) -> str | None:
    """The sentence that has to be in the answer, whoever words the rest of it."""
    return _only_here(lang) if facts.topic == "latest" and facts.works and not facts.statement else None


def _gone(lang: str) -> str:
    return "这部作品现在不能展示了，刷新一下列表再看吧。" if lang == "zh" else "That title can't be shown any more. Please refresh the list."


def _looked_up(facts: Facts, lang: str, seed: str) -> str:
    total = facts.more["total"]
    if not total:
        return pick(seed, "片库里没找到片名对得上的作品。可能是译名不同，换个名字，或者只说其中几个字再试试？",
                    "我翻了一遍片库，没有片名对得上的。换个译名再找找？") if lang == "zh" else (
            "I couldn't find a title like that in our catalogue. It may go by another name, so try a different spelling or just part of it.")
    if total == 1:
        [work] = facts.works
        return (f"找到啦！{_title(work, lang)}，{described(work, lang)}。" if lang == "zh" else f"Found it! {_title(work, lang)}: {described(work, lang)}.")
    named = titles(facts.works, lang, years=True)
    if lang == "zh":
        return f"片库里有 {total} 部片名对得上" + ("，先列几部：" if total > len(facts.works) else "：") + f"{named}。想细看哪一部？"
    return f"{total} titles match" + (", including " if total > len(facts.works) else ": ") + f"{named}. Which one would you like to hear about?"


def which(works: Sequence[Work], lang: str) -> str:
    named = titles(works, lang, years=True)
    return f"你说的是哪一部？我想到的有{named}。" if lang == "zh" else f"Which one do you mean: {named}?"


def _details(facts: Facts, lang: str, seed: str) -> str:
    if facts.outcome == "gone":
        return _gone(lang)
    [work] = facts.works
    zh, title, known = lang == "zh", _title(work, lang), described(work, lang)
    if facts.topic == "length":
        if work.length is None:
            return f"资料里没写{title}有多长，我就不猜啦。" if zh else f"The record for {title} doesn't say how long it is, so I won't guess."
        long = length(work.length, work.domain, lang)
        if work.domain == "movie":
            return f"{title}片长 {long}。" if zh else f"{title} runs {long}."
        return f"{title}一共 {long}。" if zh else f"{title} has {long}."
    if facts.topic == "year":
        return _year(work, facts.more["when"], lang)
    if facts.topic == "plot":
        if work.synopsis:
            return f"{title}的简介是这样写的：{work.synopsis}" if zh and written_in(work.synopsis) == "zh" else f"{title}的{_synopsis(work, lang)}" if zh else f"Here is what's on record for {title}. {_synopsis(work, lang)}"
        if work.labels:
            return (f"资料里没有{title}的剧情简介，我不想瞎编。能确定的是，它是{' ' * known[0].isdigit()}{known}。" if zh else
                    f"There's no synopsis for {title} on record, and I'd rather not make one up. What I do know: it's {known}.")
        return f"资料里没有{title}的剧情简介，也没有类型，这个我答不上来。" if zh else f"There's neither a synopsis nor a genre for {title} on record, so I can't say."
    if facts.topic == "people":
        if work.credited:
            return (f"{title}的主创名单里没有标明谁是导演、谁是演员，所以我没法确认，免得说错。" if zh else
                    f"The credits I have for {title} don't say who did what, so I can't tell you who directed it or who stars in it.")
        return f"片库里没有{title}的主创资料，这个我答不了。" if zh else f"I have no credits for {title}, so I can't answer that one."
    if facts.topic == "rating":
        return (f"片库里没有评分，好不好看我不敢替你下结论。{_is(work, lang)}。这个口味合你的话，可以先收藏着。" if zh else
                f"I have no ratings, so I won't judge it for you. {title} is {known}. If that sounds like your thing, save it for later.")
    if facts.topic == "where":
        return (f"在哪里能看经常会变，我没法联网确认。去你常用的平台搜{title}最准。" if zh else
                f"Where it's streaming changes all the time and I can't check online. Searching {title} on the services you use is the safest bet.")
    if facts.topic == "other":
        return f"这方面片库里没有{title}的资料，我就不乱说了。" if zh else f"I have nothing on record about that for {title}, so I'd rather not guess."
    text = _is(work, lang) + ("。" if zh else ".")
    if work.synopsis:
        return f"{text}{'' if zh else ' '}{_synopsis(work, lang)}"
    return text + (pick(seed, "剧情简介还没收录，不然能多聊几句。", "简介还没有，想知道多长、哪年的可以接着问。") if zh else " There's no synopsis yet.")


def _year(work: Work, when: str, lang: str) -> str:
    title, zh = _title(work, lang), lang == "zh"
    if when == "undated":
        return f"资料里没写{title}是哪一年的，我就不猜啦。" if zh else f"The record for {title} has no year, so I won't guess."
    if when == "released":
        return f"{title}是 {work.year} 年的。" if zh else f"{title} is from {work.year}."
    if when == "upcoming":
        return (f"{title}标的是 {work.year} 年，按年份看还没上映。具体日期我没法联网核实。" if zh else
                f"{title} is listed for {work.year}, so by the year it isn't out yet. I can't check the exact date online.")
    return (f"{title}标的是 {work.year} 年，就是今年。资料里没有具体日期，上没上映我说不准。" if zh else
            f"{title} is listed for {work.year}, which is this year. There's no exact date on record, so I can't tell whether it's out yet.")


def _answered(facts: Facts, lang: str, seed: str) -> str:
    if facts.outcome == "several":
        return which(facts.works, lang)
    if facts.topic == "latest":
        return _latest(facts, lang)
    if facts.topic == "order":
        return _order(facts, lang)
    if facts.outcome == "none":
        if facts.topic == "where":
            return ("片库里没找到它，在哪里能看我也没法联网确认。去你常用的平台搜一下最准。" if lang == "zh" else
                    "I can't find it in our catalogue, and I can't check online where it's streaming. Searching the services you use is the safest bet.")
        return ("片库里没找到叫这个名字的作品，我也没法联网查，所以不好乱说。要是译名不同，换个名字再问我一次？" if lang == "zh" else
                "I can't find anything by that name in our catalogue and I can't look it up online, so I'd rather not guess. It may go by another name.")
    return _details(facts, lang, seed)


def _latest(facts: Facts, lang: str) -> str:
    zh = lang == "zh"
    if facts.outcome == "none":
        return ("片库里没找到这个系列。已经上映的里面哪部最新、有没有还没上映的，都要联网才能确认，我现在查不了，就不随便报片名了。看官方公告最稳妥。" if zh else
                "I can't find that series in our catalogue. Which one came out last, and whether another is on its way, would need a look online, and I can't do that. "
                "So I won't just name one. The official announcements are your best bet.")
    newest, undated, parts = facts.more["newest"], facts.more["undated"], []
    if this_year := newest.get("this_year"):
        named = titles(this_year, lang)
        parts.append(f"片库里年份最新的是{named}，标的是 {this_year[0].year} 年。资料里没有具体日期，上没上映我说不准。" if zh else
                     f"The most recent one in our catalogue is {named}, listed for {this_year[0].year}. There's no exact date on record, so I can't tell whether it's out yet.")
    if released := newest.get("released"):
        named, year = titles(released, lang), released[0].year
        if this_year:
            parts.append(f"再往前是{named}（{year}），这个已经上映了。" if zh else f"Before that came {named} ({year}), which is out.")
        else:
            parts.append(f"片库里已经上映的，最新是{named}（{year}）。" if zh else f"Of the ones that are out, the most recent in our catalogue is {named} ({year}).")
    if upcoming := newest.get("upcoming"):
        named, year = titles(upcoming, lang), upcoming[0].year
        parts.append(f"另外还收了{named}，标的是 {year} 年，按年份看还没上映。" if zh else f"It also lists {named} for {year}, which isn't out yet by the year.")
    if not newest:
        parts.append(f"片库里有{titles(facts.works, lang)}，但都没标年份，分不出哪部最新。" if zh else
                     f"Our catalogue has {titles(facts.works, lang)}, but without any years, so I can't tell which one is the latest.")
    elif undated:
        parts.append(f"还有 {undated} 部没标年份，没算进来。" if zh else f"Another {undated} without a year didn't count.")
    if facts.statement:
        return ("" if zh else " ").join(parts)
    return ("" if zh else " ").join([*parts, _only_here(lang)])


def _order(facts: Facts, lang: str) -> str:
    zh, total, dated = lang == "zh", facts.more.get("total", 0), facts.more.get("dated", 0)
    if not total:
        return "片库里没找到这个系列，顺序我就不乱排了。" if zh else "I can't find that series in our catalogue, so I won't make up an order."
    if not dated:
        return (f"片库里对得上的有 {total} 部：{titles(facts.works, lang)}。都没标年份，先后我排不出来。" if zh else
                f"{total} titles match: {titles(facts.works, lang)}. None of them has a year, so I can't put them in order.")
    line = ("→" if zh else " → ").join(titles([w], lang, years=True) for w in facts.works)
    if zh:
        return f"片库里对得上的有 {total} 部，按年份是：{line}。" + ("后面还有几部没列。" if dated > len(facts.works) else "") + "这是年份顺序，不一定是剧情顺序，片库也可能没收全。"
    return f"{total} titles match. By year: {line}." + (" There are a few more." if dated > len(facts.works) else "") + " That's the order of release years, which may not be the story's order, and our catalogue may not have all of them."


def _compared(facts: Facts, lang: str, seed: str) -> str:
    if facts.outcome == "gone":
        return "其中有作品现在查不到资料，没法比较。" if lang == "zh" else "I can't look up one of them any more, so I can't compare them."
    works, zh = facts.works, lang == "zh"
    if facts.topic in ("length", "year"):
        return _by_number(facts, lang)
    parts = [_is(w, lang) for w in works]
    text = ("；" if zh else "; ").join(parts) + ("。" if zh else ".")
    if facts.topic == "better":
        text = ("哪部更好看要看口味，片库里也没有评分，我就摆摆能确定的。" if zh else "Which one is better is up to your taste, and I have no ratings. Here is what I do know. ") + text
    more, own = [], facts.more["own"]
    if shared := facts.more["shared"]:
        more.append(f"共同点是{labels(shared, lang)}。" if zh else f"What they share: {labels(shared, lang)}.")
    if len(works) == 2 and (tip := _choice(works, own, facts.more["comparable"], lang)):
        more.append(tip)
    return text + ("" if zh else " " * bool(more)) + ("" if zh else " ").join(more)


def _choice(works: Sequence[Work], own: dict[str, list[str]], comparable: bool, lang: str) -> str | None:
    """What speaks for which one. Only what is on record, so there is no better or worse."""
    zh, (a, b) = lang == "zh", works
    if comparable and a.length and b.length and a.length != b.length:
        short, other = (a, b) if a.length < b.length else (b, a)
        gap = length(other.length - short.length, a.domain, lang)
        if own[other.item_key]:
            return (f"想省点时间就先看{_title(short, lang)}，短 {gap}；想看{labels(own[other.item_key][:2], lang)}就选{_title(other, lang)}。" if zh else
                    f"Short on time? {_title(short, lang)} is {gap} shorter. In the mood for {labels(own[other.item_key][:2], lang)}? Go for {_title(other, lang)}.")
        return f"想省点时间就先看{_title(short, lang)}，短 {gap}。" if zh else f"Short on time? {_title(short, lang)} is {gap} shorter."
    if own[a.item_key] and own[b.item_key]:
        return (f"想看{labels(own[a.item_key][:2], lang)}选{_title(a, lang)}，想看{labels(own[b.item_key][:2], lang)}选{_title(b, lang)}。" if zh else
                f"Pick {_title(a, lang)} for {labels(own[a.item_key][:2], lang)}, or {_title(b, lang)} for {labels(own[b.item_key][:2], lang)}.")
    return None


def _by_number(facts: Facts, lang: str) -> str:
    works, zh, by_length = facts.works, lang == "zh", facts.topic == "length"
    values = {w.item_key: w.length if by_length else w.year for w in works}
    if by_length and not facts.more["comparable"]:
        return "一部按分钟算，一部按集数算，没法直接比长短。" if zh else "One is counted in minutes and the other in episodes, so their lengths don't compare."
    if missing := [w for w in works if values[w.item_key] is None]:
        what = ("长度" if by_length else "年份") if zh else ("length" if by_length else "year")
        return f"资料里没有{titles(missing, lang)}的{what}，没法比。" if zh else f"There's no {what} on record for {titles(missing, lang)}, so I can't compare."
    ordered = sorted(works, key=lambda w: (values[w.item_key], w.item_key))

    def said(work: Work) -> str:
        value = length(work.length, work.domain, lang) if by_length else f"{work.year} 年" if zh else str(work.year)
        return f"{_title(work, lang)}{value}" if zh else f"{_title(work, lang)} ({value})"

    if values[ordered[0].item_key] == values[ordered[-1].item_key]:
        what = ("一样长" if by_length else "是同一年的") if zh else ("equally long" if by_length else "from the same year")
        return f"{titles(ordered, lang)}{what}：{said(ordered[0]).rpartition('》')[2]}。" if zh else f"They are {what}: {joined([said(w) for w in ordered], lang)}."
    if len(ordered) > 2:
        way = ("从短到长" if by_length else "从早到晚") if zh else ("From short to long" if by_length else "From old to new")
        return f"{way}：{'，'.join(map(said, ordered))}。" if zh else f"{way}: {', '.join(map(said, ordered))}."
    more = ("更长" if by_length else "更新") if zh else ("longer" if by_length else "more recent")
    return (f"{said(ordered[0])}，{said(ordered[1])}，后者{more}。" if zh else f"{_title(ordered[1], lang)} is the {more} one: {said(ordered[0])}, {said(ordered[1])}.")


# --- Why something is on the list --------------------------------------------------------------------------------

def _explained(facts: Facts, lang: str, seed: str) -> str:
    if facts.outcome == "gone":
        return _gone(lang)
    return ranked(facts, lang)


def ranked(facts: Facts, lang: str) -> str:
    """The reasons as the recommendation module has worked them out. No model ever words these."""
    zh, [work] = lang == "zh", facts.works
    said = [text for reason in facts.more["reasons"] if (text := _reason(reason, work, lang))]
    if not said:
        return (f"{_title(work, lang)}没有能核实的个人化理由，我就不硬编啦。" if zh else
                f"There's no personal reason that I can back up for {_title(work, lang)}, and I won't invent one.")
    return ("" if zh else " ").join(said)


def synopsis(work: Work, lang: str) -> str:
    """What happens in a work, word for word as it is on record, as a whole sentence. Empty if nothing is."""
    if not work.synopsis:
        return ""
    return _synopsis(work, lang) + ("" if work.synopsis[-1] in "。.!！?？…" else "。" if lang == "zh" else ".")


def followed(first: str, second: str, lang: str) -> str:
    return (" " if lang == "en" or first and first[-1].isascii() else "").join(filter(None, (first, second)))


def viewing(work: Work, liked: Work | None, lang: str) -> str | None:
    """What to expect of a work: advice from its record, which had no part in the order of the list."""
    zh, parts = lang == "zh", [told] if (told := synopsis(work, lang)) else []
    if work.length and work.domain == "movie" and work.length >= 130:
        parts.append(f"片长 {work.length} 分钟，适合留出一段整块的时间。" if zh else f"At {work.length} minutes it needs a free evening.")
    elif work.length and work.domain == "movie" and work.length <= 95:
        parts.append(f"只有 {work.length} 分钟，时间不多也能看完。" if zh else f"At {work.length} minutes it fits into a short evening.")
    elif work.length and work.domain == "anime":
        parts.append(f"一共 {length(work.length, 'anime', lang)}" + ("，一个周末就能看完。" if work.length <= 13 else "，要多花些时间。") if zh else
                     f"It has {length(work.length, 'anime', lang)}" + (", so a weekend will do." if work.length <= 13 else ", so it takes some time."))
    if liked:
        new = [name for name in work.labels if name not in liked.labels]
        if new:
            parts.append(f"跟{_title(liked, lang)}比，它多了{labels(new[:2], lang)}。" if zh else f"Compared with {_title(liked, lang)}, it adds {labels(new[:2], lang)}.")
    return ("" if zh else " ").join(parts) or None


def with_viewing(ranking: str, words: str, lang: str) -> str:
    """The two kinds of reasons next to each other, and told apart."""
    return f"{ranking}\n看点（来自作品资料，没有参与排序）：{words}" if lang == "zh" else f"{ranking}\nWhat to expect (from its record, not part of the ranking): {words}"


def _reason(reason: dict[str, Any], work: Work, lang: str) -> str | None:
    zh, title = lang == "zh", _title(work, lang)
    found = {e["field"]: e["values"] for e in reason["evidence"]}
    if reason["kind"] == "preference":
        shared = [text for field, values in found.items() if (text := _shared(field, values, work, lang))]
        if not shared:
            return None
        liked = f"《{reason['reference']['title']}》" if zh and reason["reference"] else f"“{reason['reference']['title']}”" if reason["reference"] else "你喜欢过的一部" if zh else "something you liked"
        return (f"{title}排在这里，是因为你喜欢过{liked}：{'，'.join(shared)}。" if zh and reason["reference"] else f"{title}排在这里，参考了{liked}：{'，'.join(shared)}。" if zh else
                f"{title} is here because you liked {liked}: {joined(shared, 'en')}.")
    if reason["kind"] == "filters":
        met = [text for field, values in found.items() if (text := _condition(field, values, lang))]
        return (f"它符合你现在的条件：{'，'.join(met)}。" if zh else f"It meets what you asked for: {joined(met, 'en')}.") if met else None
    if reason["kind"] == "exploration":
        decade = found.get("decade")
        named = labels(found.get("genres", ())[:3], lang)
        if zh:
            what = (f"{decade[0]} 年代的" if decade else "") + (f"{named}片" if named else "一部") if decade or named else ""
            return "现在还没有可以参考的喜欢，所以这份列表先照顾不同的类型和年代" + (f"，{title}是其中{what}。" if what else "。")
        what = joined([w for w in (f"the {decade[0]}s" if decade else "", named) if w], "en")
        return "There are no likes to go by yet, so this list covers different genres and decades" + (f". {title} stands for {what}." if what else ".")
    if reason["kind"] == "diversity":
        return "为了让列表不太雷同，它的位置往前挪了一点。" if zh else "It was moved up a little to keep the list varied."
    return None


def _shared(field: str, values: list[Any], work: Work, lang: str) -> str | None:
    zh = lang == "zh"
    if field in ("genres", "labels"):
        return (f"都有{labels(values, lang)}" if zh else f"both have {labels(values, lang)}") if values else None
    if field == "release_year" and len(values) == 2:
        return "年代接近" if zh else "they are from around the same time"
    if field == "minutes" and len(values) == 2:
        return "片长接近" if zh else "they are about as long"
    return {"creators": "主创有重合" if zh else "they share some of the people behind them", "studios": "制作方有重合" if zh else "they share a studio",
            "series": "同属一个系列" if zh else "they belong to one series"}.get(field)


def _condition(field: str, values: list[Any], lang: str) -> str | None:
    zh = lang == "zh"
    if field == "themes":
        return labels(values, lang)
    if field in ("max_minutes", "max_episodes") and values:
        long = length(values[0], "movie" if field == "max_minutes" else "anime", lang)
        return f"{long}以内" if zh else f"no longer than {long}"
    if field == "avoided" and values:
        return f"避开了{labels(values, lang)}" if zh else f"no {labels(values, lang)}"
    return None


def not_listed(lang: str) -> str:
    return ("它不在当前的列表里了，所以没有排在这里的原因可讲。想了解它本身的话可以接着问。" if lang == "zh" else
            "It isn't on the current list, so there's no reason for its place to give. You can still ask me about the title itself.")


def whole_list(filters: AnimeFilters | MovieFilters, avoided: tuple[str, ...], first: str | None, lang: str) -> str:
    """What the list as a whole goes by. `first` explains the title at the top of it, if that is about more than conditions."""
    zh, met = lang == "zh", []
    if filters.themes:
        met.append(labels(filters.themes, lang))
    if filters.length_limit:
        met.append(_condition("max_minutes" if filters.domain == "movie" else "max_episodes", [filters.length_limit], lang))
    if avoided and filters.domain == "movie":
        met.append(_condition("avoided", list(avoided), lang))
    if zh:
        text = f"这份列表先按你的条件筛：{'，'.join(met)}。" if met else "这份列表没有设条件。"
        return text + (f"拿排在最前的来说：{first}" if first else "排序里没有能核实的个人化依据，所以我不会说它是按你的口味排的。")
    text = f"This list keeps to what you asked for: {joined(met, 'en')}." if met else "There are no conditions on this list."
    return text + (f" Take the first one: {first}" if first else " I have nothing personal behind the order that I could back up, so I won't claim it follows your taste.")


# --- Small talk and questions back -------------------------------------------------------------------------------

_TALK = {
    "zh": {
        "greeting": ("嗨～今天想看点什么？说心情、类型或者时长都行🎬", "你好呀！想看电影还是动漫？也可以直接告诉我现在的心情。", "来啦！今天想轻松一点，还是来部带劲的？"),
        "thanks": ("不客气～看完合不合口味，都可以告诉我。", "能帮上忙就好😊 还想看别的随时说。", "小事一桩！祝你看得开心。"),
        "identity": ("我是 Prism 的推荐助手，是个程序，不是真人。挑电影、挑动漫，或者聊聊列表里的作品，都可以找我。",),
        "abilities": ("我可以按类型和时长帮你挑电影、动漫，按片名找作品，介绍或比较列表里的几部，也能说明为什么推荐它。看过的、喜欢的告诉我就会记下，点错了说“撤销”就行。",),
        "privacy": ("你打的原话我不会保存。留下来的只有当前的列表和条件，还有你点过的喜欢、收藏、看过和跳过，这样下次能接着推荐。想撤回最近一次，说“撤销”就行。",),
        "praise": ("听到这个好开心😊 要不要再挑一部？", "嘿嘿，那我继续努力～还想看点什么？"),
        "ack": ("好嘞～想看什么随时说。", "嗯嗯，需要我挑片子就喊我。", "收到～想换换口味的话直接告诉我。"),
        "bye": ("拜拜，祝你看得开心👋", "好的，下次想看片再来找我～"),
        "feeling": ("嗯，我在听。想换换心情的话，我可以帮你挑一部轻松的。", "听到了。想看点什么陪陪你？轻松的、带劲的都有。"),
        "other": ("这个我不太会聊，不过挑片子我很在行。今天想看点什么？", "我还是更擅长聊电影和动漫～想看哪一类？"),
    },
    "en": {
        "greeting": ("Hi there! What are you in the mood for? A genre, a mood or a length will do 🎬", "Hey! A film or some anime today? You can also just tell me how you feel."),
        "thanks": ("You're welcome! Tell me afterwards whether it was your thing.", "Happy to help 😊 Just say so if you'd like something else."),
        "identity": ("I'm Prism's recommendation assistant. I'm a program, not a person. Ask me to pick a film or some anime, or about anything on your list.",),
        "abilities": ("I can pick films and anime by genre and length, look up titles, tell you about the ones on your list or compare them, and explain why I picked them. Tell me what you've seen or liked and I'll note it. If that was a slip, just say “undo”.",),
        "privacy": ("I don't keep the words you type. What stays is your current list and its conditions, and what you've liked, saved, watched or skipped, so that I can go on from there. Say “undo” to take back the last one.",),
        "praise": ("That's lovely to hear 😊 Shall I find you another one?", "Thank you! What would you like to watch next?"),
        "ack": ("Alright! Just say so when you want something to watch.", "Okay. I'm here if you need a pick."),
        "bye": ("Bye, enjoy the show 👋", "See you! Come back whenever you need something to watch."),
        "feeling": ("I hear you. Would something light help? I can pick one.",),
        "other": ("I'm not much help with that, but I'm good at picking films. What are you in the mood for?",),
    },
}


def talk(about: str, lang: str, seed: str) -> str:
    return pick(seed, *_TALK[lang][about])


def ask_which(candidates: Sequence[str], count: int, lang: str) -> str:
    """Nothing says which work is meant."""
    if candidates:
        named = joined([f"《{t}》" if lang == "zh" else f"“{t}”" for t in candidates], lang)
        return f"你说的是{named}里的哪一部？" if lang == "zh" else f"Which one do you mean: {named}?"
    if not count:
        return "现在列表里还没有作品。先告诉我想看什么，或者直接说片名。" if lang == "zh" else "There's nothing on the list yet. Tell me what you'd like to watch, or name a title."
    return "你说的是哪一部？可以说第几部，或者直接说片名。" if lang == "zh" else "Which one do you mean? Give me its number on the list, or its title."


def which_two(lang: str) -> str:
    return "想比较哪两部？可以说第几部和第几部，或者直接说片名。" if lang == "zh" else "Which two shall I compare? Give me their numbers on the list, or their titles."


def no_such_place(count: int, lang: str) -> str:
    return f"当前列表只有 {count} 部。你说的是第几部？" if lang == "zh" else f"There are only {count} on the list. Which one do you mean?"


def cannot_compare(lang: str) -> str:
    return "片库里没找到其中一部，没法比较。换个译名再试试？" if lang == "zh" else "I can't find one of them in our catalogue, so I can't compare them. It may go by another name."


def similar(work: Work, domain: str, themes: Sequence[str], lang: str) -> str:
    """Instead of what cannot be done yet: the kinds that the work is on record with, which can be searched for."""
    if lang == "zh":
        return f"我还没法直接找和{_title(work, lang)}相似的，不过可以按它的类型来。要换成{labels(themes, lang)}的{_CHANNEL[lang][domain]}吗？"
    return f"I can't look for titles like {_title(work, lang)} directly yet, but I can go by its kind. Shall I look for {labels(themes, lang)} {'films' if domain == 'movie' else 'anime'}?"


def elsewhere(domain: str, themes: Sequence[str], lang: str) -> str:
    """Nothing here, and something on the other channel."""
    here = "anime" if domain == "movie" else "movie"
    if lang == "zh":
        return f"{_CHANNEL[lang][here]}里没有符合条件的，不过{_CHANNEL[lang][domain]}里有{labels(themes, lang)}的。要换过去看看吗？"
    return f"There's no {_CHANNEL[lang][here]} like that, but there are {labels(themes, lang)} {'films' if domain == 'movie' else 'anime'}. Shall we switch?"


def confirm(action: str, title: str, lang: str) -> str:
    """Asks before writing what only a model has read in the message."""
    if lang == "zh":
        return {"watched": f"要把《{title}》标记为看过吗？", "save": f"要收藏《{title}》吗？", "like": f"要记下你喜欢《{title}》吗？",
                "skip": f"要跳过《{title}》吗？", "undo": f"要撤销最近一次反馈吗？就是《{title}》那次。"}[action]
    return {"watched": f"Shall I mark “{title}” as watched?", "save": f"Shall I save “{title}”?", "like": f"Shall I note that you like “{title}”?",
            "skip": f"Shall I skip “{title}”?", "undo": f"Shall I undo your last feedback, the one about “{title}”?"}[action]


# --- Changes to the list, in the words of the persona ------------------------------------------------------------

class PlainVoice:
    """The fixed answers to instructions, which contracts/flow.json shows and the frontend was built with."""

    def found(self, filters, items, avoided, lang: str, seed: str) -> str:
        return replies.found(filters, items, avoided)

    def recorded(self, action: str, filters, items, avoided, lang: str, seed: str) -> str:
        return replies.recorded(action, filters, items, avoided)

    def question(self, text: str, lang: str) -> str:
        return text


class WarmVoice(PlainVoice):
    """For the agent mode. It says what matters about the change, and not the conditions that the page shows anyway."""

    def found(self, filters, items: tuple[Item, ...], avoided, lang: str, seed: str) -> str:
        if not items:
            return self._nothing(filters, avoided, lang)
        zh, top, count, channel = lang == "zh", items[0].title, len(items), _CHANNEL[lang][filters.domain]
        without = "" if not avoided or filters.domain != "movie" else f"{labels(avoided, lang)}已经避开了。" if zh else f"I've kept out {labels(avoided, lang)}. "
        if count == 1:
            return without + (pick(seed, f"符合的只有一部，但正好可以试试《{top}》。", f"就它啦：《{top}》。") if zh else f"Just one fits: “{top}”.")
        if zh:
            return without + pick(seed, f"挑好啦，{count} 部{channel}。可以先从《{top}》看起。", f"换了一批，{count} 部{channel}都在这儿了，《{top}》排在最前面。",
                                  f"来啦，{count} 部{channel}～先看看《{top}》合不合胃口？", f"给你找了 {count} 部{channel}，《{top}》在第一个。")
        many = channel + "s" * (channel == "film")
        return without + pick(seed, f"Here are {count} {many}. You could start with “{top}”.", f"I found {count} {many} for you, with “{top}” at the top.",
                              f"{count} {many}, fresh off the shelf. How about “{top}” first?")

    def recorded(self, action: str, filters, items, avoided, lang: str, seed: str) -> str:
        done = {
            "zh": {"watched": ("记下啦，这部你看过了。", "好，标记成看过了。"), "save": ("帮你收藏好了。", "收藏啦，想看的时候再来找它。"),
                   "like": ("记住啦，你喜欢这部。", "好眼光！记下你喜欢它了。"), "skip": ("好，这部先跳过。", "没问题，换掉它。"), "undo": ("撤销好了，跟刚才没点一样。", "好，已经撤销了。")},
            "en": {"watched": ("Got it, marked as watched.",), "save": ("Saved for later.",), "like": ("Noted, you like this one.",), "skip": ("Okay, skipping it for now.",),
                   "undo": ("Done, I've undone that.",)},
        }[lang][action]
        return pick(seed, *done) + ("" if items else (" " * (lang == "en") + self._nothing(filters, avoided, lang)))

    def _nothing(self, filters, avoided, lang: str) -> str:
        if lang == "zh":
            return replies.nothing_found(filters, avoided)
        options = ["the length limit"] * bool(filters.length_limit) + [f"the themes ({labels(filters.themes, lang)})"] * bool(filters.themes)
        options += [f"what is left out ({labels(avoided, lang)})"] * bool(avoided and filters.domain == "movie")
        if not options:
            return "There's nothing else to recommend here right now. Try the other channel, or say “undo” to take back your last feedback."
        return f"Nothing fits all of that. Shall we loosen {' or '.join(options)}?"

    def question(self, text: str, lang: str) -> str:
        if lang == "zh" or not re.search("[\u3400-\u9fff]", re.sub("“[^”]*”", "", text)):
            return text  # Already in the language of the answer, whatever the titles in it are called.
        if text in ENGLISH_QUESTIONS:
            return ENGLISH_QUESTIONS[text]
        for pattern, english in _ENGLISH_PATTERNS:
            if found := pattern.fullmatch(text):
                return english.format(**{name: _TERMS.get(value, value) for name, value in found.groupdict().items()})
        return _UNCLEAR


_CAN_DO = "You can ask by channel, genre and length, like “sci-fi films under 120 minutes”."
_UNCLEAR = f"I didn't quite get that, so I haven't changed anything. {_CAN_DO}"
_GENRES = labels(MOVIE_GENRES, "en")
_KINDS = {"year": "release year", "rating": "rating", "place": "country", "language": "language or subtitles", "people": "director or cast", "award": "awards", "popularity": "popularity",
          "source": "source material", "audience": "age group", "platform": "streaming service, price or quality", "status": "whether it has finished"}
_TERMS = {"动漫": "anime", "电影": "films", "看过": "watched", "收藏": "saved", "喜欢": "liked", "跳过": "skipped", "集": "episodes", "分钟": "minutes",
          **{f"{name}片": english for name, english in ENGLISH_LABELS.items()}, **{f"{name}动漫": f"{english} anime" for name, english in ENGLISH_LABELS.items()}, **ENGLISH_LABELS}
# The same for questions that have a title, a number or a name in them.
_ENGLISH_PATTERNS = tuple((re.compile(pattern), english) for pattern, english in (
    (r"还没有可以撤销的反馈。", "There is no feedback to undo yet."),
    (r"最近一次反馈是“(?P<name>.+)”。要撤销它的话，请直接说“撤销”。", "Your last feedback was “{name}”. If you'd like to take that back, just say “undo”."),
    (r"当前没有可以指代的列表。.*", "There is no list to point at yet. Tell me first what you'd like to watch."),
    (r"当前列表里没有《(?P<title>.+)》。.*", "“{title}” isn't on the list. Which number do you mean?"),
    (r"当前列表只有 (?P<count>\d+) 部。.*", "There are only {count} on the list. Which one do you mean?"),
    (r"当前列表里的《(?P<title>.+)》不是(?P<channel>.+)。.*", "“{title}” on the list isn't one of the {channel}. Is that the one you mean?"),
    (r"你指的是第几个？.*", "Which one do you mean? Give me its number on the list."),
    (r"《(?P<title>.+)》不在当前列表里.*", "“{title}” isn't on the current list, so I can't record it here. You can use the button in the search results, or tell me the number of one on the list."),
    (r"它不在当前列表里.*", "It isn't on the current list, so I can't record that. Which number do you mean?"),
    (r"列表刚刚变了.*", "The list has just changed, so I haven't recorded anything. Which number do you mean now?"),
    (r"(?P<channel>动漫|电影)按.*筛选。要最多多少(?P<unit>集|分钟).*", "For {channel} I can only limit the number of {unit}. What's the most you'd like?"),
    (r"一次只能处理一部作品。.*", "One title at a time, please. Which number shall I start with?"),
    (r"好，那先不换。.*", "Okay, we'll leave it as it is. Just tell me when you'd like something else."),
    (r"(?:那今晚咱们看点轻松的吧。|那来点带劲的。)想看 (?P<limit>\d+) (?P<unit>集|分钟)以内的(?P<name>.+?)吗？", "How about {name} with at most {limit} {unit}?"),
    (r"(?:那今晚咱们看点轻松的吧。|那来点带劲的。)眼前这些就是.*", "That's just what you have in front of you. Pick any of them."),
    (r"现在最多 (?P<limit>\d+) (?P<unit>集|分钟)。.*", "The limit is {limit} {unit} now. Shall I drop it and keep the rest?"),
))
# By the Chinese question. The parsers only know those.
ENGLISH_QUESTIONS = {
    q.HELP: f"Just tell me what you'd like to watch. {_CAN_DO} You can also say things like “I've seen the second one”.",
    q.NOT_UNDONE: "I haven't changed anything. To take back your last feedback, just say “undo”.",
    q.NOT_RECORDED: "I haven't recorded any feedback. If you'd like me to, use the buttons on the title, or say “收藏第一个”.",
    q.NOT_CHANGED: "I haven't changed your list. If you'd like me to, just say so, like “switch to films” or “under 120 minutes”.",
    q.WHICH_SWITCH: "Would you like anime or films?",
    q.WHICH_ACTION: "What would you like to do with it? You can ask me about it, or use the buttons to save, like or skip it.",
    q.TOO_MANY_THEMES: f"You can choose up to {MAX_THEMES} themes, so I haven't changed anything. Which one shall we drop first?",
    q.WHICH_THEME: f"What kind would you like? There is {labels(THEMES, 'en')}.",
    q.WHICH_GENRE: f"What kind of film would you like? There is {_GENRES}.",
    q.WHICH_CHANNEL: "Would you like anime or films?",
    q.ONLY_TWO_CHANNELS: "I only know anime and films. Which would you like?",
    q.ANIMATED_FILM: "Animated films don't have a channel of their own yet. Would you like anime or films?",
    q.TWO_STEPS: "Let's take that in two steps: first tell me about this title, then what you'd like next. I haven't changed anything.",
    q.NO_AVOIDING: "I can't leave out themes in anime yet. What would you like to see instead?",
    q.WHICH_TO_AVOID: f"I can leave out these kinds of films: {_GENRES}. Just say something like “no horror”.",
    q.UNCLEAR: _UNCLEAR,
    q.CONFLICT: "Some of that contradicts itself, so I haven't changed anything. Tell me only what you do want.",
    q.NO_SUCH_LIMIT: "There is no such limit on your list, so there's nothing to remove.",
    q.WHICH_LENGTH: "How long is fine? Give me an upper limit, like “under 90 minutes” or “up to 12 episodes”.",
    q.WRONG_LENGTH: "Anime goes by episodes and films by minutes. Try “anime up to 12 episodes” or “films under 120 minutes”.",
    q.WHICH_WORK: "Which one do you mean? I haven't recorded any feedback.",
    q.NOT_UNDERSTOOD_NOW: "I can't read that one right now, so I haven't recorded or undone anything. The buttons on the title still work.",
    q.TOO_LONG: f"That was a bit long for me, so I haven't changed anything. {_CAN_DO}",
    q.ONLY_BY_NAME: "I can only look titles up by name, not by what happens in them. Any word of the title will do, or tell me what kind you'd like.",
    q.NO_SIMILAR: f"I can't search for titles similar to a given one yet, so I haven't changed anything. {_CAN_DO}",
    **{q.only_upper_limits(unit): f"I can only set an upper limit. What's the most {word} you'd like?" for unit, word in (("集", "episodes"), ("分钟", "minutes"))},
    **{q.cannot_filter(kind): f"I can't filter by {name} yet, so I haven't changed anything. {_CAN_DO}" for kind, name in _KINDS.items()},
}
