import datetime as dt
from threading import Semaphore
from unittest.mock import MagicMock, patch

import fakeredis
import mongomock
import pytest

from src.config.settings import Settings
from src.services.cache_service import CacheService
from src.services.worker import DocumentWorker, WorkerProcessingError


@pytest.fixture
def settings():
    return Settings(
        MONGODB_URI="mongodb://localhost:27017",
        REDIS_URL="redis://localhost:6379/0",
        WORKER_MIN_PROCESSING_DELAY=0.0,
        WORKER_MAX_PROCESSING_DELAY=0.0,
        WORKER_FAILURE_RATE=0.1,
        WORKER_MAX_RETRIES=3,
        WORKER_RETRY_BASE_DELAY=0.0,
        WORKER_MAX_CONCURRENT_JOBS=2,
    )


@pytest.fixture
def mock_db():
    return mongomock.MongoClient()["test_di_api"]


@pytest.fixture
def mock_redis():
    return fakeredis.FakeRedis(decode_responses=True, lua_enabled=True)


def _seed_doc(db, **overrides) -> object:
    """Insert a queued document and return its inserted _id."""
    defaults = {
        "user_id": "user_1",
        "title": "Test",
        "content": "Some content here",
        "content_hash": "abc123",
        "status": "queued",
        "summary": None,
        "word_count": 3,
        "retry_count": 0,
        "error_message": None,
        "created_at": dt.datetime.now(dt.timezone.utc),
        "updated_at": dt.datetime.now(dt.timezone.utc),
        "processing_started_at": None,
        "completed_at": None,
    }
    defaults.update(overrides)
    return db["documents"].insert_one(defaults).inserted_id


class TestDocumentWorker:

    def test_returns_none_when_queue_empty(self, mock_db, mock_redis, settings):
        worker = DocumentWorker(mock_db, mock_redis, settings)
        # No documents seeded — claim must return None
        doc = worker._repo.find_one_and_claim()
        assert doc is None

    def test_completes_job_successfully(self, mock_db, mock_redis, settings):
        worker = DocumentWorker(mock_db, mock_redis, settings)
        doc_id = _seed_doc(mock_db)

        doc = worker._repo.find_one_and_claim()
        with patch("random.random", return_value=0.99):  # no failure
            worker._process_one(doc)

        result = mock_db["documents"].find_one({"_id": doc_id})
        assert result["status"] == "completed"
        assert result["summary"] is not None

    def test_requeues_on_failure_below_max_retries(self, mock_db, mock_redis):
        # Use a nonzero base delay so retry_after lands clearly in the future
        settings_with_delay = Settings(
            MONGODB_URI="mongodb://localhost:27017",
            REDIS_URL="redis://localhost:6379/0",
            WORKER_MIN_PROCESSING_DELAY=0.0,
            WORKER_MAX_PROCESSING_DELAY=0.0,
            WORKER_FAILURE_RATE=0.1,
            WORKER_MAX_RETRIES=3,
            WORKER_RETRY_BASE_DELAY=10.0,
            WORKER_MAX_CONCURRENT_JOBS=2,
        )
        worker = DocumentWorker(mock_db, mock_redis, settings_with_delay)
        doc_id = _seed_doc(mock_db, content_hash="def456", retry_count=0)

        doc = worker._repo.find_one_and_claim()
        with patch("random.random", return_value=0.0):  # always fail
            worker._process_one(doc)

        result = mock_db["documents"].find_one({"_id": doc_id})
        assert result["status"] == "queued"
        assert result["retry_count"] == 1
        assert "retry_after" in result
        assert isinstance(result["retry_after"], dt.datetime)
        # mongomock strips tzinfo — compare as naive UTC
        assert result["retry_after"] > dt.datetime.now(dt.timezone.utc).replace(tzinfo=None)

    def test_future_retry_after_blocks_claim(self, mock_db, mock_redis, settings):
        """A document with retry_after in the future must not be claimed."""
        future = dt.datetime.now(dt.timezone.utc) + dt.timedelta(seconds=60)
        _seed_doc(mock_db, content_hash="blocked_hash", retry_after=future)

        worker = DocumentWorker(mock_db, mock_redis, settings)
        doc = worker._repo.find_one_and_claim()
        assert doc is None

    def test_past_retry_after_allows_claim(self, mock_db, mock_redis, settings):
        """A document with retry_after in the past must be claimed normally."""
        past = dt.datetime.now(dt.timezone.utc) - dt.timedelta(seconds=1)
        doc_id = _seed_doc(mock_db, content_hash="ready_hash", retry_after=past)

        worker = DocumentWorker(mock_db, mock_redis, settings)
        doc = worker._repo.find_one_and_claim()
        assert doc is not None
        assert doc["document_id"] == str(doc_id)

    def test_permanently_fails_after_max_retries(self, mock_db, mock_redis, settings):
        worker = DocumentWorker(mock_db, mock_redis, settings)
        doc_id = _seed_doc(mock_db, content_hash="ghi789", retry_count=3)

        doc = worker._repo.find_one_and_claim()
        with patch("random.random", return_value=0.0):  # always fail
            worker._process_one(doc)

        result = mock_db["documents"].find_one({"_id": doc_id})
        assert result["status"] == "failed"

    def test_caches_result_on_completion(self, mock_db, mock_redis, settings):
        worker = DocumentWorker(mock_db, mock_redis, settings)
        content_hash = "cachehash_unique_xyz"
        _seed_doc(mock_db, content_hash=content_hash)

        doc = worker._repo.find_one_and_claim()
        with patch("random.random", return_value=0.99):
            worker._process_one(doc)

        cached = CacheService(mock_redis, settings).get_cached_summary(content_hash)
        assert cached is not None
        assert "summary" in cached

    def test_decrements_rate_limit_on_success(self, mock_db, mock_redis, settings):
        worker = DocumentWorker(mock_db, mock_redis, settings)
        user_id = "user_5"
        mock_redis.set(f"ratelimit:{user_id}", "2")
        _seed_doc(mock_db, user_id=user_id, content_hash="rlhash_unique_xyz")

        doc = worker._repo.find_one_and_claim()
        with patch("random.random", return_value=0.99):
            worker._process_one(doc)

        assert int(mock_redis.get(f"ratelimit:{user_id}")) == 1

    def test_completes_immediately_on_cache_hit_before_processing(
        self, mock_db, mock_redis, settings
    ):
        worker = DocumentWorker(mock_db, mock_redis, settings)
        content_hash = "pre_cached_hash_001"
        cached_summary = "Pre-cached summary text from a previous run."

        CacheService(mock_redis, settings).set_cached_summary(
            content_hash, cached_summary, word_count=7
        )
        doc_id = _seed_doc(mock_db, content_hash=content_hash, user_id="user_b")

        doc = worker._repo.find_one_and_claim()
        with patch.object(worker, "_simulate_processing") as mock_sim:
            worker._process_one(doc)
            mock_sim.assert_not_called()

        result = mock_db["documents"].find_one({"_id": doc_id})
        assert result["status"] == "completed"
        assert result["summary"] == cached_summary

    def test_cache_hit_decrements_rate_limit(self, mock_db, mock_redis, settings):
        worker = DocumentWorker(mock_db, mock_redis, settings)
        user_id = "cache_hit_user"
        content_hash = "pre_cached_hash_002"
        mock_redis.set(f"ratelimit:{user_id}", "2")

        CacheService(mock_redis, settings).set_cached_summary(
            content_hash, "Cached summary", word_count=3
        )
        _seed_doc(mock_db, user_id=user_id, content_hash=content_hash)

        doc = worker._repo.find_one_and_claim()
        worker._process_one(doc)

        assert int(mock_redis.get(f"ratelimit:{user_id}")) == 1

    def test_cache_hit_does_not_overwrite_cache(self, mock_db, mock_redis, settings):
        worker = DocumentWorker(mock_db, mock_redis, settings)
        content_hash = "pre_cached_hash_003"

        CacheService(mock_redis, settings).set_cached_summary(
            content_hash, "Original cached summary", word_count=3
        )
        _seed_doc(mock_db, content_hash=content_hash)

        doc = worker._repo.find_one_and_claim()
        with patch.object(worker._cache, "set_cached_summary") as mock_set:
            worker._process_one(doc)
            mock_set.assert_not_called()

    def test_semaphore_released_even_when_process_raises(
        self, mock_db, mock_redis, settings
    ):
        worker = DocumentWorker(mock_db, mock_redis, settings)
        semaphore = Semaphore(1)
        semaphore.acquire()  # simulate slot in use

        doc = {"document_id": "fake_id", "user_id": "u1", "content_hash": "h1", "retry_count": 0}

        with patch.object(worker, "_process_one", side_effect=RuntimeError("boom")):
            worker._run_with_semaphore(doc, semaphore)

        # Semaphore should be released — acquiring again must not block
        acquired = semaphore.acquire(blocking=False)
        assert acquired, "Semaphore was not released after exception"
