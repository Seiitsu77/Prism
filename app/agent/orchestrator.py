"""One conversation turn: parse, validate, resolve references, pick a tool, phrase the result."""
from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from app.agent import offers, replies
from app.agent.intents import (
    ClarifyIntent,
    FeedbackIntent,
    IntentContext,
    IntentParser,
    SearchIntent,
    UndoIntent,
    intent_adapter,
)
from app.agent.tools import Toolbox, ToolContext
from app.errors import ModelUnavailable
from app.schemas import LIMIT_FIELD, AnimeFilters, Item, Locale, MovieFilters, make_filters
from app.session import Proposal, SessionState, Snapshot

logger = logging.getLogger("prism.agent")

AnyFilters = AnimeFilters | MovieFilters


@dataclass(frozen=True)
class Turn:
    reply: str
    proposal: Proposal | None = None  # None means a question: nothing may be written.
    offer: dict[str, Any] | None = None  # The search that a question proposes. It takes a yes to carry it out.


class _Clarify(Exception):
    pass


class Agent:
    def __init__(self, parser: IntentParser, toolbox: Toolbox, new_id: Callable[[str], str]) -> None:
        self._parser = parser
        self._toolbox = toolbox
        self._new_id = new_id

    def respond(self, state: SessionState, message: str, domain: str, seen: Snapshot | None,
                locale: Locale | None = None) -> Turn:
        """`domain` is the page the user is on and `seen` the snapshot they were looking at."""
        filters = switch_domain(state.current.filters, domain)
        items = seen.items if seen else ()
        context = ToolContext(state, filters, locale or state.locale)
        reply = offers.answer(message, state.offer) if state.offer else None
        if reply is False:
            return Turn(offers.LEFT_AS_IT_IS)
        if reply is None and all(message != item.title for item in items) and (
                proposed := offers.propose(message, filters, state.current.avoided, bool(state.current.items))):
            question, offered = proposed
            return Turn(question, offer=offered and offered.model_dump(mode="json", exclude_none=True))
        intent = reply or self._parse(
            message, IntentContext(filters, tuple(i.title for i in items), state.current.avoided))
        try:
            if isinstance(intent, ClarifyIntent):
                return Turn(intent.question)
            if isinstance(intent, SearchIntent):
                return self._search(context, intent)
            if isinstance(intent, FeedbackIntent):
                return self._record(context, intent, seen)
            return self._undo(context, intent)
        except _Clarify as question:
            return Turn(str(question))

    def _parse(self, message: str, context: IntentContext) -> SearchIntent | FeedbackIntent | UndoIntent | ClarifyIntent:
        try:
            return intent_adapter.validate_python(self._parser.parse(message, context))
        except Exception as exc:
            # Type only: validation errors quote the input, and messages must stay out of logs.
            logger.error("Intent parser failed: %s", type(exc).__name__)
            raise ModelUnavailable() from None

    def _search(self, context: ToolContext, intent: SearchIntent) -> Turn:
        current = context.state.current
        proposal = self._toolbox.run("recommend", context, filters=_apply(context.filters, intent),
                                     limit=current.limit,
                                     avoided=current.avoided if intent.avoid is None else intent.avoid)
        return Turn(replies.found(proposal.filters, proposal.items, proposal.avoided), proposal)

    def _record(self, context: ToolContext, intent: FeedbackIntent, seen: Snapshot | None) -> Turn:
        item = _resolve(intent, seen.items if seen else ())
        proposal = self._toolbox.run("record_feedback", context, event_id=self._new_id("e"),
                                     action=intent.action, item_key=item.item_key, title=item.title,
                                     snapshot_id=seen.snapshot_id)
        return Turn(replies.recorded(intent.action, proposal.filters, proposal.items, proposal.avoided), proposal)

    def _undo(self, context: ToolContext, intent: UndoIntent) -> Turn:
        active = context.state.active
        if not active:
            raise _Clarify("还没有可以撤销的反馈。")
        if intent.action not in (None, active[-1].action):
            name = replies.ACTION_NAME[active[-1].action]
            raise _Clarify(f"最近一次反馈是“{name}”。要撤销它的话，请直接说“撤销”。")
        proposal = self._toolbox.run("undo_feedback", context, event_id=self._new_id("e"),
                                     target_event_id=active[-1].event_id)
        return Turn(replies.recorded("undo", proposal.filters, proposal.items, proposal.avoided), proposal)


def switch_domain(filters: AnyFilters, domain: str) -> AnyFilters:
    """Themes are shared across domains. Episode and minute limits stay behind."""
    return filters if filters.domain == domain else make_filters(domain, filters.themes)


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
