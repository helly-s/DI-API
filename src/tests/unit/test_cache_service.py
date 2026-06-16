import fakeredis
import pytest

from src.config.settings import Settings
from src.services.cache_service import CacheService


@pytest.fixture
def redis():
    return fakeredis.FakeRedis(decode_responses=True)


@pytest.fixture
def settings():
    return Settings(
        MONGODB_URI="mongodb://localhost:27017",
        REDIS_URL="redis://localhost:6379/0",
        CACHE_SUMMARY_TTL=86400,
    )


class TestCacheService:
    def test_get_returns_none_on_cache_miss(self, redis, settings):
        svc = CacheService(redis, settings)
        assert svc.get_cached_summary("nonexistent_hash") is None

    def test_set_and_get_roundtrip(self, redis, settings):
        svc = CacheService(redis, settings)
        svc.set_cached_summary("abc123", "The summary text", word_count=50)
        result = svc.get_cached_summary("abc123")
        assert result is not None
        assert result["summary"] == "The summary text"
        assert result["word_count"] == 50

    def test_cached_value_has_ttl(self, redis, settings):
        svc = CacheService(redis, settings)
        svc.set_cached_summary("hash_ttl", "summary", word_count=10)
        ttl = redis.ttl("cache:summary:hash_ttl")
        assert ttl > 0

    def test_acquire_lock_returns_true_first_caller(self, redis, settings):
        svc = CacheService(redis, settings)
        assert svc.acquire_submit_lock("lock_hash") is True

    def test_acquire_lock_returns_false_second_caller(self, redis, settings):
        svc = CacheService(redis, settings)
        svc.acquire_submit_lock("dup_hash")
        assert svc.acquire_submit_lock("dup_hash") is False

    def test_release_lock_allows_reacquire(self, redis, settings):
        svc = CacheService(redis, settings)
        svc.acquire_submit_lock("rel_hash")
        svc.release_submit_lock("rel_hash")
        assert svc.acquire_submit_lock("rel_hash") is True

    def test_graceful_degradation_when_redis_is_none(self, settings):
        svc = CacheService(None, settings)
        assert svc.get_cached_summary("hash") is None
        svc.set_cached_summary("hash", "summary", word_count=5)   # must not raise
        assert svc.acquire_submit_lock("hash") is True             # fail-open
        svc.release_submit_lock("hash")                            # must not raise