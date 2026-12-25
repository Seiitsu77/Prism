"""The only operations that can change a session. The HTTP routes and the agent share them.

A tool takes resolved, absolute arguments and returns a Proposal. It never writes, so a failure
anywhere leaves the session untouched.
"""
from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any, ClassVar, Protocol

from pydantic import BaseModel, ConfigDict

from app.engine import EngineAdapter
from app.errors import EventNotFound
from app.schemas import AnimeFilters, FeedbackAction, Filters, Identifier, Limit, Locale, MovieFilters, Theme
from app.session import Exclusions, FeedbackEvent, Proposal, SessionState, Signals


@dataclass(frozen=True)
class ToolContext:
    state: SessionState
    # The session's filters, carried over to the domain the user is looking at.
    filters: AnimeFilters | MovieFilters
    locale: Locale | None = None  # Of this request, or else the one that the session has kept.


class _Args(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class RecommendArgs(_Args):
    filters: Filters
    limit: Limit
    avoided: tuple[Theme, ...] = ()  # The complete list, like the filters.


class FeedbackArgs(_Args):
    event_id: Identifier
    action: FeedbackAction
    item_key: Identifier
    title: str
    # Where the item was: in a list or, for a like, among what a search had found.
    snapshot_id: Identifier | None = None
    search_id: Identifier | None = None


class UndoArgs(_Args):
    event_id: Identifier
    target_event_id: Identifier


class Tool(Protocol):
    name: ClassVar[str]
    args: ClassVar[type[BaseModel]]

    def run(self, context: ToolContext, args: Any) -> Proposal: ...


class _EngineTool:
    def __init__(self, engine: EngineAdapter, exclusions: Exclusions) -> None:
        self._engine = engine
        self._exclusions = exclusions

    def _rank(self, filters: AnimeFilters | MovieFilters, limit: int, avoided: tuple[str, ...], locale: Locale | None,
              active: Sequence[FeedbackEvent], now: datetime, event: FeedbackEvent | None = None) -> Proposal:
        """The list for these filters if `active` were the session's feedback at `now`."""
        ranked = self._engine.recommend(filters, limit, self._exclusions.keys(filters.domain, active, now),
                                        Signals.of(active), avoided if filters.domain == "movie" else (), locale)
        return Proposal(filters, limit, ranked.items, ranked.identity, now, event, avoided, ranked.display)

    def _refresh(self, context: ToolContext, event: FeedbackEvent, active: Sequence[FeedbackEvent]) -> Proposal:
        """The current list again, at the time of the event."""
        current = context.state.current
        return self._rank(context.filters, current.limit, current.avoided, context.locale, active, event.created_at,
                          event)


class RecommendTool(_EngineTool):
    name = "recommend"
    args = RecommendArgs

    def run(self, context: ToolContext, args: RecommendArgs) -> Proposal:
        return self._rank(args.filters, args.limit, args.avoided, context.locale, context.state.active,
                          self._exclusions.clock())


class RecordFeedbackTool(_EngineTool):
    name = "record_feedback"
    args = FeedbackArgs

    def run(self, context: ToolContext, args: FeedbackArgs) -> Proposal:
        event = FeedbackEvent(args.event_id, args.action, self._exclusions.clock(), item_key=args.item_key,
                              title=args.title, snapshot_id=args.snapshot_id, search_id=args.search_id)
        return self._refresh(context, event, [*context.state.active, event])


class UndoFeedbackTool(_EngineTool):
    name = "undo_feedback"
    args = UndoArgs

    def run(self, context: ToolContext, args: UndoArgs) -> Proposal:
        active = context.state.active
        remaining = [e for e in active if e.event_id != args.target_event_id]
        if len(remaining) == len(active):
            # Same answer for unknown, already undone and foreign events, so nothing leaks.
            raise EventNotFound()
        event = FeedbackEvent(args.event_id, "undo", self._exclusions.clock(), target_event_id=args.target_event_id)
        return self._refresh(context, event, remaining)


class Toolbox:
    """Looks tools up by name and validates their arguments, whoever proposed the call."""

    def __init__(self, engine: EngineAdapter, exclusions: Exclusions = Exclusions()) -> None:
        tools = (RecommendTool, RecordFeedbackTool, UndoFeedbackTool)
        self._tools: dict[str, Tool] = {tool.name: tool(engine, exclusions) for tool in tools}

    def run(self, name: str, context: ToolContext, **args: Any) -> Proposal:
        tool = self._tools[name]
        return tool.run(context, tool.args.model_validate(args))
