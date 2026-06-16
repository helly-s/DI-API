import fakeredis
import pytest

from src.config.settings import Settings
from src.core.exceptions import RateLimitExceededException
from src.services.rate_limit_service import RateLimitService


@pytest.fixture
def redis():
    return fakeredis.FakeRedis(decode_responses=True, lua_enabled=True)


@pytest.fixture
def settings():
    return Settings(
        MONGODB_URI="mongodb://localhost:27017",
        REDIS_URL="redis://localhost:6379/0",
        RATE_LIMIT_MAX_CONCURRENT=3,
        RATE_LIMIT_KEY_TTL=3600,
    )


class TestRateLimitService:
    def test_allows_first_submission(self, redis, settings):
        svc = RateLimitService(redis, settings)
        svc.check_and_increment("user_1")  # should not raise

    def test_allows_up_to_max_concurrent(self, redis, settings):
        svc = RateLimitService(redis, settings)
        svc.check_and_increment("user_2")
        svc.check_and_increment("user_2")
        svc.check_and_increment("user_2")  # 3rd — still allowed

    def test_raises_when_limit_exceeded(self, redis, settings):
        svc = RateLimitService(redis, settings)
        svc.check_and_increment("user_3")
        svc.check_and_increment("user_3")
        svc.check_and_increment("user_3")
        with pytest.raises(RateLimitExceededException):
            svc.check_and_increment("user_3")  # 4th — must reject

    def test_decrement_allows_new_submission_after_limit(self, redis, settings):
        svc = RateLimitService(redis, settings)
        for _ in range(3):
            svc.check_and_increment("user_4")
        svc.decrement("user_4")
        svc.check_and_increment("user_4")  # should succeed now

    def test_decrement_does_not_go_below_zero(self, redis, settings):
        svc = RateLimitService(redis, settings)
        svc.decrement("user_5")  # decrement when counter doesn't exist
        value = redis.get("ratelimit:user_5")
        assert value is None or int(value) >= 0

    def test_graceful_degradation_when_redis_is_none(self, settings):
        svc = RateLimitService(None, settings)
        svc.check_and_increment("user_6")  # must not raise
        svc.decrement("user_6")            # must not raise