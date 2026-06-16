from pymongo import ASCENDING, DESCENDING
from pymongo.database import Database
from pymongo.operations import IndexModel

from src.core.logger import AppLogger

logger = AppLogger.get(__name__)


class CollectionInitialiser:

    def __init__(self, db: Database) -> None:
        self._db = db

    def init_all(self) -> None:
        self._init_documents()

    def _init_documents(self) -> None:
        collection = self._db["documents"]
        indexes = [
            IndexModel(
                [("user_id", ASCENDING), ("status", ASCENDING), ("created_at", DESCENDING)],
                name="idx_user_status_created",
            ),
            IndexModel(
                [("user_id", ASCENDING), ("status", ASCENDING)],
                name="idx_user_status",
            ),
            IndexModel(
                [("content_hash", ASCENDING)],
                name="idx_content_hash",
            ),
            # Worker FIFO claim — fresh documents (no retry_after field)
            IndexModel(
                [("status", ASCENDING), ("created_at", ASCENDING)],
                name="idx_status_created",
            ),
            # Worker FIFO claim — retry-eligible documents (retry_after <= now)
            IndexModel(
                [("status", ASCENDING), ("retry_after", ASCENDING), ("created_at", ASCENDING)],
                name="idx_status_retry_created",
            ),
            IndexModel(
                [("created_at", ASCENDING)],
                name="idx_created_ttl",
                expireAfterSeconds=2_592_000,
            ),
        ]
        collection.create_indexes(indexes)
        logger.info("MongoDB indexes ensured", extra={"collection": "documents"})
