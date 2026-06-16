import fakeredis
import mongomock
import pytest
from httpx import ASGITransport, AsyncClient

from app import create_app
from src.config.settings import Settings, get_settings
from src.dependencies.db import get_db
from src.dependencies.redis import get_redis


@pytest.fixture(scope="session")
def test_settings() -> Settings:
    return Settings(
        MONGODB_URI="mongodb://localhost:27017",
        MONGODB_DB_NAME="test_di_api",
        REDIS_URL="redis://localhost:6379/0",
        WORKER_MIN_PROCESSING_DELAY=0.0,
        WORKER_MAX_PROCESSING_DELAY=0.0,
        WORKER_FAILURE_RATE=0.0,
    )


@pytest.fixture
def mock_db():
    client = mongomock.MongoClient()
    return client["test_di_api"]


@pytest.fixture
def mock_redis():
    return fakeredis.FakeRedis(decode_responses=True, lua_enabled=True)


@pytest.fixture
async def test_client(mock_db, mock_redis, test_settings):
    application = create_app()
    application.dependency_overrides[get_settings] = lambda: test_settings
    application.dependency_overrides[get_db] = lambda: mock_db
    application.dependency_overrides[get_redis] = lambda: mock_redis
    async with AsyncClient(
        transport=ASGITransport(app=application),
        base_url="http://test",
    ) as client:
        yield client


@pytest.fixture
async def test_client_no_redis(mock_db, test_settings):
    # Redis returns None — exercises degraded mode paths.
    application = create_app()
    application.dependency_overrides[get_settings] = lambda: test_settings
    application.dependency_overrides[get_db] = lambda: mock_db
    application.dependency_overrides[get_redis] = lambda: None
    async with AsyncClient(
        transport=ASGITransport(app=application),
        base_url="http://test",
    ) as client:
        yield client
