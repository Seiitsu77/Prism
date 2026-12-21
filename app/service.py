"""The single write path: replay check, version check, compute, then commit, all under one lock."""
from __future__ import annotations

from collections.abc import Callable
from typing import Any

from pydantic import BaseModel

from app.agent.orchestrator import Agent
from app.agent.tools import Toolbox, ToolContext
from app.errors import IdempotencyConflict, InvalidRequest, StaleState
from app.schemas import ChatRequest, ItemFeedbackRequest, RecommendRequest, UndoFeedbackRequest
from app.session import Answer, Proposal, Session

Outcome = tuple[Proposal | None, dict[str, Any]]


class PrismService:
    def __init__(self, agent: Agent, toolbox: Toolbox, new_id: Callable[[str], str]) -> None:
        self._agent = agent
        self._toolbox = toolbox
        self._new_id = new_id

    def state(self, session: Session) -> Answer:
        with session.lock:
            return session.answer()

    def chat(self, session: Session, request: ChatRequest) -> Answer:
        def work() -> Outcome:
            seen = session.snapshot(request.snapshot_id) if request.snapshot_id else None
            turn = self._agent.respond(session, request.message, request.domain, seen)
            extra = {"reply": turn.reply}
            if turn.proposal and turn.proposal.event:
                extra["event_id"] = turn.proposal.event.event_id
            return turn.proposal, extra

        return self._once(session, ("request", request.request_id), request, work)

    def recommend(self, session: Session, request: RecommendRequest) -> Answer:
        def work() -> Outcome:
            context = ToolContext(session, session.current.filters)
            return self._toolbox.run("recommend", context, filters=request.filters, limit=request.limit), {}

        return self._once(session, ("request", request.request_id), request, work)

    def feedback(self, session: Session, request: ItemFeedbackRequest | UndoFeedbackRequest) -> Answer:
        def work() -> Outcome:
            context = ToolContext(session, session.current.filters)
            if isinstance(request, UndoFeedbackRequest):
                proposal = self._toolbox.run("undo_feedback", context, event_id=request.event_id,
                                             target_event_id=request.target_event_id)
            else:
                shown = {item.item_key: item for item in session.snapshot(request.snapshot_id).items}
                if request.item_key not in shown:
                    raise InvalidRequest("该作品不在指定的列表中")
                proposal = self._toolbox.run("record_feedback", context, event_id=request.event_id,
                                             action=request.action, item_key=request.item_key,
                                             title=shown[request.item_key].title)
            return proposal, {"event_id": request.event_id}

        return self._once(session, ("event", request.event_id), request, work)

    def _once(self, session: Session, key: tuple[str, str], request: BaseModel,
              work: Callable[[], Outcome]) -> Answer:
        """Run `work` at most once per key. A failure records nothing, so the client may retry."""
        payload = (type(request).__name__, request.model_dump(mode="json"))
        with session.lock:
            if (original := session.replay(key, payload)) is not None:
                return original
            if key[0] == "event" and key[1] in session.events:
                raise IdempotencyConflict()  # Taken by an event that a chat turn created.
            if request.state_version != session.version:  # type: ignore[attr-defined]
                raise StaleState()
            proposal, extra = work()
            if proposal:
                session.commit(proposal, self._new_id("s"))
            answer = session.answer(**extra)
            session.remember(key, payload, answer)
            return answer
