import math
from datetime import datetime, timezone

from pymongo.database import Database
from redis import Redis

from src.config.constants import DocumentStatus
from src.config.settings import Settings
from src.core.exceptions import (
    DocumentNotFoundException,
    DuplicateSubmissionException,
    RateLimitExceededException,
)
from src.core.logger import AppLogger
from src.core.security import SecurityUtils
from src.models.pydantic_models.document import (
    DocumentStatusResponse,
    DocumentSubmitRequest,
    DocumentSubmitResponse,
    ListDocumentsQueryParams,
    PaginatedDocumentsResponse,
)
from src.repositories.document_repository import DocumentRepository
from src.services.cache_service import CacheService
from src.services.rate_limit_service import RateLimitService

logger = AppLogger.get(__name__)


class DocumentService:

    def __init__(self, db: Database, redis_conn: Redis | None, settings: Settings) -> None:
        self._repo = DocumentRepository(db)
        self._cache = CacheService(redis_conn, settings)
        self._rate_limit = RateLimitService(redis_conn, settings)
        self._redis_conn = redis_conn
        self._settings = settings

    def submit_document(self, request: DocumentSubmitRequest) -> DocumentSubmitResponse:
        content_hash = SecurityUtils.compute_content_hash(request.content)

        cached = self._cache.get_cached_summary(content_hash)
        if cached:
            doc_id = self._repo.insert_one(
                self._build_doc(request, content_hash, status=DocumentStatus.COMPLETED, summary=cached["summary"])
            )
            logger.info("Cache hit — document completed immediately", extra={"document_id": doc_id})
            return DocumentSubmitResponse(
                document_id=doc_id,
                status=DocumentStatus.COMPLETED,
                message="Summary retrieved from cache.",
                cached=True,
            )

        # Same user with in-flight identical content: return their existing record.
        # Different user: fall through — the worker will hit cache once the original completes.
        in_flight = self._repo.find_active_by_hash(content_hash)
        if in_flight:
            if in_flight["user_id"] == request.user_id:
                logger.info(
                    "In-flight duplicate (same user) — returning existing document",
                    extra={"document_id": in_flight["document_id"], "user_id": request.user_id},
                )
                return DocumentSubmitResponse(
                    document_id=in_flight["document_id"],
                    status=in_flight["status"],
                    message="An identical document is already queued or being processed.",
                    cached=False,
                )
            logger.info(
                "In-flight duplicate (different user) — queuing new record; worker will use cache",
                extra={"existing_document_id": in_flight["document_id"], "user_id": request.user_id},
            )

        if not self._cache.acquire_submit_lock(content_hash):
            raise DuplicateSubmissionException(
                "An identical document submission is already in progress. "
                "Please retry in a few seconds."
            )

        try:
            # When Redis is unavailable, fall back to a MongoDB count. Non-atomic but
            # enforces a soft limit rather than allowing unlimited submissions.
            if self._redis_conn is None:
                active = self._repo.count_active_by_user(request.user_id)
                if active >= self._settings.RATE_LIMIT_MAX_CONCURRENT:
                    raise RateLimitExceededException(
                        f"User '{request.user_id}' already has "
                        f"{self._settings.RATE_LIMIT_MAX_CONCURRENT} documents in "
                        "queued or processing state. Please wait for existing jobs to complete."
                    )
            else:
                self._rate_limit.check_and_increment(request.user_id)

            doc_id = self._repo.insert_one(
                self._build_doc(request, content_hash, status=DocumentStatus.QUEUED)
            )
            logger.info("Document queued", extra={"document_id": doc_id, "user_id": request.user_id})
            return DocumentSubmitResponse(
                document_id=doc_id,
                status=DocumentStatus.QUEUED,
                message="Document accepted and queued for processing.",
                cached=False,
            )
        finally:
            self._cache.release_submit_lock(content_hash)

    def get_document(self, document_id: str) -> DocumentStatusResponse:
        doc = self._repo.find_by_id(document_id)
        if doc is None:
            raise DocumentNotFoundException(f"Document '{document_id}' not found.")
        return self._to_response(doc)

    def list_user_documents(
        self, user_id: str, params: ListDocumentsQueryParams
    ) -> PaginatedDocumentsResponse:
        skip = (params.page - 1) * params.page_size
        docs, total = self._repo.find_by_user(
            user_id=user_id,
            status=params.status,
            skip=skip,
            limit=params.page_size,
        )
        total_pages = math.ceil(total / params.page_size) if total > 0 else 0
        return PaginatedDocumentsResponse(
            documents=[self._to_response(d) for d in docs],
            total=total,
            page=params.page,
            page_size=params.page_size,
            total_pages=total_pages,
        )

    @staticmethod
    def _build_doc(
        request: DocumentSubmitRequest,
        content_hash: str,
        status: str,
        summary: str | None = None,
    ) -> dict:
        now = datetime.now(timezone.utc)
        return {
            "user_id": request.user_id,
            "title": request.title,
            "content": request.content,
            "content_hash": content_hash,
            "status": status,
            "summary": summary,
            "word_count": len(request.content.split()),
            "retry_count": 0,
            "error_message": None,
            "created_at": now,
            "updated_at": now,
            "processing_started_at": now if status == DocumentStatus.COMPLETED else None,
            "completed_at": now if status == DocumentStatus.COMPLETED else None,
        }

    @staticmethod
    def _to_response(doc: dict) -> DocumentStatusResponse:
        return DocumentStatusResponse(
            document_id=doc["document_id"],
            user_id=doc["user_id"],
            title=doc["title"],
            status=doc["status"],
            summary=doc.get("summary"),
            word_count=doc["word_count"],
            retry_count=doc["retry_count"],
            error_message=doc.get("error_message"),
            created_at=doc["created_at"],
            updated_at=doc["updated_at"],
            processing_started_at=doc.get("processing_started_at"),
            completed_at=doc.get("completed_at"),
        )
