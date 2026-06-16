import redis as redis_lib
from redis import Redis

from src.config.settings import Settings
from src.core.exceptions import RateLimitExceededException
from src.core.logger import AppLogger

logger = AppLogger.get(__name__)

# Lua script: atomic read-check-increment prevents TOCTOU race.
# Returns -1 when at the limit, otherwise the new counter value.
_INCR_SCRIPT = """
local current = redis.call('GET', KEYS[1])
local max = tonumber(ARGV[1])
local count = tonumber(current) or 0
if count >= max then
    return -1
end
local new_val = redis.call('INCR', KEYS[1])
redis.call('EXPIRE', KEYS[1], ARGV[2])
return new_val
"""


class RateLimitService:

    def __init__(self, redis_conn: Redis | None, settings: Settings) -> None:
        self._redis = redis_conn
        self._max = settings.RATE_LIMIT_MAX_CONCURRENT
        self._ttl = settings.RATE_LIMIT_KEY_TTL

    @staticmethod
    def _key(user_id: str) -> str:
        return f"ratelimit:{user_id}"

    def check_and_increment(self, user_id: str) -> None:
        if self._redis is None:
            logger.warning("Redis unavailable — rate limit bypassed", extra={"user_id": user_id})
            return

        try:
            result = self._redis.eval(
                _INCR_SCRIPT, 1, self._key(user_id), str(self._max), str(self._ttl)
            )
            if result == -1:
                raise RateLimitExceededException(
                    f"User '{user_id}' already has {self._max} documents in "
                    "queued or processing state. Please wait for existing jobs to complete."
                )
        except RateLimitExceededException:
            raise
        except redis_lib.RedisError as exc:
            logger.warning(
                "Redis error during rate limit check — bypassing",
                extra={"user_id": user_id, "error": str(exc)},
            )

    def decrement(self, user_id: str) -> None:
        if self._redis is None:
            return
        try:
            key = self._key(user_id)
            current = self._redis.get(key)
            if current is not None and int(current) > 0:
                self._redis.decr(key)
        except redis_lib.RedisError as exc:
            logger.warning(
                "Redis error during rate limit decrement",
                extra={"user_id": user_id, "error": str(exc)},
            )
