import sys

from src.cache.redis_client import RedisClient
from src.config.settings import get_settings
from src.core.logger import AppLogger
from src.db.base import CollectionInitialiser
from src.db.session import MongoDBClient
from src.services.worker import DocumentWorker

logger = AppLogger.get(__name__)


def main() -> None:
    settings = get_settings()
    AppLogger.configure(settings.LOG_LEVEL)

    # MongoDB required; worker exits without it.
    try:
        MongoDBClient.initialise(
            uri=settings.MONGODB_URI,
            max_pool_size=settings.MONGODB_MAX_POOL_SIZE,
            connect_timeout_ms=settings.MONGODB_CONNECT_TIMEOUT_MS,
        )
    except Exception as exc:
        logger.error("MongoDB connection failed — worker cannot start", extra={"error": str(exc)})
        sys.exit(1)

    db = MongoDBClient.get_instance().get_database(settings.MONGODB_DB_NAME)
    CollectionInitialiser(db).init_all()

    # Redis optional; worker degrades gracefully without it.
    redis_conn = None
    try:
        RedisClient.initialise(
            url=settings.REDIS_URL,
            max_connections=settings.REDIS_MAX_CONNECTIONS,
            socket_timeout=settings.REDIS_SOCKET_TIMEOUT,
            connect_timeout=settings.REDIS_CONNECT_TIMEOUT,
        )
        redis_instance = RedisClient.get_instance()
        if redis_instance is not None:
            redis_conn = redis_instance.get_connection()
    except Exception as exc:
        logger.warning("Redis unavailable — running in degraded mode", extra={"error": str(exc)})

    logger.info("Worker starting", extra={"version": settings.APP_VERSION})

    try:
        DocumentWorker(db, redis_conn, settings).run()
    finally:
        MongoDBClient.close()
        RedisClient.close()
        logger.info("Worker shutdown complete")


if __name__ == "__main__":
    main()
