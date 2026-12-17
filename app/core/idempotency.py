# app/core/idempotency.py
import hashlib
import json

import redis
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse, Response

from app.core.cache import cache_provider
from app.core.logger import logger


class IdempotencyMiddleware(BaseHTTPMiddleware):
    """BR-14: the same request sent twice must not run twice.

    Applies only to protected path prefixes (payments). Requests
    there must carry an Idempotency-Key header; a repeat with the
    same key replays the stored response (original status + body)
    instead of re-executing. Only successful (2xx) responses are
    stored, so a failed attempt can be retried with the same key.
    Stored in the cache provider (Redis, in-memory fallback).
    """

    def __init__(self, app, protected_prefixes: tuple[str, ...] = (), ttl: int = 3600, provider=None):
        super().__init__(app)
        self.protected_prefixes = protected_prefixes
        self.ttl = ttl
        self.provider = provider or cache_provider

    async def dispatch(self, request: Request, call_next):
        if not self._is_protected(request):
            return await call_next(request)

        idempotency_key = request.headers.get("idempotency-key")
        if not idempotency_key:
            return JSONResponse(
                status_code=400,
                content={
                    "statusCode": 400,
                    "status": "error",
                    "message": "Idempotency key is required",
                },
            )

        scope = json.dumps(
            [
                request.headers.get("authorization"),
                request.headers.get("payment-authorization"),
                hashlib.sha256(await request.body()).hexdigest(),
            ]
        ).encode()
        request_scope = hashlib.sha256(scope).hexdigest()
        key = f"{request.method}:{request.url.path}:{idempotency_key}:{request_scope}"

        try:
            cached = self.provider.get(key)
        except redis.exceptions.RedisError as exc:
            logger.error(exc, {"operation": "idempotency_get"})
            cached = None

        if cached is not None:
            data = json.loads(cached)
            return Response(
                content=data["body"],
                status_code=data["status"],
                media_type="application/json",
            )

        response = await call_next(request)
        body = b"".join([chunk async for chunk in response.body_iterator])

        if 200 <= response.status_code < 300:
            try:
                self.provider.set(
                    key,
                    json.dumps({"status": response.status_code, "body": body.decode()}),
                    self.ttl,
                )
            except redis.exceptions.RedisError as exc:
                logger.error(exc, {"operation": "idempotency_set"})

        return Response(
            content=body,
            status_code=response.status_code,
            headers=dict(response.headers),
            media_type=response.media_type,
            background=response.background,
        )

    def _is_protected(self, request: Request) -> bool:
        if request.method not in ("POST", "PUT", "PATCH"):
            return False
        return any(request.url.path.startswith(p) for p in self.protected_prefixes)