import json
from datetime import datetime, timezone

import redis as redis_lib
from redis import Redis

from src.config.settings import Settings
from src.core.logger import AppLogger

logger = AppLogger.get(__name__)


class CacheService:

    def __init__(self, redis_conn: Redis | None, settings: Settings) -> None:
        self._redis = redis_conn
        self._summary_ttl = settings.CACHE_SUMMARY_TTL

    @staticmethod
    def _cache_key(content_hash: str) -> str:
        return f"cache:summary:{content_hash}"

    @staticmethod
    def _lock_key(content_hash: str) -> str:
        return f"lock:submit:{content_hash}"

    def get_cached_summary(self, content_hash: str) -> dict | None:
        if self._redis is None:
            return None
        try:
            raw = self._redis.get(self._cache_key(content_hash))
            if raw:
                return json.loads(raw)
        except (redis_lib.RedisError, json.JSONDecodeError) as exc:
            logger.warning("Cache read error", extra={"error": str(exc)})
        return None

    def set_cached_summary(self, content_hash: str, summary: str, word_count: int) -> None:
        if self._redis is None:
            return
        try:
            payload = json.dumps({
                "summary": summary,
                "word_count": word_count,
                "cached_at": datetime.now(timezone.utc).isoformat(),
            })
            self._redis.set(self._cache_key(content_hash), payload, ex=self._summary_ttl)
        except redis_lib.RedisError as exc:
            logger.warning("Cache write error", extra={"error": str(exc)})

    def acquire_submit_lock(self, content_hash: str) -> bool:
        # Fails open (returns True) when Redis is unavailable — allow submission rather than block.
        if self._redis is None:
            return True
        try:
            result = self._redis.set(self._lock_key(content_hash), "1", nx=True, ex=30)
            return result is not None
        except redis_lib.RedisError as exc:
            logger.warning("Lock acquire error — failing open", extra={"error": str(exc)})
            return True

    def release_submit_lock(self, content_hash: str) -> None:
        if self._redis is None:
            return
        try:
            self._redis.delete(self._lock_key(content_hash))
        except redis_lib.RedisError as exc:
            logger.warning("Lock release error", extra={"error": str(exc)})
