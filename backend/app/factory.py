from contextlib import AsyncExitStack, asynccontextmanager

import httpx
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from app.agent.chat import ChatService
from app.agent.model import DeepSeek
from app.agent.tools import StoreTools
from app.api.chat import router as chat_router
from app.api.shopping import router as shopping_router, shopping_error
from app.services.shopping import Missing, Conflict
from app.api.auth import router as auth_router
from app.api.retrieval import router as retrieval_router
from app.retrieval.index import VectorIndex
from app.retrieval.models import LocalModels
from app.services.retrieval import RetrievalService
from app.api.request_log import RequestLog
from app.api.sessions import router as sessions_router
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
            client = await stack.enter_async_context(httpx.AsyncClient(
                base_url=f"http://{config.qdrant_host}:{config.qdrant_port}", timeout=15, trust_env=False))
            index = VectorIndex(client, f"shopping_{config.app_env}")
            app.state.retrieval = RetrievalService(sessions, cache, index, LocalModels(config.retrieval_model_dir))
            model_client = await stack.enter_async_context(httpx.AsyncClient(timeout=25))
            tools = StoreTools(sessions, cache, app.state.retrieval)
            app.state.chat = ChatService(sessions, DeepSeek(model_client, config), tools)
            app.state.sessions = sessions
            app.state.cache = cache
            app.state.dependency_timeout = config.dependency_timeout
            yield

    application = FastAPI(title=config.app_name, lifespan=lifespan,
                          description="商城和依赖状态可公开查询。本人订单、会话和历史消息使用 Bearer JWT。"
                                      "每个 API 响应的 X-Request-ID 对应服务端请求日志。")
    application.add_middleware(RequestLog)
    application.state.chat_limit = config.chat_requests_per_minute
    application.include_router(sessions_router)
    application.state.access_tokens = AccessTokens(config)
    application.include_router(auth_router)
    application.include_router(orders_router)

    @application.exception_handler(RequestValidationError)
    async def validation_error(request: Request, exc: RequestValidationError):
        errors = [{key: err[key] for key in ("loc", "type", "msg")} for err in exc.errors()]
        return JSONResponse({"detail": errors}, status_code=422)

    application.include_router(health_router)
    application.include_router(catalog_router)
    application.include_router(retrieval_router)
    application.include_router(chat_router)
    application.include_router(shopping_router)
    application.add_exception_handler(Missing, shopping_error)
    application.add_exception_handler(Conflict, shopping_error)
    application.mount("/media/catalog", StaticFiles(directory=PROJECT_ROOT / "data" / "media" / "catalog", check_dir=False), name="catalog-media")
    return application
