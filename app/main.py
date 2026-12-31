"""FastAPI application. Run with `python -m uvicorn app.main:app --port 8000` from the repo root."""
from __future__ import annotations

import gc
import logging
import secrets
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from dataclasses import replace
from datetime import datetime
from typing import TYPE_CHECKING, Annotated, Any

from fastapi import APIRouter, Body, FastAPI, Query, Request, Response
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse

from app import telemetry
from app.agent.asking import WithQuestions
from app.agent.intents import IntentParser
from app.agent.orchestrator import Agent, Composer
from app.agent.rules import RuleIntentParser
from app.agent.tools import Sources, Toolbox
from app.config import Settings
from app.engine import EngineAdapter, RecommendFn, describe_engine, load_engine
from app.errors import ServiceUnavailable, install_error_handlers
from app.explanations import Explainer
from app.library import CatalogLibrary, Library, MediaLibrary, bundled
from app.past import Checks, NoChecks
from app.schemas import (
    ChatRequest,
    ChatResponse,
    ErrorResponse,
    ExplanationRequest,
    ExplanationResponse,
    FeedbackRequest,
    FeedbackResponse,
    LookupRequest,
    LookupResponse,
    RecommendRequest,
    SearchRequest,
    SearchResponse,
    StateResponse,
)
from app.service import PrismService, Reply
from app.session import Exclusions, ServingIdentity, utcnow
from app.storage import InMemorySessionStore, SessionStore

if TYPE_CHECKING:
    from app.agent.providers import Breaker
    from app.agent.telling import ModelComposer
    from app.catalog.model_use import ModelUses
    from app.personalization.strategies import Strategy

PREFIX = "/api/v2"
COOKIE = "prism_session"

# Unknown values are ignored, so a newer client still works against this server.
Extras = Annotated[list[str] | None, Query(description="可选。comparison：和喜欢的那部对照。prose：附带成文的理由，用模型措辞时可能要几秒")]
Include = Annotated[list[str] | None, Query(description="可选。feedback：附带收藏、喜欢与有效反馈。agent：仅 /chat，附带这句话的处理方式")]

logger = logging.getLogger("prism")


def random_id(kind: str) -> str:
    return f"{kind}_{secrets.token_urlsafe(16)}"


def make_parser(settings: Settings) -> IntentParser:
    """Whoever reads instructions, with the questions that can be told for certain answered before it."""
    if settings.intent_mode == "agent":
        from app.agent.advisor import AgentIntentParser
        return AgentIntentParser(_model(settings, settings.intent_timeout))
    return WithQuestions(_instructions(settings))


def make_composer(settings: Settings) -> ModelComposer | None:
    """Whoever words answers besides the templates. Only the model on this computer may see the catalogue."""
    if settings.intent_mode != "agent" or settings.agent_replies != "model" or settings.model_provider != "ollama":
        return None
    from app.agent.telling import ModelComposer
    return ModelComposer(_model(settings, settings.reply_timeout))


def _model(settings: Settings, timeout: float) -> Breaker:
    from app.agent import prompts
    from app.agent.providers import Breaker
    prompts.check()
    telemetry.set_prices(settings.model_prices)
    if settings.model_provider == "gemini":
        from app.agent.gemini import GeminiModel
        model = GeminiModel(settings.gemini_key, settings.gemini_model, timeout, settings.intent_concurrency)
    else:
        from app.agent.local_model import LocalModel
        from app.agent.reading import MODEL_CONTEXT
        model = LocalModel(timeout, settings.intent_concurrency, context=MODEL_CONTEXT)
    logger.info("Prism agent: %s from %s, at most %s s and %s at once", model.model, model.name, timeout, settings.intent_concurrency)
    return Breaker(model)


def _instructions(settings: Settings) -> IntentParser:
    if settings.intent_mode == "rules":
        return RuleIntentParser()
    from app.agent.hybrid import HybridIntentParser
    from app.agent.local_model import MODEL, LocalModel
    logger.info("Prism intents: %s, %s in the local Ollama, at most %s s and %s at once",
                settings.intent_mode, MODEL, settings.intent_timeout, settings.intent_concurrency)
    if settings.intent_mode == "llm_first":
        from app.agent.llm_first import LlmFirstIntentParser
        from app.agent.reading import MODEL_CONTEXT
        return LlmFirstIntentParser(LocalModel(settings.intent_timeout, settings.intent_concurrency, context=MODEL_CONTEXT))
    return HybridIntentParser(LocalModel(settings.intent_timeout, settings.intent_concurrency))


def create_app(settings: Settings | None = None, *, engine: RecommendFn | None = None,
               parser: IntentParser | None = None, store: SessionStore | None = None,
               strategy: Strategy | None = None, new_id: Callable[[str], str] = random_id,
               clock: Callable[[], datetime] = utcnow, library: Library | None = None,
               composer: Composer | None = None, model_uses: Callable[[], ModelUses] | None = None) -> FastAPI:
    """Builds an isolated app. Tests inject the engine, parser, store, id factory, clock, the works to ask about, and
    whoever words the answers.

    `strategy` takes the place of the one that the settings name, for one that has no setting yet. `model_uses` reads the
    decisions about what a model may be given. No setting names such a file yet, so nobody has allowed anything.
    """
    settings = settings or Settings.from_env()
    settings.validate()
    database = catalog = titles = search = None
    checks: Checks = NoChecks()
    clearance = None
    if settings.needs_database:
        # Imported here so that memory mode works without the database packages.
        from app.catalog.clearance import Clearance
        from app.catalog.search import TitleSearch
        from app.catalog.serving import PostgresCatalog
        from app.catalog.shown import Shown
        from app.catalog.titles import Titles
        from app.db import make_engine
        from app.engine.catalog import CatalogEngine
        from app.storage.postgres import PostgreSQLSessionStore
        database = make_engine(settings.database_url)
        if settings.storage == "postgres":
            store = store or PostgreSQLSessionStore(database)
        if settings.catalog == "postgres":
            catalog, titles = PostgresCatalog(database), Titles(database)
            search = TitleSearch(database, catalog)
        # Also without the catalogue in PostgreSQL: a session may still have lists from when there was one.
        checks = shown = Shown(database, catalog and catalog.book)
        clearance = Clearance(database, shown, model_uses)
    sessions = store or InMemorySessionStore()
    personalized = settings.personalization != "off" and not engine
    if strategy and not personalized:
        raise ValueError("a ranking strategy has no effect without personalisation")
    exclusions = Exclusions(settings.skip_ttl, clock, liked=personalized)
    identity = ServingIdentity("injected") if engine else describe_engine(settings.engine)
    config, personal = exclusions.revision, None
    if personalized:
        from app.personalization.engine import PersonalizedEngine
        from app.personalization.strategies import STRATEGIES
        strategy = strategy or STRATEGIES[settings.personalization]()
        personal = PersonalizedEngine(catalog, strategy=strategy)
        if settings.personalization == "semantic":
            from app.catalog.semantic import SemanticRetrieval
            from app.db.embeddings import EmbeddingSpace
            personal = PersonalizedEngine(catalog, SemanticRetrieval(database, catalog), EmbeddingSpace(
                settings.embedding_model, settings.embedding_version, settings.embedding_dimension), strategy=strategy)
        config += f";{personal.revision}"
    recommend_fn = engine or personal or (CatalogEngine(catalog) if catalog else load_engine(settings.engine))
    adapter = EngineAdapter(recommend_fn, replace(identity, config_revision=config), personal=personal is not None,
                            over_catalog=catalog is not None and not engine)
    if library is None:
        library = CatalogLibrary(catalog) if catalog else MediaLibrary(tuple) if engine else bundled(settings.engine)
    explainer = Explainer(catalog, personal)
    toolbox = Toolbox(adapter, exclusions, Sources(library, explainer))
    parser, composer = parser or make_parser(settings), composer or make_composer(settings)
    agent = Agent(parser, toolbox, new_id, composer=composer, takes_english=settings.intent_mode != "rules", clearance=clearance)
    service = PrismService(sessions, agent, toolbox, new_id, search, explainer, clock, checks)
    logger.info("Prism engine: %s, catalogue: %s, storage: %s, %s", identity.engine,
                settings.catalog, settings.storage, personal.revision if personal else "personalization=off")

    def check() -> None:
        sessions.check()
        if catalog:
            catalog.check()

    def handle(request: Request, include: list[str] | None, action: Callable[[str | None], Reply]) -> JSONResponse:
        with telemetry.request(request.url.path):
            # An unknown token is never adopted: the service answers with a new one instead.
            sent = request.cookies.get(COOKIE)
            token, answer = action(sent)
            return reply(sent, token, answer.to_wire(include_feedback="feedback" in (include or ()),
                                                     include_agent="agent" in (include or ())))

    def reply(sent: str | None, token: str | None, body: dict[str, Any]) -> JSONResponse:
        response = JSONResponse(body, headers={"Cache-Control": "no-store"})
        if token != sent:
            response.set_cookie(COOKIE, token, path=PREFIX, httponly=True,
                                samesite="lax", secure=settings.cookie_secure)
        return response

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
        return handle(request, include, lambda token: service.chat(token, body))

    @router.post("/recommend", response_model=StateResponse, responses=errors)
    def recommend(request: Request, body: RecommendRequest, include: Include = None):
        return handle(request, include, lambda token: service.recommend(token, body))

    @router.post("/feedback", response_model=FeedbackResponse, responses=errors)
    def feedback(request: Request, body: Annotated[FeedbackRequest, Body()], include: Include = None):
        return handle(request, include, lambda token: service.feedback(token, body))

    # The rest is not in contracts/ yet: docs/agent/phase4-api-proposal.md. Neither of these two changes a session.
    @router.post("/search", response_model=SearchResponse,
                 responses={status: errors[status] for status in (422, 503)})
    def find(request: Request, body: SearchRequest):
        with telemetry.measured("search") as line:
            sent = request.cookies.get(COOKIE)
            token, found = service.search(sent, body)
            line.update(domain=body.domain, locale=body.locale, returned=len(found["items"]),
                        more=found["next_cursor"] is not None)
            return reply(sent, token, found)

    @router.post("/explanations", response_model=ExplanationResponse, responses=errors)
    def explain(request: Request, body: ExplanationRequest, include: Extras = None):
        with telemetry.measured("explanation") as line:
            sent = request.cookies.get(COOKIE)
            # The page of the 4.1 trial asks with a header.
            compare = "comparison" in (include or ()) or request.headers.get("prefer") == "include-comparison"
            found = service.explain(sent, body, compare=compare, prose="prose" in (include or ()))
            line.update(category=found["category"])
            if said := found.get("prose"):
                line.update(viewing=said["viewing"]["source"] if said["viewing"] else None)
            return reply(sent, sent, found)

    # It neither reads nor starts a session, and it fails on its own: the lists above do not need it. No other
    # catalogue than the one in PostgreSQL has localized titles.
    @router.post("/presentations/lookup", response_model=LookupResponse,
                 responses={status: errors[status] for status in (422, 503)})
    def lookup(body: LookupRequest, response: Response):
        response.headers["Cache-Control"] = "no-store"  # A permission may be taken back at any time.
        return {"items": titles.lookup(body.item_keys) if titles else []}

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        # Refuse to start on a missing or outdated database rather than fail on the first request.
        await run_in_threadpool(check)
        if catalog:
            await run_in_threadpool(catalog.warn_if_empty)
            # The server takes no requests before this is done, so once /healthz answers, the first one is fast.
            await run_in_threadpool(catalog.preload)
            await run_in_threadpool(titles.warn_if_missing)
        if personal:
            await run_in_threadpool(personal.check)
        if catalog:
            # The catalogue stays in memory for good. To look through it for garbage again and again takes up to
            # 50 ms each time, in the middle of a request.
            gc.collect()
            gc.freeze()
        yield
        gc.unfreeze()
        sessions.close()
        if database:
            database.dispose()

    app = FastAPI(title="Prism API", version="2", lifespan=lifespan)
    app.include_router(router)

    # For operators, so it is outside the shared contract and its OpenAPI document.
    @app.get("/healthz", include_in_schema=False)
    def healthz():
        try:
            check()
        except Exception as exc:
            logger.error("Health check failed: %s", exc)
            raise ServiceUnavailable() from None
        return {"status": "ok"}

    install_error_handlers(app)
    app.add_middleware(telemetry.Arrival)
    app.state.database = database
    app.state.service = service  # For app/visibility.py, which is no part of this application.
    return app


app = create_app()
