"""One conversation turn: parse, validate, resolve references, pick a tool, phrase the result.

A turn either proposes a change, or it answers and leaves the list, the conditions and the feedback alone. What the
answer was about is remembered for the next message (memory.py), and that is all that an answer leaves behind.
"""
from __future__ import annotations

import logging
from collections.abc import Callable, Collection, Iterable, Sequence
from dataclasses import dataclass, field, replace
from typing import Any, Protocol

from app import knowledge, telemetry
from app.agent import offers, prompts, replies, report, voice
from app.agent.asking import language
from app.agent.evidence import ALL_THEMES
from app.agent.intents import (
    AnyIntent,
    ClarifyIntent,
    CompareIntent,
    ConfirmIntent,
    DetailsIntent,
    ExplainIntent,
    FeedbackIntent,
    IntentContext,
    IntentParser,
    KnowledgeIntent,
    LookupIntent,
    SearchIntent,
    TalkIntent,
    Titles,
    UndoIntent,
    WorkRef,
    intent_adapter,
)
from app.agent.lexicon import THEMES
from app.agent.memory import MISSING, Memory
from app.agent.questions import NO_SIMILAR
from app.agent.tools import Shortage, Toolbox, ToolContext
from app.errors import Ended, ItemUnavailable, ModelUnavailable, StorageUnavailable
from app.knowledge import MOST, Facts
from app.library import Work
from app.schemas import LIMIT_FIELD, AnimeFilters, Item, Locale, MovieFilters, make_filters
from app.session import Proposal, Reference, SessionState, Snapshot

logger = logging.getLogger("prism.agent")

AnyFilters = AnimeFilters | MovieFilters


@dataclass(frozen=True)
class Turn:
    reply: str
    proposal: Proposal | None = None  # None means an answer or a question: nothing may be written.
    memory: Memory = Memory()  # What the next message may refer to. A proposal ends it.
    search: tuple[int, int, str] | None = None  # Where in the message a title to search for stands, and its channel.
    trace: dict[str, Any] = field(default_factory=dict)  # Names from fixed sets only.
    # Every work that the reply goes by, also if it does not name it. If one of them may not be shown any more, nobody
    # gets the reply again: app/past.py.
    about: tuple[Reference, ...] = ()


class Composer(Protocol):
    """Words answers. Each returns None if it could not, or if what came out of it does not hold up."""

    def compose(self, facts: Facts, lang: str) -> str | None: ...

    def advice(self, work: Work, liked: Work | None, lang: str) -> str | None: ...

    def chat(self, message: str, lang: str) -> str | None: ...


class Clearance(Protocol):
    """app/catalog/clearance.py. As of now, and it raises Ended if one of them may not even be shown any more."""

    def __call__(self, references: Iterable[Reference], provider: str, model: str) -> Collection[Reference]: ...


class _Clarify(Exception):
    """A question back. `works` are the ones that it offers to choose from."""

    def __init__(self, question: str, works: Sequence[tuple[str, str]] = ()) -> None:
        super().__init__(question)
        self.works = tuple(works)


class _NoSuchTitle(Exception):
    """A title that is neither on the list nor in the catalogue."""


@dataclass(frozen=True)
class _Turn:
    """What everything that happens in one turn goes by."""

    context: ToolContext
    seen: Snapshot | None
    memory: Memory
    lang: str
    seed: str
    # What has been looked at so far, with its title where that is known. See Turn.
    about: dict[Reference, str | None] = field(default_factory=dict)

    @property
    def items(self) -> tuple[Item, ...]:
        return self.seen.items if self.seen else ()

    def used(self, works: Iterable[Work | Reference]) -> None:
        for one in works:
            if isinstance(one, Reference):
                self.about.setdefault(one)
            else:
                self.about[one.reference] = one.title

    def listed(self, found: Proposal) -> None:
        """A new list that the reply presents."""
        self.about.update({Reference(item.item_key, found.origin): item.title for item in found.items})

    def on_the_page(self) -> dict[Reference, str]:
        """What the session already had, with the titles."""
        state, works = self.context.state, dict(self.memory.works)
        return {**{Reference(item.item_key, seen.origin): item.title for seen in (self.seen, state.current) if seen for item in seen.items},
                **{one: works[one.item_key] for one in self.memory.rests_on if one.item_key in works},
                **{Reference(event.item_key, event.origin): event.title for event in state.active if event.origin and event.title}}

    def named_in(self, reply: str) -> list[Reference]:
        """What of it a reply names, wherever the words come from. Where the reply has the name of something that it goes
        by anyway, it means that and nothing else with the same name, or with a part of it."""
        meant = sorted({title for title in self.about.values() if title}, key=len, reverse=True)

        def names(title: str) -> bool:
            rest = reply
            for other in meant:
                rest = rest.replace(other, "\n") if title in other else rest
            return title in rest
        return [one for one, title in self.on_the_page().items() if names(title)]

    def resting(self, memory: Memory) -> Memory:
        """The memory for the next message, with where each work in it has come from."""
        before = {one.item_key: one for one in self.memory.rests_on} if self.memory.works else {}
        now = {one.item_key: one for one in (*self.on_the_page(), *self.about)}
        rests_on = [before[work[0]] if work in self.memory.works and work[0] in before else now.get(work[0]) for work in memory.works]
        return replace(memory, rests_on=tuple(one for one in rests_on if one))


class Agent:
    def __init__(self, parser: IntentParser, toolbox: Toolbox, new_id: Callable[[str], str], *,
                 composer: Composer | None = None, takes_english: bool = True, clearance: Clearance | None = None) -> None:
        """With a `composer`, a model may word answers that change nothing. Changes are always reported by templates.
        `takes_english` is whether the parser reads instructions in English. `clearance` says which works of the catalogue
        a model may be told the titles of. It is None if there is no catalogue but the one of the application."""
        self._parser = parser
        self._toolbox = toolbox
        self._new_id = new_id
        self._composer = composer
        self._takes_english = takes_english
        self._clearance = clearance

    def respond(self, state: SessionState, message: str, domain: str, seen: Snapshot | None,
                locale: Locale | None = None, seed: str = "") -> Turn:
        """`domain` is the page the user is on and `seen` the snapshot they were looking at."""
        with telemetry.conversation():
            filters = switch_domain(state.current.filters, domain)
            memory = Memory.of(state.offer)
            known = (*(item.title for item in seen.items), *memory.titles) if seen else memory.titles
            now = _Turn(ToolContext(state, filters, locale or state.locale), seen, memory, language(message, known), seed)
            try:
                turn = self._respond(now, message)
            except _Clarify as question:
                memory = Memory(works=question.works) if question.works else now.memory.asking(None)
                turn = Turn(voice.question(str(question), now.lang, self._takes_english), memory=memory, trace={"tool": "ask_user"})
            trace = {"tool": None, "source": "template", "scope": [], **turn.trace, "route": telemetry.route()}
            now.used(now.named_in(turn.reply))
            return Turn(turn.reply, turn.proposal, now.resting(turn.memory), turn.search, trace, tuple(now.about))

    def _respond(self, now: _Turn, message: str) -> Turn:
        state, filters, items, memory = now.context.state, now.context.filters, now.items, now.memory
        accepted = offers.answer(message, memory.offer) if memory.offer else None
        if accepted:
            now.used(memory.rests_on)  # The offer may say what one of them is like.
        if accepted is False:
            return Turn(voice.question(offers.LEFT_AS_IT_IS, now.lang), memory=memory.asking(None), trace={"tool": "chat"})
        if isinstance(accepted, offers.ConfirmFeedback):
            return self._confirmed(now, accepted)
        if isinstance(accepted, offers.ConfirmUndo):
            if not state.active or state.active[-1].event_id != accepted.target_event_id:
                raise _Clarify("还没有可以撤销的反馈。")
            return self._undo(now, UndoIntent())
        if accepted is None and all(message != item.title for item in items) and (
                proposed := offers.propose(message, filters, state.current.avoided, bool(state.current.items))):
            question, offered = proposed
            return Turn(voice.question(question, now.lang), memory=memory.asking(offered and offered.model_dump(mode="json", exclude_none=True)),
                        trace={"tool": "ask_user"})
        if not accepted and (memory.works or memory.topic == MISSING) and offers.similar(message):
            return self._similar(now, message)
        intent = accepted or self._parse(
            message, IntentContext(filters, tuple(i.title for i in items), state.current.avoided, memory.titles, self._cleared(now)))
        if isinstance(intent, ClarifyIntent):
            raise _Clarify(intent.question)
        if isinstance(intent, SearchIntent):
            return self._search(now, intent, message)
        if isinstance(intent, FeedbackIntent):
            return self._record(now, intent)
        if isinstance(intent, UndoIntent):
            return self._undo(now, intent)
        if isinstance(intent, ConfirmIntent):
            return self._confirm(now, intent)
        return self._answer(now, intent, message)

    def _cleared(self, now: _Turn) -> Callable[[str, str], tuple[Titles, Titles]] | None:
        """Only asked if a model is, and then right before. Without a word about where a title comes from, it is not
        cleared, and neither is one that something else has, too, which is not: a question does not tell them apart."""
        if self._clearance is None:
            return None

        def titles(provider: str, model: str) -> tuple[Titles, Titles]:
            known, rests_on = now.on_the_page(), {one.item_key: one for one in now.memory.rests_on}
            listed = [(Reference(item.item_key, now.seen.origin), item.title) for item in now.items] if now.seen else []
            focus = [(rests_on.get(key), title) for key, title in now.memory.works]
            fine = self._clearance(known, provider, model)
            barred = {title for one, title in (*known.items(), *listed, *focus) if one not in fine}
            return tuple(tuple("" if title in barred else title for _, title in works) for works in (listed, focus))
        return titles

    def _parse(self, message: str, context: IntentContext) -> AnyIntent:
        try:
            return intent_adapter.validate_python(self._parser.parse(message, context))
        except (Ended, StorageUnavailable):
            raise  # No fault of the parser: this is about what it may tell a model.
        except Exception as exc:
            # Type only: validation errors quote the input, and messages must stay out of logs.
            logger.error("Intent parser failed: %s", type(exc).__name__)
            raise ModelUnavailable() from None

    # --- Changes ---------------------------------------------------------------------------------------------------

    def _similar(self, now: _Turn, message: str) -> Turn:
        """"有类似的吗", after an answer. No list can start from a work, but one can have its genres."""
        works = now.memory.works
        work = self._toolbox.library.get({works[0][0]}, now.context.locale).get(works[0][0]) if len(works) == 1 else None
        domain = offers.channel(message) or work and work.domain
        themes = tuple(name for name in work.labels if name in (ALL_THEMES if domain == "movie" else THEMES))[:2] if work else ()
        now.used([work] if work else ())
        if not themes:
            raise _Clarify(NO_SIMILAR)
        return Turn(voice.similar(work, domain, themes, now.lang), memory=now.memory.asking(_stored(SearchIntent(domain=domain, themes=themes))), trace={"tool": "ask_user"})

    def _elsewhere(self, now: _Turn, filters: AnyFilters, message: str) -> Turn | None:
        """Nothing here has these themes, and the message did not say that it has to be here: "犯罪片", on the page for
        anime. The list stays until somebody wants the other channel."""
        if not filters.themes or offers.channel(message):
            return None
        other = "movie" if filters.domain == "anime" else "anime"
        if other == "anime" and not {*filters.themes} <= {*THEMES}:
            return None
        with telemetry.aside("elsewhere_ms"):
            there = self._toolbox.run("recommend", now.context, filters=make_filters(other, filters.themes), limit=now.context.state.current.limit)
        if not there.items:
            return None
        now.listed(there)
        return Turn(voice.elsewhere(other, filters.themes, now.lang), memory=now.memory.asking(_stored(SearchIntent(domain=other, themes=filters.themes))), trace={"tool": "ask_user"})

    def _search(self, now: _Turn, intent: SearchIntent, message: str) -> Turn:
        current = now.context.state.current
        proposal = self._toolbox.run("recommend", now.context, filters=_apply(now.context.filters, intent),
                                     limit=current.limit,
                                     avoided=current.avoided if intent.avoid is None else intent.avoid)
        if not proposal.items and (elsewhere := self._elsewhere(now, proposal.filters, message)):
            return elsewhere
        now.listed(proposal)
        return Turn(report.found(proposal, self._shortage(now, proposal), now.lang, now.seed), proposal, trace={"tool": "recommend"})

    def _shortage(self, now: _Turn, proposal: Proposal) -> Shortage | None:
        """Why there is nothing on the list, if that is so. The reply goes by what has been tried then. After feedback it
        says nothing about a list that has something on it, so it is not about that."""
        if proposal.items:
            return None
        shortage = self._toolbox.why_empty(now.context, proposal)
        now.used(shortage.works if shortage else ())
        return shortage

    def _record(self, now: _Turn, intent: FeedbackIntent) -> Turn:
        items = now.items
        if intent.ordinal is None and intent.title is None and len(now.memory.works) == 1:
            # "收藏它", right after an answer about one work. If that is not on the list, no button could do it either.
            if (item := next((i for i in items if i.item_key == now.memory.works[0][0]), None)) is None:
                raise _Clarify(f"《{now.memory.works[0][1]}》不在当前列表里，这里没法直接记录。可以在搜索结果里点它，或者说列表里的第几部。")
            return self._write(now, intent.action, item)
        return self._write(now, intent.action, _resolve(intent, items))

    def _write(self, now: _Turn, action: str, item: Item) -> Turn:
        proposal = self._toolbox.run("record_feedback", now.context, event_id=self._new_id("e"), action=action,
                                     item_key=item.item_key, title=item.title, snapshot_id=now.seen.snapshot_id)
        now.used([Reference(item.item_key, now.seen.origin)])
        reply = report.recorded(action, proposal, self._shortage(now, proposal), now.lang, now.seed)
        return Turn(reply, proposal, trace={"tool": "record_feedback"})

    def _undo(self, now: _Turn, intent: UndoIntent) -> Turn:
        active = now.context.state.active
        if not active:
            raise _Clarify("还没有可以撤销的反馈。")
        if intent.action not in (None, active[-1].action):
            name = replies.ACTION_NAME[active[-1].action]
            raise _Clarify(f"最近一次反馈是“{name}”。要撤销它的话，请直接说“撤销”。")
        proposal = self._toolbox.run("undo_feedback", now.context, event_id=self._new_id("e"),
                                     target_event_id=active[-1].event_id)
        reply = report.recorded("undo", proposal, self._shortage(now, proposal), now.lang, now.seed)
        return Turn(reply, proposal, trace={"tool": "undo_feedback"})

    def _confirm(self, now: _Turn, intent: ConfirmIntent) -> Turn:
        """Asks for the yes. Which work it is has to be certain already."""
        if intent.action == "undo":
            if not (active := now.context.state.active):
                raise _Clarify("还没有可以撤销的反馈。")
            title, offer = active[-1].title or "", offers.ConfirmUndo(target_event_id=active[-1].event_id)
        else:
            key, title = self._work(now, intent.work)
            if now.seen is None or key not in {item.item_key for item in now.items}:
                raise _Clarify("它不在当前列表里，没法记录反馈。你说的是列表里的第几部？")
            offer = offers.ConfirmFeedback(action=intent.action, item_key=key, snapshot_id=now.seen.snapshot_id)
        return Turn(voice.confirm(intent.action, title, now.lang), memory=now.memory.asking(offer.model_dump(mode="json")),
                    trace={"tool": "ask_user"})

    def _confirmed(self, now: _Turn, offer: offers.ConfirmFeedback) -> Turn:
        item = next((i for i in now.items if i.item_key == offer.item_key), None)
        if now.seen is None or now.seen.snapshot_id != offer.snapshot_id or item is None:
            raise _Clarify("列表刚刚变了，这次没有记录。你说的是现在列表里的第几部？")
        return self._write(now, offer.action, item)

    # --- Answers ---------------------------------------------------------------------------------------------------

    def _answer(self, now: _Turn, intent: Any, message: str) -> Turn:
        if isinstance(intent, TalkIntent):
            # Greetings and the like are said in one breath. A model only takes up what somebody has told.
            words = self._composer.chat(message, now.lang) if self._composer and intent.about in ("feeling", "other") else None
            return Turn(words or voice.talk(intent.about, now.lang, now.seed), memory=now.memory.asking(None),
                        trace={"tool": "chat", "source": "model" if words else "template"})
        search = None
        if isinstance(intent, LookupIntent):
            facts = self._look(now, "search_catalog", name=intent.query, domain=intent.domain)
            start = message.find(intent.query)
            if start >= 0:
                search = (start, start + len(intent.query), intent.domain or now.context.filters.domain)
        elif isinstance(intent, KnowledgeIntent):
            facts = self._question(now, intent.topic, intent.subject or self._series_of(now, intent.work), intent.domain)
        elif isinstance(intent, DetailsIntent):
            facts = self._details(now, intent)
        elif isinstance(intent, CompareIntent):
            facts = self._compare(now, intent)
        else:
            return self._explain(now, intent)
        return self._told(now, facts, search)

    def _told(self, now: _Turn, facts: Facts, search: tuple[int, int, str] | None = None) -> Turn:
        words = None
        if self._composer and facts.tool in ("get_item_details", "answer_question") and facts.topic == "overview" and facts.outcome == "found" and not facts.statement:
            if advice := self._composer.advice(facts.works[0], None, now.lang):
                words = voice.followed(voice.tell(facts, now.lang, now.seed), advice, now.lang)
        elif self._composer:
            words = self._composer.compose(facts, now.lang)
        memory = now.memory.about(facts.about, facts.topic) if facts.works else Memory(topic=MISSING) if facts.outcome == "none" else now.memory.asking(None)
        return Turn(words or voice.tell(facts, now.lang, now.seed), memory=memory, search=search, trace={
            "tool": facts.tool, "source": "model" if words else "template", "scope": list(facts.scope)})

    def _look(self, now: _Turn, tool: str, **args: Any) -> Facts:
        # A session without a language gets names in that of the question, as far as the catalogue has any.
        facts = self._toolbox.look(tool, now.context, **args)
        now.used(facts.all_works)
        return facts

    def _series_of(self, now: _Turn, ref: WorkRef | None) -> str | None:
        """The name to look for if somebody points at a work and asks about the others."""
        if ref is None:
            return None
        try:
            return knowledge.series(self._work(now, ref)[1])
        except _NoSuchTitle:
            return ref.title

    def _question(self, now: _Turn, topic: str, subject: str | None, domain: str | None = None) -> Facts:
        if subject is None and topic not in ("latest", "order"):
            key, _ = self._work(now, WorkRef())
            return self._look(now, "get_item_details", item_key=key, topic=topic)
        if subject is None:
            raise _Clarify(voice.ask_which(now.memory.titles, len(now.items), now.lang), now.memory.works)
        return self._look(now, "answer_question", topic=topic, subject=subject, domain=domain)

    def _details(self, now: _Turn, intent: DetailsIntent) -> Facts:
        topic = intent.topic
        if topic == "same":
            topic = now.memory.topic if now.memory.topic in voice.SINGLE_TOPICS else "overview"
        try:
            key, _ = self._work(now, intent.work)
        except _NoSuchTitle:
            return self._question(now, topic, intent.work.title)
        return self._look(now, "get_item_details", item_key=key, topic=topic)

    def _compare(self, now: _Turn, intent: CompareIntent) -> Facts:
        if intent.works:
            try:
                keys = [self._work(now, ref)[0] for ref in intent.works]
            except _NoSuchTitle:
                raise _Clarify(voice.cannot_compare(now.lang)) from None
        elif 2 <= len(now.memory.works) <= MOST:
            keys = [key for key, _ in now.memory.works]
        elif len(now.items) == 2:
            keys = [item.item_key for item in now.items]
        else:
            raise _Clarify(voice.which_two(now.lang))
        if len({*keys}) < 2:
            raise _Clarify(voice.which_two(now.lang))
        return self._look(now, "compare_items", item_keys=tuple(dict.fromkeys(keys)), topic=intent.topic)

    def _explain(self, now: _Turn, intent: ExplainIntent) -> Turn:
        shown = now.context.state.current
        listed = [item.item_key for item in shown.items]
        if intent.work is None:
            if not listed:
                raise _Clarify(voice.ask_which((), 0, now.lang))
            facts = self._look(now, "explain_recommendation", item_key=listed[0])
            personal = facts.works and facts.more["category"] in ("preference", "exploration")
            words = voice.whole_list(shown.filters, shown.avoided, voice.ranked(facts, now.lang) if personal else None, now.lang)
            return Turn(words, memory=now.memory.asking(None), trace={"tool": facts.tool, "scope": list(facts.scope)})
        try:
            key, _ = self._work(now, intent.work)
        except _NoSuchTitle:
            raise _Clarify(voice.not_listed(now.lang)) from None
        if key not in listed:
            raise _Clarify(voice.not_listed(now.lang))
        facts = self._look(now, "explain_recommendation", item_key=key)
        told = self._told(now, facts)
        if not self._composer or not facts.works:
            return told
        words = self.viewing(facts, now.lang)
        return replace(told, reply=voice.with_viewing(told.reply, words[0], now.lang), trace={**told.trace, "source": words[1]}) if words else told

    def prose(self, state: SessionState, item_key: str) -> dict[str, Any]:
        """The reasons in words. Why it is on the list comes first and from a template, and what to expect of it is
        apart from that, because it had no part in the ranking."""
        lang = "en" if state.locale == "en" else "zh"
        facts = self._toolbox.look("explain_recommendation", ToolContext(state, state.current.filters, state.locale), item_key=item_key)
        if not facts.works:
            raise ItemUnavailable()
        words = self.viewing(facts, lang)
        return {"ranking": voice.ranked(facts, lang), "viewing": {"text": words[0], "source": words[1]} if words else None,
                "version": "+".join((voice.VERSION, *((prompts.PERSONA, prompts.ANSWER) if words and words[1] == "model" else ())))}

    def viewing(self, facts: Facts, lang: str) -> tuple[str, str] | None:
        """What to expect of a work, and who has worded it. None of it had any part in the order of the list."""
        work, liked = facts.works[0], next(iter(facts.more["references"]), None)
        if self._composer and (words := self._composer.advice(work, liked, lang)):
            return voice.followed(voice.synopsis(work, lang), words, lang), "model"
        words = voice.viewing(work, liked, lang)
        return (words, "template") if words else None

    def _work(self, now: _Turn, ref: WorkRef) -> tuple[str, str]:
        """The item key and the title of the one work that is meant, or a question."""
        items, memory = now.items, now.memory
        if ref.ordinal is not None:
            index = ref.ordinal - 1 if ref.ordinal > 0 else len(items) + ref.ordinal
            if not items:
                raise _Clarify(voice.ask_which((), 0, now.lang))
            if ref.ordinal == 0 or not 0 <= index < len(items):
                raise _Clarify(voice.no_such_place(len(items), now.lang))
            return items[index].item_key, items[index].title
        if ref.title is not None:
            # What is on the page comes first, then what was just talked about, and then everything else.
            for known in ([(i.item_key, i.title) for i in items], memory.works):
                if len(same := [work for work in known if work[1] == ref.title]) == 1:
                    return same[0]
                if same:
                    raise _Clarify(voice.ask_which([title for _, title in same], len(items), now.lang), same)
            found = self._toolbox.library.find(ref.title, None, now.context.locale)
            works = found.whole or found.works
            if not works:
                raise _NoSuchTitle
            now.used(works[:MOST])
            if len(works) > 1:
                raise _Clarify(voice.which(works[:MOST], now.lang), [(w.item_key, w.title) for w in works[:MOST]])
            return works[0].item_key, works[0].title
        if len(memory.works) == 1:
            return memory.works[0]
        if len(items) == 1 and not memory.works:
            return items[0].item_key, items[0].title
        raise _Clarify(voice.ask_which(memory.titles, len(items), now.lang), memory.works)


def switch_domain(filters: AnyFilters, domain: str) -> AnyFilters:
    """Themes are shared across domains. Episode and minute limits stay behind."""
    return filters if filters.domain == domain else make_filters(domain, filters.themes)


def _stored(intent: SearchIntent) -> dict[str, Any]:
    return intent.model_dump(mode="json", exclude_none=True)


def _apply(filters: AnyFilters, intent: SearchIntent) -> AnyFilters:
    target = switch_domain(filters, intent.domain or filters.domain)
    allowed = LIMIT_FIELD[target.domain]
    proposed = {
        name: value for name in LIMIT_FIELD.values() if (value := getattr(intent, name)) is not None
    }
    # Leaving anime for movies while dropping the episode limit is redundant, not a mistake.
    misplaced = set(proposed) - {allowed} or (
        intent.drop_limit not in (None, allowed) and intent.domain is None
    )
    if misplaced:
        name, unit = replies.LIMIT_NAME[target.domain]
        other = replies.DOMAIN_NAME["movie" if target.domain == "anime" else "anime"]
        raise _Clarify(f"{replies.DOMAIN_NAME[target.domain]}按{name}筛选。要最多多少{unit}，还是换成{other}？")
    limit = None if intent.drop_limit == allowed else target.length_limit
    return make_filters(target.domain, target.themes if intent.themes is None else intent.themes,
                        proposed.get(allowed, limit))


def _resolve(intent: FeedbackIntent, items: tuple[Item, ...]) -> Item:
    """The one item the user means in the list they saw, or a question."""
    if not items:
        raise _Clarify("当前没有可以指代的列表。先告诉我想看什么吧。")
    if intent.title is not None:
        matches = [i for i in items if i.title == intent.title]
        if not matches:
            raise _Clarify(f"当前列表里没有《{intent.title}》。你指的是第几个？")
    elif intent.ordinal is not None:
        index = intent.ordinal - 1 if intent.ordinal > 0 else len(items) + intent.ordinal
        if intent.ordinal == 0 or not 0 <= index < len(items):
            raise _Clarify(f"当前列表只有 {len(items)} 部。你指的是第几个？")
        matches = [items[index]]
    else:
        matches = list(items)
    if len(matches) > 1:
        raise _Clarify("你指的是第几个？比如“第二个看过了”。")
    item = matches[0]
    if intent.domain and not item.item_key.startswith(intent.domain + ":"):
        raise _Clarify(f"当前列表里的《{item.title}》不是{replies.DOMAIN_NAME[intent.domain]}。你指的是这部吗？")
    return item
