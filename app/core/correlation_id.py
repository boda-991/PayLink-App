# app/core/correlation_id.py
import time
import uuid

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request

from app.core.logger import correlation_id_var, logger


class CorrelationIdMiddleware(BaseHTTPMiddleware):
    """Give every request a correlation id and log its result.

    Reuses the client's X-Correlation-ID header when sent (so one
    trace can span services); otherwise generates a UUID. The id is
    stored on request.state, set in the logger's context variable
    (so every log line of this request carries it), and echoed back
    in the response header. Every completed request is logged with
    its method, path, status code, and duration.
    """

    async def dispatch(self, request: Request, call_next):
        correlation_id = request.headers.get("x-correlation-id") or str(uuid.uuid4())
        request.state.correlation_id = correlation_id
        token = correlation_id_var.set(correlation_id)
        started_at = time.perf_counter()

        try:
            response = await call_next(request)
            duration_ms = round((time.perf_counter() - started_at) * 1000, 2)
            metadata = {
                "method": request.method,
                "path": request.url.path,
                "statusCode": response.status_code,
                "durationMs": duration_ms,
            }

            if response.status_code >= 400:
                logger.error("Request failed", metadata)
            else:
                logger.info("Request completed", metadata)

            response.headers["X-Correlation-ID"] = correlation_id
            return response
        except Exception as exc:
            duration_ms = round((time.perf_counter() - started_at) * 1000, 2)
            logger.error(
                exc,
                {
                    "method": request.method,
                    "path": request.url.path,
                    "durationMs": duration_ms,
                },
            )
            raise
        finally:
            correlation_id_var.reset(token)
