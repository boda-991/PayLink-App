# app/core/cache/__init__.py
from app.core.cache.redis_client import RedisConnectionProvider
from app.core.config import settings

cache_provider = RedisConnectionProvider(
    host=settings.redis_host,
    port=settings.redis_port,
    password=settings.redis_password,
)