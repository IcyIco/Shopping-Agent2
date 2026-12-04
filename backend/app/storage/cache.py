from redis.asyncio import Redis
from redis.exceptions import RedisError

from app.core.config import Settings
from app.core.telemetry import event


def create_cache(config: Settings) -> Redis:
    if config.redis_password is None:
        raise ValueError("Redis password is required")
    return Redis(
        host=config.redis_host, port=config.redis_port,
        password=config.redis_password.get_secret_value(), decode_responses=True,
        socket_connect_timeout=config.dependency_timeout, socket_timeout=config.dependency_timeout,
    )


async def read_cached(cache, key, decode, family="product"):
    if cache is not None:
        try:
            value = await cache.get(key)
            result = decode(value) if value is not None else None
            event("cache", family=family, status="hit" if result is not None else "miss")
            return result
        except (RedisError, ValueError, TypeError):
            event("cache", family=family, status="unavailable")
    return None


async def write_cached(cache, key, value, ttl):
    if cache is not None:
        try:
            await cache.set(key, value, ex=ttl)
        except RedisError:
            pass
