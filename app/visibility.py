"""Which earlier replies of the assistant may still stand on a page: a proposal to try out, and no part of the application.

`create_app` does not have this route, no setting turns it on, and contracts/ does not know it. Tests add it to an app of
their own with `add_to`. To try it with a page on this computer, everything else being as in app/main.py:

    python -m uvicorn app.visibility:local --factory --host 127.0.0.1 --port 8000

docs/agent/chat-visibility.md
"""
from __future__ import annotations

from typing import Annotated

from fastapi import FastAPI, Request, Response
from pydantic import BaseModel, ConfigDict, Field, field_validator

from app import telemetry
from app.main import COOKIE, PREFIX, create_app
from app.schemas import ErrorResponse, Identifier

PATH = f"{PREFIX}/chat/visibility"
MOST = 50


class VisibilityRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    request_ids: Annotated[tuple[Identifier, ...], Field(min_length=1, max_length=MOST)]

    @field_validator("request_ids")
    @classmethod
    def _different(cls, ids: tuple[str, ...]) -> tuple[str, ...]:
        if len({*ids}) < len(ids):
            raise ValueError("each id once")
        return ids


class VisibilityResponse(BaseModel):
    visible_request_ids: list[str] = Field(description="仍可展示的回复，按请求里的顺序。其余的不说明原因")


def add_to(app: FastAPI) -> FastAPI:
    """`app` comes from `create_app`, and the route goes by the same sessions and permissions."""
    service = app.state.service

    # `def`, as in app/main.py, so that it runs in the thread pool.
    @app.post(PATH, response_model=VisibilityResponse, responses={status: {"model": ErrorResponse} for status in (422, 503)})
    def visibility(request: Request, body: VisibilityRequest, response: Response):
        with telemetry.measured("visibility") as line:
            visible = service.visible(request.cookies.get(COOKIE), body.request_ids)
            line.update(asked=len(body.request_ids), visible=len(visible))
        response.headers["Cache-Control"] = "no-store"  # A permission may be taken back at any time.
        return {"visible_request_ids": visible}

    return app


def local() -> FastAPI:
    return add_to(create_app())
