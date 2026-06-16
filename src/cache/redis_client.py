import redis
from redis import ConnectionPool, Redis

from src.core.logger import AppLogger

logger = AppLogger.get(__name__)


class RedisClient:

    _instance: "RedisClient | None" = None

    def __init__(self, url: str, max_connections: int, socket_timeout: float, connect_timeout: float) -> None:
        self._pool: ConnectionPool = ConnectionPool.from_url(
            url,
            max_connections=max_connections,
            socket_timeout=socket_timeout,
            socket_connect_timeout=connect_timeout,
            decode_responses=True,
        )
        # Verify connectivity immediately — fail fast at startup.
        Redis(connection_pool=self._pool).ping()
        logger.info("Redis pool initialised", extra={"url": url})

    @classmethod
    def initialise(cls, url: str, max_connections: int, socket_timeout: float, connect_timeout: float) -> "RedisClient":
        if cls._instance is None:
            cls._instance = cls(url, max_connections, socket_timeout, connect_timeout)
        return cls._instance

    @classmethod
    def get_instance(cls) -> "RedisClient | None":
        return cls._instance

    @classmethod
    def close(cls) -> None:
        if cls._instance is not None:
            cls._instance._pool.disconnect()
            cls._instance = None
            logger.info("Redis pool closed")

    def get_connection(self) -> Redis:
        # Do NOT call .close() on the returned client — it shares the pool.
        return Redis(connection_pool=self._pool)

    def ping(self) -> bool:
        try:
            return self.get_connection().ping()
        except redis.RedisError:
            return False
