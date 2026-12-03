from redis.asyncio import Redis
from redis.exceptions import RedisError

from app.core.config import Settings


def create_cache(config: Settings) -> Redis:
    if config.redis_password is None:
        raise ValueError("Redis password is required")
    return Redis(
        host=config.redis_host, port=config.redis_port,
        password=config.redis_password.get_secret_value(), decode_responses=True,
        socket_connect_timeout=config.dependency_timeout, socket_timeout=config.dependency_timeout,
    )


async def read_cached(cache, key, decode):
    if cache is not None:
        try:
            value = await cache.get(key)
            return decode(value) if value is not None else None
        except (RedisError, ValueError, TypeError):
            pass
    return None


async def write_cached(cache, key, value, ttl):
    if cache is not None:
        try:
            await cache.set(key, value, ex=ttl)
        except RedisError:
            pass
