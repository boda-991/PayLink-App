# app/core/cache/redis_client.py
import time

import redis

from app.core.logger import logger


class RedisConnectionProvider:
    """Cache provider backed by Redis, with an in-memory fallback.

    If Redis is unreachable at startup (e.g. not in docker-compose
    yet), the app keeps running on a local dict and logs a warning
    instead of crashing. Same get/set/delete shape either way.
    """

    def __init__(self, host: str, port: int, password: str | None = None, client=None):
        self._memory: dict[str, tuple[str, float]] = {}
        self._client = client or redis.Redis(
            host=host,
            port=port,
            password=password or None,
            decode_responses=True,
            socket_connect_timeout=2,
        )
        try:
            self._client.ping()
            self._use_redis = True
            logger.info("Redis connected", {"host": host, "port": port})
        except Exception as exc:
            self._use_redis = False
            logger.error(exc, {"fallback": "in-memory cache"})

    def set(self, key: str, value: str, ttl: int) -> None:
        if self._use_redis:
            self._client.set(key, value, ex=ttl)
        else:
            self._memory[key] = (value, time.monotonic() + ttl)

    def get(self, key: str) -> str | None:
        if self._use_redis:
            return self._client.get(key)
        item = self._memory.get(key)
        if item is None:
            return None
        value, expires_at = item
        if time.monotonic() > expires_at:
            del self._memory[key]
            return None
        return value

    def delete(self, key: str) -> None:
        if self._use_redis:
            self._client.delete(key)
        else:
            self._memory.pop(key, None)