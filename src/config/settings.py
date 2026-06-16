from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    # App
    APP_NAME: str = "Document Insights API"
    APP_VERSION: str = "1.0.0"
    DEBUG: bool = False
    LOG_LEVEL: str = "INFO"

    # MongoDB
    MONGODB_URI: str = "mongodb://localhost:27017"
    MONGODB_DB_NAME: str = "di_api"
    MONGODB_COLLECTION_DOCUMENTS: str = "documents"
    MONGODB_MAX_POOL_SIZE: int = 10
    MONGODB_MIN_POOL_SIZE: int = 2
    MONGODB_CONNECT_TIMEOUT_MS: int = 5000

    # Redis
    REDIS_URL: str = "redis://localhost:6379/0"
    REDIS_MAX_CONNECTIONS: int = 20
    REDIS_SOCKET_TIMEOUT: float = 1.0
    REDIS_CONNECT_TIMEOUT: float = 1.0

    # Rate Limiting
    RATE_LIMIT_MAX_CONCURRENT: int = 3
    RATE_LIMIT_KEY_TTL: int = 3600

    # Cache
    CACHE_SUMMARY_TTL: int = 86400  # 24 hours

    # Server
    HOST: str = "127.0.0.1"
    PORT: int = 8000

    # Worker
    WORKER_POLL_INTERVAL: float = 1.0
    WORKER_MIN_PROCESSING_DELAY: float = 10.0
    WORKER_MAX_PROCESSING_DELAY: float = 30.0
    WORKER_FAILURE_RATE: float = 0.10
    WORKER_MAX_RETRIES: int = 3
    WORKER_RETRY_BASE_DELAY: float = 2.0
    WORKER_MAX_CONCURRENT_JOBS: int = 5

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=True,
        extra="ignore",
    )


@lru_cache
def get_settings() -> Settings:
    return Settings()
