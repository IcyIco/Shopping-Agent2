from contextlib import AsyncExitStack, asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from app.api.auth import login, register, router as auth_router
from app.api.orders import router as orders_router
from app.core.security import AccessTokens
from app.api.catalog import router as catalog_router
from app.api.health import router as health_router
from app.core.config import PROJECT_ROOT, Settings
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
    application.state.access_tokens = AccessTokens(config)
    application.include_router(auth_router)
    application.include_router(orders_router)

    @application.exception_handler(RequestValidationError)
    async def validation_error(request: Request, exc: RequestValidationError):
        if request.scope.get("endpoint") in (register, login):
            # FastAPI's default error body can contain the original password or input object.
            errors = [{key: err[key] for key in ("loc", "type", "msg")} for err in exc.errors()]
            return JSONResponse({"detail": errors}, status_code=422)
        return await request_validation_exception_handler(request, exc)

    application.include_router(health_router)
    application.include_router(catalog_router)
    application.mount("/media/catalog", StaticFiles(directory=PROJECT_ROOT / "data" / "media" / "catalog", check_dir=False), name="catalog-media")
    return application
