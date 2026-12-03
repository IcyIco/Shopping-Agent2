from contextlib import AsyncExitStack, asynccontextmanager

from fastapi import FastAPI

from app.api.health import router as health_router
from app.core.config import Settings
from app.storage.cache import create_cache
from app.storage.database import create_database


def create_app(config: Settings) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        async with AsyncExitStack() as stack:
            engine, sessions = create_database(config)
            stack.push_async_callback(engine.dispose)
            cache = create_cache(config)
            stack.push_async_callback(cache.aclose)
            app.state.sessions = sessions
            app.state.cache = cache
            app.state.dependency_timeout = config.dependency_timeout
            yield

    application = FastAPI(title=config.app_name, lifespan=lifespan)
    application.include_router(health_router)
    return application
