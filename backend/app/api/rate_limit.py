from fastapi import HTTPException
from redis.exceptions import RedisError

from app.core.telemetry import event

WINDOW = """
local n = redis.call('INCR', KEYS[1])
if n == 1 then redis.call('EXPIRE', KEYS[1], 60) end
return {n, redis.call('TTL', KEYS[1])}
"""


async def check_chat_limit(cache, owner, limit):
    try:
        count, ttl = await cache.eval(WINDOW, 1, f"shopping:limit:chat:{owner}")
    except (RedisError, OSError):
        event("chat_limit", status="unavailable")
        raise HTTPException(503, "导购暂时繁忙，请稍后重试", headers={"Retry-After": "5"}) from None
    if count > limit:
        event("chat_limit", status="limited")
        raise HTTPException(429, "提问过于频繁，请稍后重试", headers={"Retry-After": str(max(1, ttl))})
