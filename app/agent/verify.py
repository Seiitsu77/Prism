"""From what a model has read to an intent, and whether the message bears it out. docs/agent/llm-first.md

`meant` only translates. It is used on its own to tell what the model proposed from what came of it.
`verified` is what the application acts on. It raises Doubt, and then the user is asked and nothing changes:

- A search needs words of the message for every change. They need not be words that the rules know, but words that
  are known must not say something else, and no condition that the message names for certain may be missing.
- Feedback and undo need more: the rules have to read the same action and the same work on their own, and it is
  their reading that is returned. A model alone never causes a write.
"""
from __future__ import annotations

import re
import unicodedata

from pydantic import ValidationError

from app.agent import evidence, genres, instruction
from app.agent.checks import Doubt, check_supported, check_write
from app.agent.evidence import AGAINST, FOR
from app.agent.intents import ClarifyIntent, FeedbackIntent, IntentContext, SearchIntent, UndoIntent
from app.agent.lengths import freed as freed_in
from app.agent.lengths import is_vague_length
from app.agent.lengths import lengths as lengths_in
from app.agent.lexicon import THEMES, en
from app.agent.questions import (
    ANIMATED_FILM,
    CONFLICT,
    NOT_CHANGED,
    NOT_RECORDED,
    NOT_UNDONE,
    NO_AVOIDING,
    NO_SIMILAR,
    NO_SUCH_LIMIT,
    ONLY_TWO_CHANNELS,
    TWO_STEPS,
    UNCLEAR,
    WHICH_CHANNEL,
    WHICH_GENRE,
    WHICH_LENGTH,
    WHICH_THEME,
    WHICH_TO_AVOID,
    WHICH_WORK,
    WRONG_LENGTH,
    only_so_many,
    only_upper_limits,
)
from app.agent.reading import ANY, Reading, Themes
from app.agent.rules import RuleIntentParser
from app.schemas import LIMIT_FIELD

Intent = SearchIntent | FeedbackIntent | UndoIntent | ClarifyIntent
_rules = RuleIntentParser()


def _by_rules(message: str, context: IntentContext) -> Intent:
    try:
        return _rules.read(message, context)
    except ValidationError:  # They cannot put more themes together than there may be, either.
        return ClarifyIntent(question=UNCLEAR)


# --- What it says ------------------------------------------------------------------------------------------------

def tidy(reading: Reading, context: IntentContext) -> Reading:
    """The same reading without the ways that models have of saying "keep". What it changes stays the same."""
    def themes(change: Themes, in_force: tuple[str, ...]) -> Themes:
        names = [] if change.op == "keep" else change.names  # They like to list what stays.
        op = "clear" if change.op == "replace" and names and all(n.theme == ANY for n in names) else change.op
        if op == "clear" and not in_force and not any(n.said for n in names):
            op, names = "keep", []  # Nothing is cleared that is not there, and no words claim it.
        return Themes(op=op, names=names)

    length = reading.length
    limited = context.filters.length_limit and reading.channel.to in ("keep", context.filters.domain)
    if length.op == "clear" and not length.said and not limited:
        length = length.model_copy(update={"op": "keep"})
    return reading.model_copy(update={"themes": themes(reading.themes, context.filters.themes), "length": length,
                                      "avoid": themes(reading.avoid, context.avoided)})


def meant(reading: Reading, context: IntentContext) -> Intent:
    """The reading as an intent, taken at its word. Raises Doubt if the application has no such operation."""
    reading = tidy(reading, context)
    if reading.kind == "clarify":
        return ClarifyIntent(question=UNCLEAR)
    if reading.kind == "undo":
        return UndoIntent()
    if reading.kind == "feedback":
        return _feedback(reading, context)
    return _search(reading, context)


def _feedback(reading: Reading, context: IntentContext) -> FeedbackIntent:
    work = reading.work
    if work.action == "none":
        raise Doubt("work", NOT_RECORDED)
    if work.number:
        return FeedbackIntent(action=work.action, ordinal=work.number)
    named = _named_title(work.said, context.titles)
    if not named and len(context.titles) != 1:
        raise Doubt("work", WHICH_WORK)
    return FeedbackIntent(action=work.action, title=named)


def _named_title(said: str, titles: tuple[str, ...]) -> str | None:
    """The one title in these words. The longest counts if one is part of another."""
    words = _plain(said)
    found = sorted({t for t in titles if _plain(t) and _plain(t) in words}, key=len, reverse=True)
    return found[0] if found and all(other in found[0] for other in found) else None


def _plain(text: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", text).casefold().split())


def _search(reading: Reading, context: IntentContext) -> SearchIntent:
    if reading.channel.to == "other":
        raise Doubt("channel", ONLY_TWO_CHANNELS)
    domain = None if reading.channel.to == "keep" else reading.channel.to
    target = domain or context.filters.domain
    themes, avoid = _lists(reading, context, target)
    limit = _limit(reading, target)
    try:
        return SearchIntent(domain=domain, themes=themes, avoid=avoid, **limit)
    except ValidationError:  # More themes than there may be at once.
        raise Doubt("form", UNCLEAR) from None


def _names(change: Themes) -> tuple[str, ...]:
    names = tuple(dict.fromkeys(named.theme for named in change.names))
    if change.op != "keep" and not names or (change.op == "clear") != (ANY in names) or ANY in names and len(names) > 1:
        raise Doubt("form", UNCLEAR)  # "Replace" with nothing, for example.
    return names


def _lists(reading: Reading, context: IntentContext, target: str) -> tuple[tuple[str, ...] | None, tuple[str, ...] | None]:
    """The complete lists of wanted and of excluded themes after the change, each None if it stays as it is."""
    names, out = _names(reading.themes), _names(reading.avoid)
    wants = names if reading.themes.op in ("replace", "add") else ()
    refuses = out if reading.avoid.op in ("replace", "add") else ()
    if {*wants} & {*refuses}:
        raise Doubt("conflict", CONFLICT)
    if not {*names, *out} - {ANY} <= {*(evidence.ALL_THEMES if target == "movie" else THEMES)}:
        raise Doubt("theme", WHICH_GENRE if target == "movie" else WHICH_THEME)

    current = context.filters.themes
    themes = {"keep": current, "clear": (), "replace": names, "add": tuple(dict.fromkeys(current + names)),
              "remove": tuple(t for t in current if t not in names)}[reading.themes.op]
    excludable = {*genres.MOVIE_GENRES} if target == "movie" else set()
    if not {*refuses} <= excludable | {*themes}:  # What is asked for can be dropped again, also where nothing can be excluded.
        raise Doubt("theme", WHICH_TO_AVOID if target == "movie" else NO_AVOIDING)
    themes = tuple(t for t in themes if t not in refuses)

    if reading.avoid.op in ("remove", "clear") and not (context.avoided if ANY in out else {*out} <= {*context.avoided}):
        raise Doubt("avoid", NO_SUCH_LIMIT)
    before = () if reading.avoid.op in ("clear", "replace") else context.avoided
    if reading.themes.op == "clear" and not current and reading.avoid.op == "keep":
        before = ()  # "Any genre" while the only condition on genres is what is left out. The rules take it like this, too.
    gone = {*wants} | ({*out} if reading.avoid.op == "remove" else set())  # Asking for a genre ends ruling it out.
    avoid = tuple(g for g in genres.MOVIE_GENRES if g in refuses or g in before and g not in gone)
    if target != "movie" and reading.avoid.op not in ("remove", "clear"):
        avoid = context.avoided  # They wait for the next visit to the films.
    changed = reading.themes.op != "keep" or themes != current
    return themes if changed else None, avoid if avoid != context.avoided else None


def _limit(reading: Reading, target: str) -> dict[str, int | str]:
    length = reading.length
    if length.op == "keep":
        return {}
    if length.op == "clear":
        return {"drop_limit": LIMIT_FIELD[target]}
    if length.op == "unsupported":
        raise Doubt("length", only_upper_limits("分钟" if target == "movie" else "集"))
    if length.number is None or length.unit is None:
        raise Doubt("length", WHICH_LENGTH)
    if (length.unit == "episodes") != (target == "anime"):
        raise Doubt("length", WRONG_LENGTH)
    value = length.number * (60 if length.unit == "hours" else 1)
    whole = int(value) - (length.op == "less_than" and int(value) == value)
    if whole < 1:
        raise Doubt("length", WHICH_LENGTH)
    return {LIMIT_FIELD[target]: whole}


# --- Whether the message says so ---------------------------------------------------------------------------------

def verified(reading: Reading, message: str, context: IntentContext) -> Intent:
    reading = tidy(reading, context)
    if reading.kind == "clarify":
        raise Doubt("asked", _question(reading, message, context))
    if reading.kind in ("feedback", "undo"):
        return _write(reading, message, context)
    message, _ = evidence.without_waived(message)  # "Any year will do" is no condition.
    text = evidence.prepare(message, context.titles)
    _is_a_search(message, text, context)
    _is_possible(text)
    intent = _search(reading, context)
    _themes_said(reading, text, context)
    _channel_said(reading, text, context)
    intent = _length_said(reading, text, intent)
    _nothing_missing(reading, text, context, intent)
    if any(evidence.unexplained(words.casefold()) for words in reading.other):
        raise Doubt("other", UNCLEAR)
    if intent == SearchIntent() and evidence.unexplained(_without_quotes(reading, text, context)):
        raise Doubt("unexplained", UNCLEAR)  # "Nothing changes" cannot be right if nobody knows what was said.
    return intent


def _question(reading: Reading, message: str, context: IntentContext) -> str:
    """What to ask if the model wants to. Its choice picks a question, and what is certain picks a better one."""
    read = _by_rules(message, context)
    if isinstance(read, (FeedbackIntent, UndoIntent)):  # Perhaps one was meant. The user should know that nothing came of it.
        return NOT_RECORDED if read.kind == "feedback" else NOT_UNDONE
    if isinstance(read, ClarifyIntent) and read.question in (NOT_RECORDED, NOT_UNDONE, TWO_STEPS):
        return read.question
    text = evidence.prepare(evidence.without_waived(message)[0], context.titles)
    if reading.ask != "not_a_request" and not instruction.only_talks(text):
        try:
            check_supported(text)
        except Doubt as doubt:
            return doubt.question
    movies = (reading.channel.to if reading.channel.to != "keep" else context.filters.domain) == "movie"
    return {"channel": WHICH_CHANNEL, "theme": WHICH_GENRE if movies else WHICH_THEME, "length": WHICH_LENGTH, "work": WHICH_WORK,
            "two_steps": TWO_STEPS, "not_a_request": NOT_CHANGED}.get(reading.ask, UNCLEAR)


def _write(reading: Reading, message: str, context: IntentContext) -> FeedbackIntent | UndoIntent:
    """Only what the rules find in the message by themselves, and only if the model has found the same."""
    asked = NOT_UNDONE if reading.kind == "undo" else NOT_RECORDED
    read = _by_rules(message, context)
    if read.kind != reading.kind:
        raise Doubt("write", read.question if isinstance(read, ClarifyIntent) else asked)
    check_write(evidence.prepare(message, context.titles), read)
    if isinstance(read, FeedbackIntent):
        proposed = _feedback(reading, context)
        places = [_place(intent, context.titles) for intent in (read, proposed)]
        if None in places:
            raise Doubt("work", only_so_many(len(context.titles)) if context.titles else NOT_RECORDED)
        if places[0] != places[1]:
            raise Doubt("work", WHICH_WORK)
        if read.action != proposed.action:
            raise Doubt("write", NOT_RECORDED)
    return read


def _place(intent: FeedbackIntent, titles: tuple[str, ...]) -> int | None:
    """Which of the listed works it is, or None if it is none or not certain."""
    if intent.title is not None:
        places = [place for place, title in enumerate(titles) if title == intent.title]
        return places[0] if len(places) == 1 else None
    if intent.ordinal is None:
        return 0 if len(titles) == 1 else None
    place = intent.ordinal - 1 if intent.ordinal > 0 else len(titles) + intent.ordinal
    return place if intent.ordinal and 0 <= place < len(titles) else None


_NOT_AFTER_ALL = re.compile(r"(?:不要|别|先不|不用|不必|不想|无需)(?:再|急着|着急|现在|先)?(?:换|切|改|取消|去掉|解除|放开|调|撤掉)|"
    + en(r"(?:do not|never|no need to) (?:drop|remove|lift|clear|change|switch|set|raise|lower)"))


# "多长都行" has the words of a question and is none. "多长都行吗" is one, by its last word.
_WHATEVER = re.compile(r"(?:多[长短久]|多少集|几集|什么[^,。;!?？]{0,4}?|哪[种类个部]?)(?:都|也)(?:行|可以|好|成|无所谓|没关系|没问题)")


def _is_a_search(message: str, text: str, context: IntentContext) -> None:
    if instruction.only_talks(_WHATEVER.sub("随意", text)) or _NOT_AFTER_ALL.search(text):
        raise Doubt("talk", NOT_CHANGED)
    read = _by_rules(message, context)
    if isinstance(read, (FeedbackIntent, UndoIntent)):  # The model has missed that something was to be recorded.
        raise Doubt("write", NOT_RECORDED if read.kind == "feedback" else NOT_UNDONE)
    if isinstance(read, ClarifyIntent) and read.question == TWO_STEPS:
        raise Doubt("two_steps", TWO_STEPS)
    if instruction.is_about_an_item(text):
        raise Doubt("work", NO_SIMILAR if evidence.unsupported(text) == "work" else NOT_RECORDED)


def _is_possible(text: str) -> None:
    """What the message says for certain, and no filter can do. None of it depends on the model."""
    check_supported(text)
    channels = evidence.channels(text)
    if evidence.is_animated_film(text):
        raise Doubt("channel", ANIMATED_FILM)
    if channels.get("other") == FOR:
        raise Doubt("channel", ONLY_TWO_CHANNELS)
    if channels.get("anime") == channels.get("movie") == FOR:
        raise Doubt("channel", WHICH_CHANNEL)
    if evidence.is_ambiguous(text):
        raise Doubt("ambiguous", UNCLEAR)
    lengths = lengths_in(text)
    if lengths and freed_in(text):
        raise Doubt("conflict", CONFLICT)
    if len(lengths) > 1 or lengths and (lengths[0].value is None or lengths[0].bound in ("min", "about", "range", "each")):
        raise Doubt("length", only_upper_limits("集" if lengths[0].unit == "max_episodes" else "分钟"))
    if is_vague_length(text):
        raise Doubt("length", WHICH_LENGTH)


def _said(words: str, text: str, context: IntentContext) -> str:
    """The quoted words in the spelling of `text`. A title is a placeholder in both, so nothing in it can be quoted."""
    quote = evidence.prepare(words, context.titles)
    if not re.search(r"\w", quote.replace(evidence.TITLE, "")) or quote not in text:
        raise Doubt("evidence", UNCLEAR)
    return quote


def _bears(quote: str, about: re.Pattern[str] | None = None) -> bool:
    """Whether words that nobody here knows may mean what the model says. "再来几部" is known, and means nothing of the kind."""
    return bool(evidence.unexplained(quote) or about and about.search(quote))


_ALLOWS = re.compile(r"排除|屏蔽|过滤|避开|忌|限制|禁|"
    + en(r"exclu(?:de|des|ded|ding|sions?)|avoid(?:ing)?|bann?(?:ed)?|block(?:ed|ing)?|filter(?:ed|ing)?|left out|leave out|leaving out"))
_ABOUT_THEMES = re.compile(r"类型?|主题|题材|风格|排除|什么都|啥都|都[行可能要]|随便|不限|" + en("genres?|themes?|kinds?|types?|anything|everything|any|all|exclusions?"))
_ABOUT_LENGTH = re.compile(r"上限|限|长|时间|多久|集数|几集|" + en("limits?|caps?|capped|length|long|longer|runtime|duration|time|episodes?|minutes?"))
_UP_TO = re.compile(r"上限|限|封顶|顶|" + en("limits?|limited|caps?|capped|max|maximum|most"))


def _themes_said(reading: Reading, text: str, context: IntentContext) -> None:
    """Each theme needs words that may well mean it, and with the right sign."""
    for change, out in ((reading.themes, False), (reading.avoid, True)):
        for named in change.names:
            if change.op == "clear":
                if not _bears(_said(named.said, text, context), _ABOUT_THEMES):
                    raise Doubt("evidence", UNCLEAR)
                continue
            quote = evidence.prepare(named.said, context.titles)
            words = evidence.quoted(text, quote)  # The name of a theme will do for words that mean it for certain.
            if words.side is None:
                raise Doubt("evidence", UNCLEAR)
            if words.beside_the_point or named.theme == "剧情" and not words.means:
                raise Doubt("theme", UNCLEAR)
            if named.theme not in words.means if words.means else not _bears(quote):
                raise Doubt("theme", UNCLEAR)
            refused, freeing = words.side == AGAINST, bool(_ALLOWS.search(_sentence(text, quote)))
            wrong = {
                (False, "replace"): refused, (False, "add"): refused, (False, "remove"): words.side == FOR,
                (True, "replace"): words.side == FOR, (True, "add"): words.side == FOR or freeing and _lifts(text, quote),
                (True, "remove"): refused and not freeing,  # "不要恐怖" and "取消对恐怖的排除" are opposites.
            }[out, change.op]
            if wrong:
                raise Doubt("theme", UNCLEAR)
    if reading.themes.op == "replace" and context.filters.themes and evidence.adds_theme(text) and \
            not {*context.filters.themes} & {named.theme for named in reading.themes.names}:
        raise Doubt("theme", UNCLEAR)  # "再加点喜剧" does not end what there was.
    if reading.themes.op == "add" and context.filters.themes and not evidence.adds_theme(text) and \
            not evidence.unexplained(_without_quotes(reading, text, context)):
        raise Doubt("theme", UNCLEAR)  # And "来点喜剧" does, unless some unknown word says otherwise.


_LIFTS = re.compile(r"取消|解除|不用|不必|不再|无需|去掉|撤|移除|放开|" + en("remove|drop|clear|lift|stop|no longer|undo|do not"))


def _lifts(text: str, quote: str) -> bool:
    return bool(_LIFTS.search(_sentence(text, quote)))


def _sentence(text: str, quote: str) -> str:
    start = text.find(quote)
    return "".join(s[0] for s in evidence.SEGMENT.finditer(text) if s.end() > start and s.start() < start + len(quote))


def _channel_said(reading: Reading, text: str, context: IntentContext) -> None:
    named, to = evidence.channels(text), reading.channel.to
    asked = [name for name, side in named.items() if side == FOR]
    if to == "keep":
        if asked and context.filters.domain not in asked or named.get(context.filters.domain) == AGAINST:
            raise Doubt("channel", WHICH_CHANNEL)
        return
    quote = _said(reading.channel.said, text, context)
    fits = to in evidence.channels(quote) or to == "movie" and evidence.may_mean_films(quote) or not evidence.channels(quote) and _bears(quote)
    if not fits or asked and to not in asked or named.get(to) == AGAINST:
        raise Doubt("channel", WHICH_CHANNEL)


def _length_said(reading: Reading, text: str, intent: SearchIntent) -> SearchIntent:
    """The number is read here as well, and both have to agree on it. The limit is worked out here."""
    lengths, length = lengths_in(text), reading.length
    if (length.op in ("at_most", "less_than")) != bool(lengths) or freed_in(text) and length.op != "clear":
        raise Doubt("length", UNCLEAR)
    if length.op == "keep":
        return intent
    quote = evidence.prepare(length.said, ())
    if not quote or quote not in text or length.op == "clear" and not (freed_in(quote) or _bears(quote, _ABOUT_LENGTH)):
        raise Doubt("evidence", UNCLEAR)
    if length.op == "clear":
        return intent
    [said] = lengths  # _is_possible has seen to that.
    if getattr(intent, said.unit) is None or length.number * (60 if length.unit == "hours" else 1) != said.value:
        raise Doubt("length", UNCLEAR)
    if said.limit is None and not _UP_TO.search(_sentence(text, quote)) and not evidence.unexplained(quote):
        raise Doubt("length", UNCLEAR)  # "90分钟的电影" sets no upper limit. "片长上限改成90分钟" does, and the model has seen that.
    return intent if said.limit is None else intent.model_copy(update={said.unit: said.limit})


def _nothing_missing(reading: Reading, text: str, context: IntentContext, intent: SearchIntent) -> None:
    """Every theme that the message names in so many words has to be somewhere in the reading, on the right side."""
    themes = {*(context.filters.themes if intent.themes is None else intent.themes)}
    avoided = {*(context.avoided if intent.avoid is None else intent.avoid)}
    wants = {n.theme for n in reading.themes.names} if reading.themes.op in ("replace", "add") else set()
    named = {n.theme for change in (reading.themes, reading.avoid) for n in change.names}
    for mention in evidence.themes(text):
        if mention.side == AGAINST:
            fine = mention.means & (named | avoided) and not mention.means & wants
        else:
            fine = mention.means & (named | themes)
        if not fine:
            raise Doubt("theme", UNCLEAR)
    if evidence.any_theme(text) and reading.themes.op != "clear" and reading.avoid.op != "clear":
        raise Doubt("theme", UNCLEAR)


_THE_REST = re.compile(en(r"(?:keep |leave )?(?:the rest|(?:every|any)thing else|all else|the others?)"
                          r"(?: (?:stays?|remains?))?(?: (?:as (?:it )?(?:is|was)|as they are|the same|unchanged))?"))


def _without_quotes(reading: Reading, text: str, context: IntentContext) -> str:
    for words in (reading.channel.said, reading.length.said, *(n.said for change in (reading.themes, reading.avoid) for n in change.names)):
        if quote := evidence.prepare(words, context.titles):
            text = text.replace(quote, " ")
    return _THE_REST.sub(" ", text)
