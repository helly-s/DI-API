from enum import StrEnum


class DocumentStatus(StrEnum):
    QUEUED = "queued"
    PROCESSING = "processing"
    COMPLETED = "completed"
    FAILED = "failed"


ACTIVE_STATUSES: frozenset[str] = frozenset({
    DocumentStatus.QUEUED,
    DocumentStatus.PROCESSING,
})

# Redis key prefixes — each concern lives in its own namespace
REDIS_RATE_LIMIT_PREFIX = "ratelimit"
REDIS_CACHE_PREFIX = "cache:summary"
REDIS_LOCK_PREFIX = "lock:submit"
