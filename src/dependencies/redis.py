from typing import Annotated

import redis as redis_lib
from fastapi import Depends
from redis import Redis

from src.cache.redis_client import RedisClient
from src.core.logger import AppLogger

logger = AppLogger.get(__name__)


def get_redis() -> Redis | None:
    instance = RedisClient.get_instance()
    if instance is None:
        logger.warning("Redis client not initialised — running in degraded mode")
        return None
    try:
        conn = instance.get_connection()
        conn.ping()
        return conn
    except redis_lib.RedisError as exc:
        logger.warning("Redis unavailable — running in degraded mode", extra={"error": str(exc)})
        return None


RedisDep = Annotated[Redis | None, Depends(get_redis)]
