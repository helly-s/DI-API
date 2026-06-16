from pymongo import MongoClient
from pymongo.database import Database

from src.core.exceptions import DatabaseException
from src.core.logger import AppLogger

logger = AppLogger.get(__name__)


class MongoDBClient:

    _instance: "MongoDBClient | None" = None

    def __init__(self, uri: str, max_pool_size: int, connect_timeout_ms: int) -> None:
        self._client: MongoClient = MongoClient(
            uri,
            maxPoolSize=max_pool_size,
            serverSelectionTimeoutMS=connect_timeout_ms,
            connectTimeoutMS=connect_timeout_ms,
        )
        # Verify connectivity immediately — fail fast at startup.
        self._client.admin.command("ping")
        logger.info("MongoDB connected", extra={"uri": uri})

    @classmethod
    def initialise(cls, uri: str, max_pool_size: int, connect_timeout_ms: int) -> "MongoDBClient":
        if cls._instance is None:
            cls._instance = cls(uri, max_pool_size, connect_timeout_ms)
        return cls._instance

    @classmethod
    def get_instance(cls) -> "MongoDBClient":
        if cls._instance is None:
            raise DatabaseException("MongoDB client is not initialised. Call MongoDBClient.initialise() first.")
        return cls._instance

    @classmethod
    def close(cls) -> None:
        if cls._instance is not None:
            cls._instance._client.close()
            cls._instance = None
            logger.info("MongoDB connection closed")

    def get_database(self, db_name: str) -> Database:
        return self._client[db_name]
