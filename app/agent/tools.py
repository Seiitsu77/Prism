"""Everything that the agent can do. The HTTP routes and the agent share the tools that can change a session.

A tool takes resolved, absolute arguments. `run` is for the ones that change something: they return a Proposal and
never write, so a failure anywhere leaves the session untouched. `look` is for the ones that only read. They return
Facts, which have no place for a change. There is no tool that takes SQL, an address or a script.
"""
from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Annotated, Any, ClassVar, Protocol

from pydantic import BaseModel, ConfigDict, Field

from app import knowledge
from app.agent.intents import CompareTopic, Name, SeriesTopic, Topic
from app.engine import EngineAdapter
from app.engine.adapter import MAX_LIMIT
from app.errors import EventNotFound, ItemUnavailable, ServiceUnavailable
from app.explanations import Explainer
from app.knowledge import MOST, Facts, KnowledgeSource
from app.library import Library, MediaLibrary
from app.schemas import LENGTH_FIELD, AnimeFilters, Domain, FeedbackAction, Filters, Identifier, Item, Limit, Locale, MovieFilters, Theme, make_filters
from app.session import Exclusions, FeedbackEvent, Origin, Proposal, Reference, SessionState, Signals
from app.telemetry import aside, tool


@dataclass(frozen=True)
class ToolContext:
    state: SessionState
    # The session's filters, carried over to the domain the user is looking at.
    filters: AnimeFilters | MovieFilters
    locale: Locale | None = None  # Of this request, or else the one that the session has kept.


@dataclass(frozen=True)
class Shortage:
    """What was found out about an empty list. Each of these has been tried, and nothing else is known."""

    bare: bool = False  # The channel has nothing to show, whatever is asked for.
    hidden: bool = False  # There are works for the same conditions, and feedback hides all of them.
    without: tuple[tuple[str, Item], ...] = ()  # "length", "themes" or "avoided", and a work that is there without it.
    works: tuple[Reference, ...] = field(default=(), compare=False)  # All that this rests on.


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


class WhyEmpty(_EngineTool):
    """Tries the conditions of an empty list one by one. Not a tool to choose: it goes with the report."""

    def run(self, context: ToolContext, empty: Proposal) -> Shortage | None:
        """None if the catalogue cannot be asked. Then there is no reason to give either."""
        try:
            with tool("why_empty"), aside("why_empty_ms"):
                return self._look(context, empty)
        except ServiceUnavailable:
            return None

    def _look(self, context: ToolContext, empty: Proposal) -> Shortage:
        filters, active, event = empty.filters, context.state.active, empty.event
        if event and event.action == "undo":
            active = [one for one in active if one.event_id != event.target_event_id]
        elif event:
            active = [*active, event]
        domain, hides = filters.domain, self._exclusions.keys(filters.domain, active, empty.ranked_at)
        avoided = empty.avoided if domain == "movie" else ()
        proof: dict[Reference, None] = {}

        def ask(wanted: AnimeFilters | MovieFilters, avoid: tuple[str, ...], excluded: Sequence[str], limit: int = 1) -> tuple[Item, ...]:
            found = self._engine.recommend(wanted, limit, excluded, Signals.of(active), avoid, context.locale)
            # Of several, the one that takes the smallest step.
            items = sorted(found.items, key=lambda item: getattr(item, LENGTH_FIELD[domain]) or float("inf"))[:1] if limit > 1 else found.items
            origin = Origin(found.identity.catalog_revision, found.display and found.display.title_revision)
            proof.update(dict.fromkeys(Reference(item.item_key, origin) for item in items))
            return tuple(items)

        without: list[tuple[str, Item]] = []
        if filters.length_limit is not None and (longer := ask(make_filters(domain, filters.themes), avoided, hides, MAX_LIMIT)):
            without.append(("length", longer[0]))
        if filters.themes and (others := ask(make_filters(domain, (), filters.length_limit), avoided, hides)):
            without.append(("themes", others[0]))
        if avoided and (others := ask(filters, (), hides)):
            without.append(("avoided", others[0]))
        hidden = bool(hides) and bool(ask(filters, avoided, ()))
        bare = not without and not hidden and not ask(make_filters(domain), (), ())
        return Shortage(bare, hidden, tuple(without), tuple(proof))


# --- Tools that only read ----------------------------------------------------------------------------------------

class SearchArgs(_Args):
    name: Name
    domain: Domain | None = None


class DetailsArgs(_Args):
    item_key: Identifier
    topic: Topic


class CompareArgs(_Args):
    item_keys: Annotated[tuple[Identifier, ...], Field(min_length=2, max_length=MOST)]
    topic: CompareTopic = "overview"


class ExplainArgs(_Args):
    item_key: Identifier


class QuestionArgs(_Args):
    topic: SeriesTopic
    subject: Name | None = None
    domain: Domain | None = None


@dataclass(frozen=True)
class Sources:
    """Where the reading tools find what they say."""

    library: Library = MediaLibrary(tuple)
    explainer: Explainer = Explainer()
    approved: Sequence[KnowledgeSource] = ()  # Outside of the catalogue. None has been approved so far.


class _Reader:
    def __init__(self, sources: Sources, clock: Callable[[], datetime]) -> None:
        self._sources, self._clock = sources, clock

    def _today(self) -> date:
        return self._clock().date()


class SearchCatalogTool(_Reader):
    name = "search_catalog"
    args = SearchArgs

    def run(self, context: ToolContext, args: SearchArgs) -> Facts:
        found = self._sources.library.find(args.name, args.domain, context.locale)
        works = found.works[:MOST]
        return Facts(self.name, "lookup", works, outcome="found" if works else "none", more={"total": len(found.works)})


class GetItemDetailsTool(_Reader):
    name = "get_item_details"
    args = DetailsArgs

    def run(self, context: ToolContext, args: DetailsArgs) -> Facts:
        work = self._sources.library.get([args.item_key], context.locale).get(args.item_key)
        if work is None:
            return Facts(self.name, args.topic, scope=("unknown",), outcome="gone")
        return knowledge.details(self.name, args.topic, work, self._today())


class CompareItemsTool(_Reader):
    name = "compare_items"
    args = CompareArgs

    def run(self, context: ToolContext, args: CompareArgs) -> Facts:
        known = self._sources.library.get(args.item_keys, context.locale)
        works = [known[key] for key in dict.fromkeys(args.item_keys) if key in known]
        if len(works) < 2 or len(works) < len({*args.item_keys}):
            return Facts(self.name, args.topic, scope=("unknown",), outcome="gone")
        return knowledge.compare(args.topic, works)


class ExplainRecommendationTool(_Reader):
    """The arithmetic that put an item on the current list, and next to it what the catalogue says about the item."""

    name = "explain_recommendation"
    args = ExplainArgs

    def run(self, context: ToolContext, args: ExplainArgs) -> Facts:
        try:
            found = self._sources.explainer.explain(context.state, args.item_key)
        except ItemUnavailable:
            return Facts(self.name, "explain", scope=("unknown",), outcome="gone")
        references = {r["reference"]["item_key"] for r in found["reasons"] if r["reference"]}
        known = self._sources.library.get([args.item_key, *references], context.locale)
        works = tuple(known[key] for key in (args.item_key,) if key in known)
        return Facts(self.name, "explain", works, outcome="found" if works else "gone", more={
            "category": found["category"], "reasons": found["reasons"],
            "references": tuple(known[key] for key in sorted(references) if key in known)})


class AnswerQuestionTool(_Reader):
    name = "answer_question"
    args = QuestionArgs

    def run(self, context: ToolContext, args: QuestionArgs) -> Facts:
        return knowledge.about(self._sources.library, self._sources.approved, args.topic, args.subject, args.domain,
                               context.locale, self._today())


class Toolbox:
    """Looks tools up by name and validates their arguments, whoever proposed the call."""

    def __init__(self, engine: EngineAdapter, exclusions: Exclusions = Exclusions(), sources: Sources = Sources()) -> None:
        tools = (RecommendTool, RecordFeedbackTool, UndoFeedbackTool)
        self._tools: dict[str, Tool] = {tool.name: tool(engine, exclusions) for tool in tools}
        readers = (SearchCatalogTool, GetItemDetailsTool, CompareItemsTool, ExplainRecommendationTool, AnswerQuestionTool)
        self._readers = {reader.name: reader(sources, exclusions.clock) for reader in readers}
        self.library = sources.library
        self.why_empty = WhyEmpty(engine, exclusions).run

    def run(self, name: str, context: ToolContext, /, **args: Any) -> Proposal:
        wanted = self._tools[name]
        with tool(name):
            return wanted.run(context, wanted.args.model_validate(args))

    def look(self, name: str, context: ToolContext, /, **args: Any) -> Facts:
        wanted = self._readers[name]
        with tool(name) as line:
            facts = wanted.run(context, wanted.args.model_validate(args))
            line.update(topic=facts.topic, found=facts.outcome, scope=list(facts.scope))
            return facts
