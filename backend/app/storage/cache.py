from redis.asyncio import Redis

from app.core.config import Settings


def create_cache(config: Settings) -> Redis:
    if config.redis_password is None:
        raise ValueError("Redis password is required")
    return Redis(
        host=config.redis_host, port=config.redis_port,
        password=config.redis_password.get_secret_value(), decode_responses=True,
        socket_connect_timeout=config.dependency_timeout, socket_timeout=config.dependency_timeout,
    )
