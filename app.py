from contextlib import asynccontextmanager
from typing import AsyncIterator

from fastapi import FastAPI

from src.cache.redis_client import RedisClient
from src.config.settings import get_settings
from src.core.exception_handlers import ExceptionHandlerRegistry
from src.core.logger import AppLogger
from src.db.base import CollectionInitialiser
from src.db.session import MongoDBClient
from src.middleware.logging import RequestLoggingMiddleware
from src.routes.v1.router import router

logger = AppLogger.get(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings = get_settings()

    AppLogger.configure(settings.LOG_LEVEL)

    MongoDBClient.initialise(
        uri=settings.MONGODB_URI,
        max_pool_size=settings.MONGODB_MAX_POOL_SIZE,
        connect_timeout_ms=settings.MONGODB_CONNECT_TIMEOUT_MS,
    )
    db = MongoDBClient.get_instance().get_database(settings.MONGODB_DB_NAME)
    CollectionInitialiser(db).init_all()

    try:
        RedisClient.initialise(
            url=settings.REDIS_URL,
            max_connections=settings.REDIS_MAX_CONNECTIONS,
            socket_timeout=settings.REDIS_SOCKET_TIMEOUT,
            connect_timeout=settings.REDIS_CONNECT_TIMEOUT,
        )
    except Exception as exc:
        logger.warning("Redis unavailable at startup — running in degraded mode", extra={"error": str(exc)})

    logger.info("Application startup complete", extra={"version": settings.APP_VERSION})
    yield

    MongoDBClient.close()
    RedisClient.close()
    logger.info("Application shutdown complete")


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title=settings.APP_NAME,
        version=settings.APP_VERSION,
        contact={
            "name": "Document Insights API",
            "email": "helly.soni@simformsolutions.com",
        },
        openapi_tags=[
            {
                "name": "documents",
                "description": "Submit documents for summarisation and retrieve processing status.",
            },
            {
                "name": "health",
                "description": "MongoDB and Redis connectivity status.",
            },
        ],
        lifespan=lifespan,
        docs_url="/docs",
        redoc_url="/redoc",
    )
    app.add_middleware(RequestLoggingMiddleware)
    ExceptionHandlerRegistry.register(app)
    app.include_router(router)
    return app


app = create_app()
