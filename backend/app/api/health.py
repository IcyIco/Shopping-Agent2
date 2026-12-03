import asyncio
from collections.abc import Awaitable, Callable
from typing import Literal

from fastapi import APIRouter, Request, Response
from pydantic import BaseModel
from asyncpg import InterfaceError, PostgresError
from redis.exceptions import RedisError
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

router = APIRouter(tags=["运行状态"])


class Readiness(BaseModel):
    status: Literal["ready", "unavailable"]
    dependencies: dict[str, Literal["ok", "unavailable"]]


@router.get("/health", summary="检查进程存活状态")
async def health() -> dict[str, str]:
    return {"status": "ok"}


@router.get("/ready", summary="检查 PostgreSQL 和 Redis 可用性", responses={503: {"model": Readiness}})
async def ready(request: Request, response: Response) -> Readiness:
    state = request.app.state

    async def postgres() -> bool:
        async with state.sessions() as session:
            return await session.scalar(text("SELECT 1")) == 1

    async def probe(operation: Callable[[], Awaitable[bool]]) -> Literal["ok", "unavailable"]:
        try:
            async with asyncio.timeout(state.dependency_timeout):
                if await operation():
                    return "ok"
        except (SQLAlchemyError, RedisError, PostgresError, InterfaceError, OSError):
            pass
        return "unavailable"

    pg, redis = await asyncio.gather(probe(postgres), probe(state.cache.ping))
    healthy = pg == redis == "ok"
    response.status_code = 200 if healthy else 503
    return Readiness(status="ready" if healthy else "unavailable",
                     dependencies={"postgres": pg, "redis": redis})
