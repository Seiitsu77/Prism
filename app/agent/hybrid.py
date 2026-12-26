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
from app.agent.checks import Doubt, check_possible, check_search, check_theme_count, check_write
from app.agent.evidence import AGAINST, FOR
from app.agent.filter_edits import canonical_edit
from app.agent.intents import ClarifyIntent, FeedbackIntent, IntentContext, SearchIntent, UndoIntent
from app.agent.lengths import freed as freed_in
from app.agent.lengths import lengths as lengths_in
from app.agent.lexicon import THEMES
from app.agent.local_model import LONGEST_MESSAGE, Named, Proposal, Unavailable
from app.agent.questions import (
    CONFLICT,
    NOT_CHANGED,
    NOT_RECORDED,
    NO_AVOIDING,
    NO_SIMILAR,
    NO_SUCH_LIMIT,
    ONLY_TWO_CHANNELS,
    TOO_MANY_THEMES,
    TWO_STEPS,
    UNCLEAR,
    WHICH_GENRE,
    WHICH_LENGTH,
    WHICH_THEME,
    WHICH_TO_AVOID,
)
from app.agent.rules import RuleIntentParser, leftovers
from app.schemas import LIMIT_FIELD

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
        message, waived = evidence.without_waived(canonical_edit(message, context))
        text = evidence.prepare(message, context.titles)
        proposed = self._rules.read(message, context)
        try:
            if isinstance(proposed, (FeedbackIntent, UndoIntent)):
                check_write(text, proposed)
                return Decision(proposed, "rules", "write")
            asked = proposed.question if isinstance(proposed, ClarifyIntent) else None
            if asked == TOO_MANY_THEMES:
                return Decision(proposed, "rules", "question")
            if len(text) > LONGEST_MESSAGE:
                raise Doubt("too_long", asked or UNCLEAR)
            talk = instruction.only_talks(text)
            if asked == TWO_STEPS and not talk:
                raise Doubt("two_steps", TWO_STEPS)
            if instruction.is_about_an_item(text):
                similar = evidence.unsupported(text) == "work" and not talk
                raise Doubt("item", NO_SIMILAR if similar else asked or NOT_RECORDED)
            if talk:
                raise Doubt("talk", asked or NOT_CHANGED)
            if waived and not any(c.isalnum() for c in text):
                raise Doubt("waived", NO_SUCH_LIMIT)
            check_possible(text)
            understood = not leftovers(message, context)
            if understood and not asked:
                check_search(proposed, text, context)
                return Decision(proposed, "rules", "complete")
            if not instruction.asks_to_watch(text):
                raise Doubt("no_wish", asked or UNCLEAR)
            plain = _plain(text, context)
            # The rules know more ways to say no in Chinese, such as "不搞笑的不要". If they ask about one, so be it.
            if plain and not (asked and any(not name.said.isascii() for name in plain.avoid)):
                return Decision(_accept(plain, text, context), "rules", "plain")
            if understood:
                return Decision(proposed, "rules", "question")
        except Doubt as doubt:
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
        except Doubt as doubt:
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


def _accept(proposal: Proposal, text: str, context: IntentContext) -> SearchIntent:
    """The proposal as an intent, if every part of it is in the message and no part of the message is missing."""
    if proposal.kind != "search":
        raise Doubt("asked", UNCLEAR)
    if any(evidence.unexplained(words.casefold()) for words in proposal.other):
        raise Doubt("other", UNCLEAR)
    if proposal.domain == "other":
        raise Doubt("channel", ONLY_TWO_CHANNELS)
    current = context.filters
    domain = None if proposal.domain == "not_mentioned" else proposal.domain
    asked = [name for name, side in evidence.channels(text).items() if side == FOR]
    if domain is None and len(asked) == 1:
        [domain] = asked  # The model overlooked it, but there is no doubt about it.
    if domain not in (None, current.domain) and domain not in evidence.channels(text) \
            and not (domain == "movie" and evidence.may_mean_films(text)):
        raise Doubt("channel", UNCLEAR)
    target = domain or current.domain
    themes, avoid = _themes(proposal, text, context, target)
    check_theme_count(themes)
    intent = SearchIntent(domain=domain, themes=themes, avoid=avoid, **_length(proposal, text, target))
    check_search(intent, text, context)
    if not (proposal.want or proposal.avoid) and evidence.unexplained(text):
        raise Doubt("unexplained", UNCLEAR)  # "Something with robots", and the model has not said what it takes that for.
    if intent == SearchIntent() and not (evidence.keeps_theme(text) or evidence.browses(text)):
        raise Doubt("empty", UNCLEAR)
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
        raise Doubt("conflict", CONFLICT)
    if not {*wanted, *refused} <= known:
        raise Doubt("theme", which)

    current = context.filters.themes
    adds = evidence.adds_theme(text) or evidence.keeps_theme(text)
    staying = {*current} if adds or not wanted else set()
    for mention in evidence.themes(text):
        if not mention.means & known:
            raise Doubt("theme", which)
        if mention.side == AGAINST:
            fine = mention.means & {*refused} and not mention.means & {*wanted}
        else:
            fine = mention.means & ({*wanted} | staying | (set() if mention.side == FOR else {*refused}))
        if not fine:
            raise Doubt("theme", UNCLEAR)

    themes: tuple[str, ...] | None = None
    if evidence.any_theme(text):
        if wanted:
            raise Doubt("conflict", CONFLICT)
        themes = ()
    elif wanted:
        themes = tuple(dict.fromkeys(current + wanted)) if adds else wanted
    if refused:
        if not {*refused} <= {*current} | ({*genres.MOVIE_GENRES} if target == "movie" else set()):
            raise Doubt("theme", WHICH_TO_AVOID if target == "movie" else NO_AVOIDING)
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
                raise Doubt("theme", UNCLEAR)
            # A small model tends to list "别恐怖" as a wish. Where the words leave no doubt, they decide.
            (refused if AGAINST in (words.side, proposed) else wanted).append(name.theme)
    return tuple(dict.fromkeys(wanted)), tuple(dict.fromkeys(refused))


def _length(proposal: Proposal, text: str, target: str) -> dict[str, int | str]:
    """The limit in whole units. The sums are done here. The model has to have read the same number, give or take
    a minute."""
    lengths, freed = lengths_in(text), freed_in(text)
    if (proposal.length == "remove_limit") != bool(freed):
        raise Doubt("length", UNCLEAR)
    if freed:
        return {"drop_limit": min(freed - {None, LIMIT_FIELD[target]}, default=LIMIT_FIELD[target])}
    if not lengths:
        if proposal.length == "vague":
            raise Doubt("length", WHICH_LENGTH)
        if proposal.length != "not_mentioned" or proposal.number is not None:
            raise Doubt("length", UNCLEAR)
        return {}
    [length] = lengths  # check_possible has seen to that, and to its being an upper limit.
    unit = "max_episodes" if proposal.unit == "episodes" else "max_minutes"
    number = proposal.number or 0
    # "One hour forty" comes back as 1.67 hours or as 1.4.
    values = (number * 60, int(number) * 60 + number % 1 * 100) if proposal.unit == "hours" else (number,)
    if proposal.length not in ("at_most", "less_than") or unit != length.unit or all(abs(value - length.value) > 1 for value in values):
        raise Doubt("length", UNCLEAR)
    return {length.unit: length.limit}
