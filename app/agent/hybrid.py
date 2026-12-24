"""Rules first, then the local model for searches that they do not fully understand. PRISM_INTENT_MODE=hybrid

1. The rules decide on feedback and undo alone. The model never gets to see those messages.
2. What only talks about an instruction, and what nothing can search for, is answered with a question.
3. A search that the rules understand to the last word is carried out at once.
4. Everything else that looks for something goes to the model. Its proposal counts only if it agrees with what
   the message says for certain (see evidence.py). If it does not, or if there is no answer in time, the user is
   asked, and nothing changes. An incomplete reading by the rules is never used as a replacement.
"""
from __future__ import annotations

from dataclasses import dataclass
from time import perf_counter
from typing import Protocol

from app import telemetry
from app.agent import evidence, genres, instruction
from app.agent.doubt import is_doubtful_write
from app.agent.evidence import AGAINST, FOR
from app.agent.intents import ClarifyIntent, FeedbackIntent, IntentContext, SearchIntent, UndoIntent
from app.agent.lengths import freed as freed_in
from app.agent.lengths import is_vague_length
from app.agent.lengths import lengths as lengths_in
from app.agent.lexicon import THEMES
from app.agent.local_model import LONGEST_MESSAGE, Named, Proposal, Unavailable
from app.agent.rules import (
    ANIMATED_FILM,
    NO_AVOIDING,
    NOT_CHANGED,
    NOT_RECORDED,
    NOT_UNDONE,
    ONLY_TWO_CHANNELS,
    TWO_STEPS,
    WHICH_CHANNEL,
    WHICH_GENRE,
    WHICH_THEME,
    WHICH_TO_AVOID,
    RuleIntentParser,
    leftovers,
    only_upper_limits,
)
from app.schemas import LIMIT_FIELD

_CAN_DO = "可以按频道、主题和长度找，比如“科幻电影，120分钟以内”。"
UNCLEAR = f"这句话我没有完全听懂，所以没有改动推荐条件。{_CAN_DO}"
CONFLICT = "这几个条件互相矛盾，所以没有改动推荐条件。请只说想要的那一种，比如“科幻电影，120分钟以内”。"
NO_SUCH_LIMIT = "现在的推荐本来就没有这项限制，不用取消。要放宽的话，可以说“不限主题”或“不限长度”。"
WHICH_LENGTH = "多长算合适？请说一个上限，比如“12集以内”或“90分钟以内”。这次没有改动推荐条件。"
WRONG_LENGTH = "动漫按集数筛选，电影按片长筛选。可以说“12集以内的动漫”或“120分钟以内的电影”。这次没有改动推荐条件。"
NO_SIMILAR = f"目前还不能按某一部作品查找，也不能找与它相似的。这次没有改动推荐条件。{_CAN_DO}"
_CANNOT_FILTER = {
    "year": "上映年份", "rating": "评分", "place": "国家或地区", "language": "语言、配音或字幕", "people": "导演或演员", "award": "奖项",
    "popularity": "热度", "source": "改编来源", "audience": "适合的年龄", "platform": "播放平台、价格或画质", "status": "是否完结",
}


def cannot_filter(kind: str) -> str:
    if kind == "work":
        return NO_SIMILAR
    return f"目前还不能按{_CANNOT_FILTER[kind]}筛选，所以没有改动推荐条件。{_CAN_DO}"


Intent = SearchIntent | FeedbackIntent | UndoIntent | ClarifyIntent


class Model(Protocol):
    def propose(self, message: str) -> Proposal: ...


@dataclass(frozen=True)
class Decision:
    """An intent, who came to it and why. Route and reason are from fixed sets, so they may be logged."""

    intent: Intent
    route: str  # rules, guard, model, rejected (by the checks, or the model asks), fallback (no answer).
    reason: str
    model_ms: float | None = None


class _Doubt(Exception):
    """Raised by any check to stop and ask."""

    def __init__(self, reason: str, question: str) -> None:
        super().__init__(reason)
        self.reason, self.question = reason, question


class HybridIntentParser:
    def __init__(self, model: Model) -> None:
        self._rules = RuleIntentParser()
        self._model = model

    def parse(self, message: str, context: IntentContext) -> Intent:
        start = perf_counter()
        decision = self.decide(message, context)
        telemetry.intent(decision.route, decision.reason, decision.intent.kind, telemetry.milliseconds(start), decision.model_ms)
        return decision.intent

    def decide(self, message: str, context: IntentContext) -> Decision:
        message, waived = evidence.without_waived(message)
        text = evidence.prepare(message, context.titles)
        proposed = self._rules.read(message, context)
        try:
            if isinstance(proposed, (FeedbackIntent, UndoIntent)):
                _check_write(text, proposed)
                return Decision(proposed, "rules", "write")
            asked = proposed.question if isinstance(proposed, ClarifyIntent) else None
            if len(text) > LONGEST_MESSAGE:
                raise _Doubt("too_long", asked or UNCLEAR)
            talk = instruction.only_talks(text)
            if instruction.is_about_an_item(text):
                similar = evidence.unsupported(text) == "work" and not talk
                raise _Doubt("item", NO_SIMILAR if similar else asked or NOT_RECORDED)
            if talk:
                raise _Doubt("talk", asked or NOT_CHANGED)
            if waived and not any(c.isalnum() for c in text):
                raise _Doubt("waived", NO_SUCH_LIMIT)
            _check_possible(text)
            understood = not leftovers(message, context)
            if understood and not asked:
                _check_search(proposed, text, context)
                return Decision(proposed, "rules", "complete")
            if not instruction.asks_to_watch(text):
                raise _Doubt("no_wish", asked or UNCLEAR)
            plain = _plain(text, context)
            # The rules know more ways to say no in Chinese, such as "不搞笑的不要". If they ask about one, so be it.
            if plain and not (asked and any(not name.said.isascii() for name in plain.avoid)):
                return Decision(_accept(plain, text, context), "rules", "plain")
            if understood:
                return Decision(proposed, "rules", "question")
        except _Doubt as doubt:
            return Decision(ClarifyIntent(question=doubt.question), "guard", doubt.reason)
        return self._ask_model(text, context)

    def _ask_model(self, text: str, context: IntentContext) -> Decision:
        start = perf_counter()
        try:
            proposal = self._model.propose(evidence.for_model(text))
        except Unavailable as problem:
            return Decision(ClarifyIntent(question=UNCLEAR), "fallback", str(problem), telemetry.milliseconds(start))
        spent = telemetry.milliseconds(start)
        try:
            intent = _accept(proposal, text, context)
        except _Doubt as doubt:
            return Decision(ClarifyIntent(question=doubt.question), "rejected", doubt.reason, spent)
        return Decision(intent, "model", "accepted", spent)


def _plain(text: str, context: IntentContext) -> Proposal | None:
    """A search such as "switch to anime" or "comedy films under 90 minutes", of which every word is certain."""
    channels, themes, lengths = evidence.channels(text), evidence.themes(text), lengths_in(text)
    sides = {*channels.values(), *(mention.side for mention in themes)}
    if evidence.EITHER in sides or evidence.unexplained(text):
        return None
    asked = [name for name, side in channels.items() if side == FOR]
    known = {*(evidence.ALL_THEMES if (asked or [context.filters.domain])[0] == "movie" else THEMES)}
    if any(len(mention.means & known) != 1 for mention in themes):
        return None  # "Mystery" may be 悬疑 or 推理.
    named = {side: [Named(theme=min(m.means & known), said=m.said) for m in themes if m.side == side] for side in (FOR, AGAINST)}
    amount = {"number": lengths[0].value, "unit": "episodes" if lengths[0].unit == "max_episodes" else "minutes"} if lengths else {"number": None, "unit": None}
    return Proposal(domain=asked[0] if asked else "not_mentioned", want=named[FOR][:6], avoid=named[AGAINST][:6], other=[], kind="search",
                    length="at_most" if lengths else "remove_limit" if freed_in(text) else "not_mentioned", **amount)


def _check_write(text: str, intent: FeedbackIntent | UndoIntent) -> None:
    """The rules leave out clauses that they do not know. Next to a write, those have to be harmless."""
    if is_doubtful_write(text):
        raise _Doubt("talk", NOT_UNDONE if isinstance(intent, UndoIntent) else NOT_RECORDED)
    if instruction.wants_more_than_feedback(text):
        raise _Doubt("two_steps", TWO_STEPS)


def _check_possible(text: str) -> None:
    """Refuses what nobody has to interpret to know that it cannot be done."""
    if kind := evidence.unsupported(text):
        raise _Doubt(kind, cannot_filter(kind))
    if evidence.is_animated_film(text):
        raise _Doubt("channel", ANIMATED_FILM)
    if evidence.is_ambiguous(text):
        raise _Doubt("ambiguous", UNCLEAR)
    channels = evidence.channels(text)
    if channels.get("other", AGAINST) != AGAINST:
        raise _Doubt("channel", ONLY_TWO_CHANNELS)
    if channels.get("anime") == channels.get("movie") == FOR:
        raise _Doubt("channel", WHICH_CHANNEL)
    lengths, freed = lengths_in(text), freed_in(text)
    if lengths and freed:
        raise _Doubt("conflict", CONFLICT)
    if len(lengths) > 1 or lengths and lengths[0].limit is None:
        raise _Doubt("length", only_upper_limits("集" if lengths[0].unit == "max_episodes" else "分钟"))
    if is_vague_length(text):
        raise _Doubt("length", WHICH_LENGTH)
    themes = evidence.themes(text)
    wanted = [m.means for m in themes if m.side == FOR]
    if wanted and evidence.any_theme(text) or any(len(m.means) == 1 and m.means in wanted for m in themes if m.side == AGAINST):
        raise _Doubt("conflict", CONFLICT)


def _check_search(intent: SearchIntent, text: str, context: IntentContext) -> None:
    """What a finished search has to agree with, whoever proposed it."""
    target = intent.domain or context.filters.domain
    limits = {name: value for name in LIMIT_FIELD.values() if (value := getattr(intent, name)) is not None}
    if limits != {length.unit: length.limit for length in lengths_in(text)}:
        raise _Doubt("length", UNCLEAR)
    if set(limits) - {LIMIT_FIELD[target]} or intent.drop_limit not in (None, LIMIT_FIELD[target]) and not intent.domain:
        raise _Doubt("length", WRONG_LENGTH)
    channels = evidence.channels(text)
    possible = {name for name, side in channels.items() if side != AGAINST}
    if channels.get(target) == AGAINST or possible and target not in possible:
        raise _Doubt("channel", WHICH_CHANNEL)


def _accept(proposal: Proposal, text: str, context: IntentContext) -> SearchIntent:
    """The proposal as an intent, if every part of it is in the message and no part of the message is missing."""
    if proposal.kind != "search":
        raise _Doubt("asked", UNCLEAR)
    if any(evidence.unexplained(words.casefold()) for words in proposal.other):
        raise _Doubt("other", UNCLEAR)
    if proposal.domain == "other":
        raise _Doubt("channel", ONLY_TWO_CHANNELS)
    current = context.filters
    domain = None if proposal.domain == "not_mentioned" else proposal.domain
    asked = [name for name, side in evidence.channels(text).items() if side == FOR]
    if domain is None and len(asked) == 1:
        [domain] = asked  # The model overlooked it, but there is no doubt about it.
    if domain not in (None, current.domain) and domain not in evidence.channels(text) \
            and not (domain == "movie" and evidence.may_mean_films(text)):
        raise _Doubt("channel", UNCLEAR)
    target = domain or current.domain
    themes, avoid = _themes(proposal, text, context, target)
    intent = SearchIntent(domain=domain, themes=themes, avoid=avoid, **_length(proposal, text, target))
    _check_search(intent, text, context)
    if not (proposal.want or proposal.avoid) and evidence.unexplained(text):
        raise _Doubt("unexplained", UNCLEAR)  # "Something with robots", and the model has not said what it takes that for.
    if intent == SearchIntent() and not (evidence.keeps_theme(text) or evidence.browses(text)):
        raise _Doubt("empty", UNCLEAR)
    return intent


def _themes(proposal: Proposal, text: str, context: IntentContext, target: str
            ) -> tuple[tuple[str, ...] | None, tuple[str, ...] | None]:
    """The complete lists of wanted and of avoided themes, each None if it stays as it is.

    The model says which themes the words mean. Whether they join or replace the present ones is decided here.
    """
    which = WHICH_GENRE if target == "movie" else WHICH_THEME
    known = {*(evidence.ALL_THEMES if target == "movie" else THEMES)}
    wanted, refused = _sides(proposal, text)
    # "High school" listed as some other demand is a theme all the same.
    elsewhere = [m for words in proposal.other for m in evidence.themes(words.casefold()) if len(m.means & known) == 1]
    wanted += tuple(theme for m in evidence.themes(text) if m.side == FOR for theme in m.means & known
                    if m.means in [e.means for e in elsewhere] and theme not in wanted)
    if {*wanted} & {*refused}:
        raise _Doubt("conflict", CONFLICT)
    if not {*wanted, *refused} <= known:
        raise _Doubt("theme", which)

    current = context.filters.themes
    adds = evidence.adds_theme(text) or evidence.keeps_theme(text)
    staying = {*current} if adds or not wanted else set()
    for mention in evidence.themes(text):
        if not mention.means & known:
            raise _Doubt("theme", which)
        if mention.side == AGAINST:
            fine = mention.means & {*refused} and not mention.means & {*wanted}
        else:
            fine = mention.means & ({*wanted} | staying | (set() if mention.side == FOR else {*refused}))
        if not fine:
            raise _Doubt("theme", UNCLEAR)

    themes: tuple[str, ...] | None = None
    if evidence.any_theme(text):
        if wanted:
            raise _Doubt("conflict", CONFLICT)
        themes = ()
    elif wanted:
        themes = tuple(dict.fromkeys(current + wanted)) if adds else wanted
    if refused:
        if not {*refused} <= {*current} | ({*genres.MOVIE_GENRES} if target == "movie" else set()):
            raise _Doubt("theme", WHICH_TO_AVOID if target == "movie" else NO_AVOIDING)
        kept = current if themes is None else themes
        themes = tuple(t for t in kept if t not in refused) if {*refused} & {*kept} else themes
    if target != "movie":
        return themes, None
    everything = themes == () and not current and bool(context.avoided) and not refused
    before = () if everything else context.avoided
    avoid = tuple(g for g in genres.MOVIE_GENRES if g in refused or g in before and g not in wanted)
    return themes, avoid if refused or avoid != context.avoided else None


def _sides(proposal: Proposal, text: str) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """The wanted and the refused themes, each one with words of the message that may well mean it."""
    wanted: list[str] = []
    refused: list[str] = []
    for named, proposed in ((proposal.want, FOR), (proposal.avoid, AGAINST)):
        for name in named:
            words = evidence.quoted(text, name.said)
            if words.beside_the_point:
                continue  # "Sick of anime" refuses no theme, and channels are checked on their own.
            # "Plot twists" and "剧情好的" are about the plot, so 剧情 has to be named as a genre.
            vague = name.theme == "剧情" and not words.means
            if words.side is None or vague or words.means and name.theme not in words.means or proposed == AGAINST and words.side == FOR:
                raise _Doubt("theme", UNCLEAR)
            # A small model tends to list "别恐怖" as a wish. Where the words leave no doubt, they decide.
            (refused if AGAINST in (words.side, proposed) else wanted).append(name.theme)
    return tuple(dict.fromkeys(wanted)), tuple(dict.fromkeys(refused))


def _length(proposal: Proposal, text: str, target: str) -> dict[str, int | str]:
    """The limit in whole units. The sums are done here. The model has to have read the same number, give or take
    a minute."""
    lengths, freed = lengths_in(text), freed_in(text)
    if (proposal.length == "remove_limit") != bool(freed):
        raise _Doubt("length", UNCLEAR)
    if freed:
        return {"drop_limit": min(freed - {None, LIMIT_FIELD[target]}, default=LIMIT_FIELD[target])}
    if not lengths:
        if proposal.length == "vague":
            raise _Doubt("length", WHICH_LENGTH)
        if proposal.length != "not_mentioned" or proposal.number is not None:
            raise _Doubt("length", UNCLEAR)
        return {}
    [length] = lengths  # _check_possible has seen to that, and to its being an upper limit.
    unit = "max_episodes" if proposal.unit == "episodes" else "max_minutes"
    number = proposal.number or 0
    # "One hour forty" comes back as 1.67 hours or as 1.4.
    values = (number * 60, int(number) * 60 + number % 1 * 100) if proposal.unit == "hours" else (number,)
    if proposal.length not in ("at_most", "less_than") or unit != length.unit or all(abs(value - length.value) > 1 for value in values):
        raise _Doubt("length", UNCLEAR)
    return {length.unit: length.limit}
