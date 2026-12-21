"""FastAPI application. Run with `python -m uvicorn app.main:app --port 8000` from the repo root."""
from __future__ import annotations

import logging
import secrets
from collections.abc import Callable
from typing import Annotated, Any

from fastapi import APIRouter, Body, FastAPI, Query, Request
from fastapi.responses import JSONResponse

from app.agent.intents import IntentParser
from app.agent.orchestrator import Agent
from app.agent.rules import RuleIntentParser
from app.agent.tools import Toolbox
from app.config import Settings
from app.engine import EngineAdapter, RecommendFn, load_engine
from app.errors import install_error_handlers
from app.schemas import (
    ChatRequest,
    ChatResponse,
    ErrorResponse,
    FeedbackRequest,
    FeedbackResponse,
    RecommendRequest,
    StateResponse,
)
from app.service import PrismService
from app.session import Answer, Session, SessionStore

PREFIX = "/api/v2"
COOKIE = "prism_session"

# Unknown values are ignored, so a newer client still works against this server.
Include = Annotated[list[str] | None, Query(description="可选。feedback：附带收藏、喜欢与有效反馈")]

logger = logging.getLogger("prism")


def random_id(kind: str) -> str:
    return f"{kind}_{secrets.token_urlsafe(16)}"


def create_app(settings: Settings | None = None, *, engine: RecommendFn | None = None,
               parser: IntentParser | None = None, store: SessionStore | None = None,
               new_id: Callable[[str], str] = random_id) -> FastAPI:
    """Builds an isolated app. Tests inject the engine, parser, store and id factory."""
    settings = settings or Settings.from_env()
    sessions = store or SessionStore()
    toolbox = Toolbox(EngineAdapter(engine or load_engine(settings.engine)))
    service = PrismService(Agent(parser or RuleIntentParser(), toolbox, new_id), toolbox, new_id)
    logger.info("Prism engine: %s", "injected" if engine else settings.engine)

    def respond(session: Session, body: dict[str, Any], *, is_new: bool) -> JSONResponse:
        response = JSONResponse(body, headers={"Cache-Control": "no-store"})
        if is_new:
            sessions.add(session)
            response.set_cookie(COOKIE, session.token, path=PREFIX, httponly=True,
                                samesite="lax", secure=settings.cookie_secure)
        return response

    def handle(request: Request, include: list[str] | None, action: Callable[[Session], Answer]) -> JSONResponse:
        # An unknown token is never adopted. If `action` fails, a new session is simply dropped.
        known = sessions.find(request.cookies.get(COOKIE))
        session = known or sessions.new()
        body = action(session).to_wire(include_feedback="feedback" in (include or ()))
        return respond(session, body, is_new=known is None)

    router = APIRouter(prefix=PREFIX)
    errors: dict[int | str, dict[str, Any]] = {
        status: {"model": ErrorResponse} for status in (404, 409, 422, 503)
    }

    # Plain `def` routes run in the thread pool, so a slow engine does not block the event loop.
    @router.get("/session", response_model=StateResponse)
    def get_session(request: Request, include: Include = None):
        return handle(request, include, service.state)

    @router.post("/chat", response_model=ChatResponse, responses=errors)
    def chat(request: Request, body: ChatRequest, include: Include = None):
        return handle(request, include, lambda session: service.chat(session, body))

    @router.post("/recommend", response_model=StateResponse, responses=errors)
    def recommend(request: Request, body: RecommendRequest, include: Include = None):
        return handle(request, include, lambda session: service.recommend(session, body))

    @router.post("/feedback", response_model=FeedbackResponse, responses=errors)
    def feedback(request: Request, body: Annotated[FeedbackRequest, Body()], include: Include = None):
        return handle(request, include, lambda session: service.feedback(session, body))

    app = FastAPI(title="Prism API", version="2")
    app.include_router(router)
    install_error_handlers(app)
    return app


app = create_app()
