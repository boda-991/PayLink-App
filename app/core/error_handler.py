# app/core/error_handler.py
from fastapi import FastAPI, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.core.errors import AppError
from app.core.logger import logger


def _error_response(status_code: int, message: str, **extra) -> JSONResponse:
    body = {"statusCode": status_code, "status": "error", "message": message}
    body.update(extra)
    return JSONResponse(status_code=status_code, content=body)


def _log_error(request: Request, exc: Exception) -> None:
    # The correlation id is added by the logger automatically
    # (CorrelationIdMiddleware sets it for the whole request).
    logger.error(
        exc,
        {
            "method": request.method,
            "path": request.url.path,
        },
    )


def register_error_handlers(app: FastAPI) -> None:
    """One place that turns every error into the same JSON shape:
    {statusCode, status: "error", message} — same as the TS handler.
    """

    @app.exception_handler(AppError)
    async def app_error_handler(request: Request, exc: AppError):
        _log_error(request, exc)
        message = exc.message if exc.is_operational else "Internal Server Error"
        return _error_response(exc.status_code, message)

    # Starlette's HTTPException (FastAPI's is a subclass of it), so this
    # also catches routing 404s, which Starlette raises itself.
    @app.exception_handler(StarletteHTTPException)
    async def http_exception_handler(request: Request, exc: StarletteHTTPException):
        _log_error(request, exc)
        return _error_response(exc.status_code, str(exc.detail))

    @app.exception_handler(RequestValidationError)
    async def validation_error_handler(request: Request, exc: RequestValidationError):
        _log_error(request, exc)
        return _error_response(
            422, "Validation failed", errors=jsonable_encoder(exc.errors())
        )

    @app.exception_handler(Exception)
    async def unhandled_error_handler(request: Request, exc: Exception):
        # A bug, not an expected error: log the traceback, leak nothing.
        _log_error(request, exc)
        return _error_response(500, "Internal Server Error")