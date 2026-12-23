"""The single write path: load, check, compute, then commit everything at once.

Nothing is locked while the agent works. If the session moved on in the meantime, the commit is
refused and the client refreshes, exactly as if its request had arrived later.
"""
from __future__ import annotations

from collections.abc import Callable
from typing import Any

from app.agent.orchestrator import Agent
from app.agent.tools import Toolbox, ToolContext
from app.errors import InvalidRequest, SnapshotNotFound, StaleState
from app.schemas import ChatRequest, ItemFeedbackRequest, RecommendRequest, UndoFeedbackRequest
from app.session import Answer, Proposal, SessionState, Snapshot
from app.storage import Loaded, RequestKey, SessionStore, Write

Outcome = tuple[Proposal | None, dict[str, Any]]
# The caller's session token, which is new if the caller had none, and the answer.
Reply = tuple[str, Answer]


class PrismService:
    def __init__(self, store: SessionStore, agent: Agent, toolbox: Toolbox,
                 new_id: Callable[[str], str]) -> None:
        self._store = store
        self._agent = agent
        self._toolbox = toolbox
        self._new_id = new_id

    def state(self, token: str | None) -> Reply:
        if loaded := self._store.load(token):
            return token, loaded.state.answer()
        return self._store.create(), SessionState().answer()

    def chat(self, token: str | None, request: ChatRequest) -> Reply:
        def work(state: SessionState, seen: Snapshot | None) -> Outcome:
            turn = self._agent.respond(state, request.message, request.domain, seen)
            extra = {"reply": turn.reply}
            if turn.proposal and turn.proposal.event:
                extra["event_id"] = turn.proposal.event.event_id
            return turn.proposal, extra

        return self._once(token, RequestKey.of("request", request.request_id, request), request, work,
                          request.snapshot_id)

    def recommend(self, token: str | None, request: RecommendRequest) -> Reply:
        def work(state: SessionState, _: Snapshot | None) -> Outcome:
            context = ToolContext(state, state.current.filters)
            # Asking for a genre ends ruling it out, here as in the conversation.
            avoided = tuple(g for g in state.current.avoided if g not in request.filters.themes)
            return self._toolbox.run("recommend", context, filters=request.filters, limit=request.limit,
                                     avoided=avoided), {}

        return self._once(token, RequestKey.of("request", request.request_id, request), request, work)

    def feedback(self, token: str | None, request: ItemFeedbackRequest | UndoFeedbackRequest) -> Reply:
        undo = isinstance(request, UndoFeedbackRequest)

        def work(state: SessionState, seen: Snapshot | None) -> Outcome:
            context = ToolContext(state, state.current.filters)
            if undo:
                proposal = self._toolbox.run("undo_feedback", context, event_id=request.event_id,
                                             target_event_id=request.target_event_id)
            else:
                shown = {item.item_key: item for item in seen.items}
                if request.item_key not in shown:
                    raise InvalidRequest("该作品不在指定的列表中")
                proposal = self._toolbox.run("record_feedback", context, event_id=request.event_id,
                                             action=request.action, item_key=request.item_key,
                                             title=shown[request.item_key].title, snapshot_id=request.snapshot_id)
            return proposal, {"event_id": request.event_id}

        return self._once(token, RequestKey.of("event", request.event_id, request), request, work,
                          None if undo else request.snapshot_id)

    def _once(self, token: str | None, key: RequestKey, request: Any,
              work: Callable[[SessionState, Snapshot | None], Outcome], snapshot_id: str | None = None) -> Reply:
        """Apply `work` at most once per key. A failure records nothing, so the client may retry."""
        loaded = self._store.load(token, key, snapshot_id)
        if loaded is None:
            token, loaded = None, Loaded(SessionState())  # Only stored if the request succeeds.
        if loaded.original is not None:
            return token, loaded.original
        before = after = loaded.state
        if request.state_version != before.version:
            raise StaleState()
        if snapshot_id and loaded.seen is None:
            raise SnapshotNotFound()
        proposal, extra = work(before, loaded.seen)
        event = None
        if proposal:
            after, event = before.advance(
                Snapshot(self._new_id("s"), proposal.filters, proposal.items, proposal.limit, proposal.identity,
                         proposal.ranked_at, proposal.avoided), proposal.event)
        return self._store.commit(token, Write(key, before.version, after, event, after.answer(**extra)))
