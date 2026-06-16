from datetime import datetime, timezone

from bson import ObjectId
from bson.errors import InvalidId
from pymongo import ASCENDING, DESCENDING, ReturnDocument
from pymongo.collection import Collection
from pymongo.database import Database

from src.config.constants import ACTIVE_STATUSES, DocumentStatus
from src.config.settings import get_settings
from src.core.exceptions import InvalidDocumentIdException
from src.core.logger import AppLogger

logger = AppLogger.get(__name__)


class DocumentRepository:

    def __init__(self, db: Database) -> None:
        settings = get_settings()
        self._collection: Collection = db[settings.MONGODB_COLLECTION_DOCUMENTS]

    @staticmethod
    def _to_object_id(document_id: str) -> ObjectId:
        try:
            return ObjectId(document_id)
        except (InvalidId, TypeError):
            raise InvalidDocumentIdException(f"Invalid document ID format: '{document_id}'")

    @staticmethod
    def _now() -> datetime:
        return datetime.now(timezone.utc)

    @staticmethod
    def _serialize(doc: dict) -> dict:
        doc["document_id"] = str(doc.pop("_id"))
        return doc

    def insert_one(self, document: dict) -> str:
        result = self._collection.insert_one(document)
        return str(result.inserted_id)

    def update_status_completed(self, document_id: str, summary: str) -> None:
        now = self._now()
        self._collection.update_one(
            {"_id": self._to_object_id(document_id)},
            {
                "$set": {
                    "status": DocumentStatus.COMPLETED,
                    "summary": summary,
                    "completed_at": now,
                    "updated_at": now,
                }
            },
        )

    def update_status_failed(
        self,
        document_id: str,
        error_message: str,
        *,
        requeue: bool,
        retry_after: datetime | None = None,
    ) -> None:
        now = self._now()
        new_status = DocumentStatus.QUEUED if requeue else DocumentStatus.FAILED
        update: dict = {
            "$set": {
                "status": new_status,
                "error_message": error_message,
                "updated_at": now,
            },
            "$inc": {"retry_count": 1},
        }
        if requeue and retry_after is not None:
            update["$set"]["retry_after"] = retry_after
        if not requeue:
            update["$set"]["completed_at"] = now
        self._collection.update_one({"_id": self._to_object_id(document_id)}, update)

    def find_by_id(self, document_id: str) -> dict | None:
        oid = self._to_object_id(document_id)
        doc = self._collection.find_one({"_id": oid})
        return self._serialize(doc) if doc else None

    def find_by_user(
        self,
        user_id: str,
        status: str | None,
        skip: int,
        limit: int,
    ) -> tuple[list[dict], int]:
        query: dict = {"user_id": user_id}
        if status:
            query["status"] = status

        total = self._collection.count_documents(query)
        cursor = (
            self._collection.find(query)
            .sort("created_at", DESCENDING)
            .skip(skip)
            .limit(limit)
        )
        docs = [self._serialize(doc) for doc in cursor]
        return docs, total

    def count_active_by_user(self, user_id: str) -> int:
        return self._collection.count_documents(
            {"user_id": user_id, "status": {"$in": list(ACTIVE_STATUSES)}}
        )

    def find_completed_by_hash(self, content_hash: str) -> dict | None:
        doc = self._collection.find_one(
            {"content_hash": content_hash, "status": DocumentStatus.COMPLETED}
        )
        return self._serialize(doc) if doc else None

    def find_active_by_hash_and_user(self, content_hash: str, user_id: str) -> dict | None:
        doc = self._collection.find_one(
            {
                "content_hash": content_hash,
                "user_id": user_id,
                "status": {"$in": list(ACTIVE_STATUSES)},
            }
        )
        return self._serialize(doc) if doc else None

    def find_active_by_hash(self, content_hash: str) -> dict | None:
        doc = self._collection.find_one(
            {
                "content_hash": content_hash,
                "status": {"$in": list(ACTIVE_STATUSES)},
            }
        )
        return self._serialize(doc) if doc else None

    def find_one_and_claim(self) -> dict | None:
        # Skip documents with a future retry_after — their backoff window hasn't opened yet.
        now = self._now()
        doc = self._collection.find_one_and_update(
            filter={
                "status": DocumentStatus.QUEUED,
                "$or": [
                    {"retry_after": {"$exists": False}},
                    {"retry_after": {"$lte": now}},
                ],
            },
            update={
                "$set": {
                    "status": DocumentStatus.PROCESSING,
                    "processing_started_at": now,
                    "updated_at": now,
                }
            },
            sort=[("created_at", ASCENDING)],
            return_document=ReturnDocument.AFTER,
        )
        return self._serialize(doc) if doc else None
