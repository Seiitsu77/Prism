"""Domain errors and their mapping to the contract's error envelope."""
from __future__ import annotations

import logging

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException

logger = logging.getLogger("prism")


class PrismError(Exception):
    status = 500
    code = "INTERNAL_ERROR"
    message = "服务内部错误"

    def __init__(self, message: str | None = None) -> None:
        super().__init__(message or self.message)
        self.message = message or self.message


class StaleState(PrismError):
    status, code, message = 409, "STALE_STATE", "请刷新当前列表"


class IdempotencyConflict(PrismError):
    status, code, message = 409, "IDEMPOTENCY_CONFLICT", "该请求编号已用于其他内容"


class SnapshotNotFound(PrismError):
    status, code, message = 404, "SNAPSHOT_NOT_FOUND", "列表快照不存在"


class EventNotFound(PrismError):
    status, code, message = 404, "EVENT_NOT_FOUND", "该反馈不存在或已撤销"


class SearchNotFound(PrismError):
    """Unknown, expired and somebody else's are the same answer, so nothing leaks."""
    status, code, message = 404, "SEARCH_NOT_FOUND", "搜索结果已失效，请重新搜索"


class ItemUnavailable(PrismError):
    """Withdrawn, no longer permitted, or without a name in this language, since it was shown."""
    status, code, message = 404, "ITEM_UNAVAILABLE", "这部作品现在不能展示，请刷新后再看"


class InvalidRequest(PrismError):
    status, code, message = 422, "INVALID_REQUEST", "参数不合法"


class ServiceUnavailable(PrismError):
    status, code, message = 503, "SERVICE_UNAVAILABLE", "服务暂时不可用，请稍后重试"


class ModelUnavailable(ServiceUnavailable):
    """The intent parser failed, timed out or produced an invalid intent."""


class EngineUnavailable(ServiceUnavailable):
    """The recommendation engine failed or broke its output contract."""


class CatalogUnavailable(ServiceUnavailable):
    """The catalogue could not be read for a list. An empty one would look as if nothing fitted."""
    message = "片库暂时读不出来，列表和条件都没有改动，请稍后重试"


class StorageUnavailable(ServiceUnavailable):
    """The database is down, overloaded or too slow. Nothing was written, or a retry will tell."""


class Ended(ServiceUnavailable):
    """Something that a request goes by may not be used any more. The request starts over, so that nobody gets to see
    this: app/service.py."""


def _envelope(status: int, code: str, message: str, headers: dict[str, str] | None = None) -> JSONResponse:
    return JSONResponse({"error": {"code": code, "message": message}}, status, headers)


def install_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(PrismError)
    async def prism_error(_: Request, exc: PrismError) -> JSONResponse:
        return _envelope(exc.status, exc.code, exc.message)

    @app.exception_handler(RequestValidationError)
    async def validation_error(_: Request, exc: RequestValidationError) -> JSONResponse:
        # Name the offending fields only. Echoing input could leak conversation text.
        fields = sorted({".".join(str(p) for p in e["loc"] if p != "body") for e in exc.errors()} - {""})
        detail = f"{InvalidRequest.message}：{'、'.join(fields)}" if fields else InvalidRequest.message
        return _envelope(InvalidRequest.status, InvalidRequest.code, detail)

    @app.exception_handler(HTTPException)
    async def http_error(_: Request, exc: HTTPException) -> JSONResponse:
        code, message = {
            404: ("NOT_FOUND", "接口不存在"),
            405: ("METHOD_NOT_ALLOWED", "请求方法不支持"),
        }.get(exc.status_code, ("HTTP_ERROR", "请求无法处理"))
        return _envelope(exc.status_code, code, message, exc.headers)

    @app.exception_handler(Exception)
    async def unexpected(_: Request, exc: Exception) -> JSONResponse:
        return _envelope(PrismError.status, PrismError.code, PrismError.message)
