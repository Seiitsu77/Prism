"""The single write path: load, check, compute, then commit everything at once.

Nothing is locked while the agent works. If the session moved on in the meantime, the commit is
refused and the client refreshes, exactly as if its request had arrived later.

What may be shown can change as well. app/past.py leaves out what may not whenever a session is read, and the commit
looks once more. So does app/catalog/clearance.py right before a model is told a title, because a look afterwards would be
too late for that. If something has ended in between, nothing is written and the request starts over.

Searching and explaining are not on that path. Neither changes a session: a search only leaves behind
what it has found, so that a like can refer to it.
"""
from __future__ import annotations

from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Any, TypeVar

from app import past
from app.agent.orchestrator import Agent
from app.agent.tools import Toolbox, ToolContext
from app.errors import (
    Ended,
    InvalidRequest,
    ItemUnavailable,
    SearchNotFound,
    ServiceUnavailable,
    SnapshotNotFound,
    StaleState,
    StorageUnavailable,
)
from app.explanations import Explainer
from app.past import Checks, NoChecks, View
from app.schemas import (
    ChatRequest,
    ExplanationRequest,
    ItemFeedbackRequest,
    RecommendRequest,
    SearchLikeRequest,
    SearchRequest,
    UndoFeedbackRequest,
    make_filters,
)
from app.session import Answer, Proposal, Reference, Search, SessionState, Snapshot, utcnow
from app.storage import Loaded, RequestKey, SessionStore, Write
from app.telemetry import note, timed

if TYPE_CHECKING:
    from app.catalog.search import TitleSearch

# How long somebody can take to like something that a search has found.
SEARCH_TTL = timedelta(minutes=15)
# How often a request is worked out before it gives up, because what may be shown has changed each time.
ATTEMPTS = 2

T = TypeVar("T")


@dataclass(frozen=True)
class Outcome:
    """What a request comes to. Nothing is written yet."""

    proposal: Proposal | None  # None if the session stays as it is.
    extra: dict[str, Any]  # What the answer has besides the state.
    offer: dict[str, Any] | None = None  # What the next message may refer to, without a change: app/agent/memory.py.
    still: Callable[[Any | None], None] | None = None  # See Write.


@dataclass(frozen=True)
class Situation:
    """What a request has to go by: the session as it is stored, and what may be used of it now."""

    stored: Loaded
    view: View

    @property
    def state(self) -> SessionState:
        return self.view.state(self.stored.state)


# The caller's session token, which is new if the caller had none, and the answer.
Reply = tuple[str, Answer]


class PrismService:
    def __init__(self, store: SessionStore, agent: Agent, toolbox: Toolbox, new_id: Callable[[str], str],
                 search: TitleSearch | None = None, explainer: Explainer = Explainer(),
                 clock: Callable[[], datetime] = utcnow, checks: Checks = NoChecks()) -> None:
        """`search` is None if the catalogue has no names to look for."""
        self._store = store
        self._agent = agent
        self._toolbox = toolbox
        self._new_id = new_id
        self._search = search
        self._explainer = explainer
        self._clock = clock
        self._checks = checks

    def state(self, token: str | None) -> Reply:
        with self._checks.request():
            if loaded := self._store.load(token):
                return token, self._view(loaded).answer(loaded.state.answer())
        return self._store.create(), SessionState().answer()

    def _view(self, loaded: Loaded) -> View:
        with timed("rights_ms"):
            return View(self._checks.hidden(past.loaded(loaded)))

    def _settled(self, attempt: Callable[[], T]) -> T:
        """Each attempt goes by one look at the permissions, and starts over if they turn out to have changed."""
        for _ in range(ATTEMPTS):
            with self._checks.request():
                try:
                    return attempt()
                except Ended:
                    note(started_over=True)
        raise StorageUnavailable()

    def chat(self, token: str | None, request: ChatRequest) -> Reply:
        def work(now: Situation) -> Outcome:
            seen = now.stored.seen and now.view.list(now.stored.seen)
            turn = self._agent.respond(now.state, request.message, request.domain, seen, request.locale,
                                       request.request_id)
            about = [one.stored() for one in past.dated(turn.about, self._checks.began())]
            extra = {"reply": turn.reply, "agent": turn.trace | {past.ABOUT: about} | (
                {"search": turn.search} if turn.search else {})}
            if turn.proposal and turn.proposal.event:
                extra["event_id"] = turn.proposal.event.event_id
            memory = replace(turn.memory, rests_on=tuple(past.dated(turn.memory.rests_on, self._checks.began())))
            return Outcome(turn.proposal, extra, memory.stored())

        token, answer = self._once(token, RequestKey.of("request", request.request_id, request), request, work,
                                   request.snapshot_id)
        return token, self._with_search(answer, request.message)

    def visible(self, token: str | None, request_ids: Sequence[str]) -> list[str]:
        """Those of these requests whose replies may still be shown, by the rule for a request that is sent again.

        It is about the words alone, and not about the list that came with them. What cannot be shown is left out
        without a reason. Nothing is written, and no session begins. Only for app/visibility.py so far.
        """
        with self._checks.request():
            replies = {one: past.noted(about) for one, about in self._store.told(token, request_ids).items()}
            view = View(self._checks.hidden(work for works in replies.values() for work in works or ()))
        return [one for one in request_ids if (works := replies.get(one)) is not None and view.tells(works)]

    def _with_search(self, answer: Answer, message: str) -> Answer:
        """The title that the message asks for, so that the page can open its search with it.

        What somebody typed is never kept. The record only has the place of the title in the message, and a copy of a
        request always has the same message.
        """
        trace = dict(answer.body.get("agent") or {})
        span = trace.pop("search", None)
        body = {**answer.body, "agent": trace}
        if span and self._search:
            start, end, domain = span
            body["catalog_search"] = {"query": message[start:end], "domain": domain}
        return replace(answer, body=body)

    def recommend(self, token: str | None, request: RecommendRequest) -> Reply:
        def work(now: Situation) -> Outcome:
            state = now.state
            context = ToolContext(state, state.current.filters, request.locale or state.locale)
            # Asking for a genre ends ruling it out, here as in the conversation.
            avoided = tuple(g for g in state.current.avoided if g not in request.filters.themes)
            return Outcome(self._toolbox.run("recommend", context, filters=request.filters, limit=request.limit,
                                             avoided=avoided), {})

        return self._once(token, RequestKey.of("request", request.request_id, request), request, work)

    def feedback(self, token: str | None,
                 request: ItemFeedbackRequest | SearchLikeRequest | UndoFeedbackRequest) -> Reply:
        key = RequestKey.of("event", request.event_id, request)
        extra = {"event_id": request.event_id}
        if isinstance(request, SearchLikeRequest):
            return self._once(token, key, request, lambda now: self._like_found(now, request, extra),
                              search_id=request.search_id)

        def work(now: Situation) -> Outcome:
            state = now.state
            context = ToolContext(state, state.current.filters, state.locale)
            if isinstance(request, UndoFeedbackRequest):
                return Outcome(self._toolbox.run("undo_feedback", context, event_id=request.event_id,
                                                 target_event_id=request.target_event_id), extra)
            seen = now.stored.seen
            shown = {item.item_key: item for item in seen.items}
            if request.item_key not in shown:
                raise InvalidRequest("该作品不在指定的列表中")
            if now.view.hides(request.item_key, seen.origin):
                raise ItemUnavailable()
            return Outcome(self._toolbox.run("record_feedback", context, event_id=request.event_id,
                                             action=request.action, item_key=request.item_key,
                                             title=shown[request.item_key].title, snapshot_id=request.snapshot_id), extra)

        return self._once(token, key, request, work, getattr(request, "snapshot_id", None))

    def _like_found(self, now: Situation, request: SearchLikeRequest, extra: dict[str, Any]) -> Outcome:
        """Only what this session has searched for a moment ago, and what can still be shown. A key proves nothing."""
        if (found := now.stored.search) is None or not self._search:
            raise SearchNotFound()
        if request.item_key not in found.titles:
            raise InvalidRequest("该作品不在指定的搜索结果中")

        def check(db: Any | None) -> None:
            if self._clock() >= found.expires_at:
                raise SearchNotFound()
            self._search.confirm(request.item_key, found.display.locale, db)

        check(None)  # Now, to spare the ranking, and again when it is written.
        if now.view.hides(request.item_key, found.origin):
            raise ItemUnavailable()  # There is a film under this key, but it is another one than was found.
        state = now.state
        # A session without any list has no conditions to keep. It gets the channel of what it likes.
        filters = state.current.filters if state.current.snapshot_id else make_filters(request.item_key.split(":")[0])
        context = ToolContext(state, filters, state.locale or found.display.locale)
        return Outcome(self._toolbox.run("record_feedback", context, event_id=request.event_id, action=request.action,
                                         item_key=request.item_key, title=found.titles[request.item_key],
                                         search_id=request.search_id), extra, still=check)

    def search(self, token: str | None, request: SearchRequest) -> tuple[str | None, dict[str, Any]]:
        """Changes nothing about the session. If it finds something, it keeps that for a while."""
        if not self._search:
            raise ServiceUnavailable("当前的片库不支持片名搜索")
        with self._checks.request():
            page = self._search.find(request.query, request.domain, request.locale, request.limit, request.cursor, request.refine)
            began = self._checks.began()
        search_id = expires_in = None
        if page.items:
            now, search_id, expires_in = self._clock(), self._new_id("q"), int(SEARCH_TTL.total_seconds())
            token = self._store.remember(token, Search(
                search_id, {item["item_key"]: item["title"] for item in page.items}, page.display,
                page.catalog_revision, now + SEARCH_TTL, began), now)
        return token, {"search_id": search_id, "expires_in": expires_in, "items": page.items,
                       "next_cursor": page.next_cursor, **({"facets": page.facets} if page.facets else {})}

    def explain(self, token: str | None, request: ExplanationRequest, *, compare: bool = False, prose: bool = False) -> dict[str, Any]:
        """Only for the current list, because its feedback is that of now. Whoever sees an older one has to refresh.

        With `prose` it is also put into words, which may take a model a while. Nothing else waits for that.
        """
        return self._settled(lambda: self._explained(token, request, compare, prose))

    def _explained(self, token: str | None, request: ExplanationRequest, compare: bool, prose: bool) -> dict[str, Any]:
        loaded = self._store.load(token, snapshot_id=request.snapshot_id)
        if loaded is None or loaded.seen is None:
            raise SnapshotNotFound()
        if loaded.state.current.snapshot_id != request.snapshot_id:
            raise StaleState()
        if all(item.item_key != request.item_key for item in loaded.seen.items):
            raise InvalidRequest("该作品不在指定的列表中")
        view = self._view(loaded)
        if view.hides(request.item_key, loaded.seen.origin):
            raise ItemUnavailable()
        # The rest of the list is there, because the item is named by its key and not by its place.
        state = replace(view.state(loaded.state), current=view.rest(loaded.state.current))
        found = self._explainer.explain(state, request.item_key, compare=compare)
        if prose:
            found = found | {"prose": self._agent.prose(state, request.item_key)}
            self._still_fine(view, past.loaded(loaded))
        return found

    def _still_fine(self, view: View, references: Iterable[Reference], db: Any | None = None) -> None:
        """Reads the permissions again. Whatever has become permitted meanwhile is no reason to start over."""
        if self._checks.hidden(references, db, again=True) - view.hidden:
            raise Ended()

    def _once(self, token: str | None, key: RequestKey, request: Any, work: Callable[[Situation], Outcome],
              snapshot_id: str | None = None, search_id: str | None = None) -> Reply:
        """Apply `work` at most once per key. A failure records nothing, so the client may retry."""
        return self._settled(lambda: self._attempt(token, key, request, work, snapshot_id, search_id))

    def _attempt(self, token: str | None, key: RequestKey, request: Any, work: Callable[[Situation], Outcome],
                 snapshot_id: str | None, search_id: str | None) -> Reply:
        with timed("load_ms"):
            loaded = self._store.load(token, key, snapshot_id, search_id)
        if loaded is None:
            token, loaded = None, Loaded(SessionState())  # Only stored if the request succeeds.
        view = self._view(loaded)
        if loaded.original is not None:
            return token, view.answer(loaded.original)
        before = loaded.state
        if request.state_version != before.version:
            raise StaleState()
        if snapshot_id and loaded.seen is None:
            raise SnapshotNotFound()
        outcome = work(Situation(loaded, view))
        event = None
        if proposal := outcome.proposal:
            if event := proposal.event:
                source = loaded.search if event.search_id else loaded.seen
                event = replace(event, origin=source.origin) if source and event.item_key else event
            after, event = before.advance(
                Snapshot(self._new_id("s"), proposal.filters, proposal.items, proposal.limit, proposal.identity,
                         proposal.ranked_at, proposal.avoided, proposal.display, self._checks.began()), event)
        else:
            after = replace(before, offer=outcome.offer)
        # What is hidden already is not written down once more. The feedback is, because its events are kept anyway.
        answer = replace(view.state(after).answer(**outcome.extra), active=after.active)
        used = [*past.loaded(loaded), *past.answered(answer)]

        def still(db: Any | None) -> None:
            if outcome.still:
                outcome.still(db)
            self._still_fine(view, used, db)

        with timed("save_ms"):
            token, sent = self._store.commit(token, Write(key, before.version, after, event, answer, still))
        if sent is not answer:  # Another copy of the request was faster, and nobody has looked at its answer yet.
            view = View(self._checks.hidden(past.answered(sent), again=True))
        return token, view.answer(sent)
