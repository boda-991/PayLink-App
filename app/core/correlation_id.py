# app/core/correlation_id.py
import uuid

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request

from app.core.logger import correlation_id_var


class CorrelationIdMiddleware(BaseHTTPMiddleware):
    """Give every request a correlation id for tracing logs.

    Reuses the client's X-Correlation-ID header when sent (so one
    trace can span services); otherwise generates a UUID. The id is
    stored on request.state, set in the logger's context variable
    (so every log line of this request carries it), and echoed back
    in the response header.
    """

    async def dispatch(self, request: Request, call_next):
        correlation_id = request.headers.get("x-correlation-id") or str(uuid.uuid4())
        request.state.correlation_id = correlation_id
        token = correlation_id_var.set(correlation_id)
        try:
            response = await call_next(request)
        finally:
            correlation_id_var.reset(token)
        response.headers["X-Correlation-ID"] = correlation_id
        return response