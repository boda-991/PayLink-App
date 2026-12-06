# app/core/cache/with_cache.py
import json

import redis
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse, Response

from app.core.cache import cache_provider
from app.core.logger import logger


class WithCacheMiddleware(BaseHTTPMiddleware):
    """Cache-aside for GET responses (e.g. the biller catalog).

    First request runs the handler and stores its JSON body;
    repeats within the TTL are served from cache. Applies only to
    configured path prefixes; only 200 responses are stored.
    """

    def __init__(self, app, cached_prefixes: tuple[str, ...] = (), ttl: int = 3600, provider=None):
        super().__init__(app)
        self.cached_prefixes = cached_prefixes
        self.ttl = ttl
        self.provider = provider or cache_provider

    async def dispatch(self, request: Request, call_next):
        if request.method != "GET" or not self._is_cached_path(request):
            return await call_next(request)

        key = f"{request.method}:{request.url.path}"
        if request.url.query:
            key += f"?{request.url.query}"

        try:
            cached = self.provider.get(key)
        except redis.exceptions.RedisError as exc:
            logger.error(exc, {"operation": "cache_get"})
            cached = None

        if cached is not None:
            return JSONResponse(content=json.loads(cached))

        response = await call_next(request)
        body = b"".join([chunk async for chunk in response.body_iterator])

        if response.status_code == 200:
            try:
                self.provider.set(key, body.decode(), self.ttl)
            except redis.exceptions.RedisError as exc:
                logger.error(exc, {"operation": "cache_set"})

        return Response(
            content=body,
            status_code=response.status_code,
            headers=dict(response.headers),
            media_type=response.media_type,
            background=response.background,
        )

    def _is_cached_path(self, request: Request) -> bool:
        return any(request.url.path.startswith(p) for p in self.cached_prefixes)