import random
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from threading import Semaphore

from pymongo.database import Database
from redis import Redis

from src.config.settings import Settings
from src.core.logger import AppLogger
from src.repositories.document_repository import DocumentRepository
from src.services.cache_service import CacheService
from src.services.rate_limit_service import RateLimitService

logger = AppLogger.get(__name__)


class WorkerProcessingError(Exception):
    pass


class DocumentWorker:
    # Semaphore(max_workers) blocks the claim loop when all threads are busy,
    # preventing over-claiming from MongoDB before a slot is free.

    def __init__(self, db: Database, redis_conn: Redis | None, settings: Settings) -> None:
        self._repo = DocumentRepository(db)
        self._cache = CacheService(redis_conn, settings)
        self._rate_limit = RateLimitService(redis_conn, settings)
        self._settings = settings

    def run(self) -> None:
        max_workers = self._settings.WORKER_MAX_CONCURRENT_JOBS
        logger.info("Worker loop started", extra={"max_concurrent_jobs": max_workers})

        semaphore = Semaphore(max_workers)

        with ThreadPoolExecutor(max_workers=max_workers) as executor:
            while True:
                try:
                    semaphore.acquire()

                    doc = self._repo.find_one_and_claim()
                    if doc is None:
                        semaphore.release()
                        time.sleep(self._settings.WORKER_POLL_INTERVAL)
                        continue

                    executor.submit(self._run_with_semaphore, doc, semaphore)

                except KeyboardInterrupt:
                    logger.info("Worker received shutdown signal — draining in-flight jobs")
                    break
                except Exception as exc:
                    semaphore.release()
                    logger.error(
                        "Unexpected error in claim loop",
                        extra={"error": str(exc)},
                        exc_info=True,
                    )

    def _run_with_semaphore(self, doc: dict, semaphore: Semaphore) -> None:
        try:
            self._process_one(doc)
        except Exception as exc:
            logger.error(
                "Unexpected error processing document",
                extra={"document_id": doc.get("document_id"), "error": str(exc)},
                exc_info=True,
            )
        finally:
            semaphore.release()

    def _process_one(self, doc: dict) -> None:
        document_id = doc["document_id"]
        user_id = doc["user_id"]
        retry_count = doc.get("retry_count", 0)

        logger.info("Worker claimed job", extra={"document_id": document_id, "retry": retry_count})

        # If identical content completed while this doc was queued, finish from cache.
        cached = self._cache.get_cached_summary(doc["content_hash"])
        if cached:
            logger.info(
                "Cache hit before processing — completing without re-processing",
                extra={"document_id": document_id},
            )
            self._repo.update_status_completed(document_id, cached["summary"])
            self._rate_limit.decrement(user_id)
            return

        try:
            summary = self._simulate_processing(doc)
            self._repo.update_status_completed(document_id, summary)
            self._cache.set_cached_summary(doc["content_hash"], summary, doc["word_count"])
            self._rate_limit.decrement(user_id)
            logger.info("Job completed", extra={"document_id": document_id})

        except WorkerProcessingError as exc:
            self._handle_failure(document_id, user_id, str(exc), retry_count)

    def _simulate_processing(self, doc: dict) -> str:
        delay = random.uniform(
            self._settings.WORKER_MIN_PROCESSING_DELAY,
            self._settings.WORKER_MAX_PROCESSING_DELAY,
        )
        time.sleep(delay)

        if random.random() < self._settings.WORKER_FAILURE_RATE:
            raise WorkerProcessingError("Simulated random processing failure")

        return self._generate_mock_summary(doc)

    @staticmethod
    def _generate_mock_summary(doc: dict) -> str:
        word_count = doc.get("word_count", 0)
        title = doc.get("title", "document")
        return (
            f'[Summary] The document "{title}" contains approximately {word_count} words. '
            "Key themes include structured data management, asynchronous processing pipelines, "
            "and scalable API design."
        )

    def _handle_failure(
        self,
        document_id: str,
        user_id: str,
        error_message: str,
        current_retry_count: int,
    ) -> None:
        if current_retry_count < self._settings.WORKER_MAX_RETRIES:
            backoff = self._settings.WORKER_RETRY_BASE_DELAY * (2 ** current_retry_count)
            retry_after = datetime.now(timezone.utc) + timedelta(seconds=backoff)
            logger.warning(
                "Job failed — will retry",
                extra={
                    "document_id": document_id,
                    "next_retry": current_retry_count + 1,
                    "backoff_seconds": backoff,
                    "retry_after": retry_after.isoformat(),
                },
            )
            self._repo.update_status_failed(document_id, error_message, requeue=True, retry_after=retry_after)
            # No time.sleep() — thread freed immediately; backoff enforced at claim time via retry_after.
        else:
            logger.error(
                "Job permanently failed",
                extra={"document_id": document_id, "retries_exhausted": current_retry_count},
            )
            self._repo.update_status_failed(document_id, error_message, requeue=False)
            self._rate_limit.decrement(user_id)
