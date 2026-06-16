import time
from datetime import datetime, timezone
from typing import Annotated

from fastapi import APIRouter, Depends, Path, Response, status

from src.config.settings import Settings, get_settings
from src.dependencies.db import DatabaseDep
from src.dependencies.redis import RedisDep
from src.models.pydantic_models.document import (
    DocumentStatusResponse,
    DocumentSubmitRequest,
    DocumentSubmitResponse,
    ListDocumentsQueryParams,
    PaginatedDocumentsResponse,
)
from src.models.pydantic_models.error import ErrorResponse
from src.models.pydantic_models.health import HealthResponse, ServiceStatus
from src.services.document_service import DocumentService

router = APIRouter(prefix="/api/v1")

SettingsDep = Annotated[Settings, Depends(get_settings)]
QueryParamsDep = Annotated[ListDocumentsQueryParams, Depends()]
DocumentIdDep = Annotated[
    str,
    Path(
        min_length=24,
        max_length=24,
        pattern=r"^[a-f0-9]{24}$",
        description="24-character lowercase hex MongoDB ObjectId.",
        examples=["6671a3c8e4b0f1a2b3c4d5e6"],
    ),
]
UserIdDep = Annotated[
    str,
    Path(
        min_length=1,
        max_length=64,
        pattern=r"^[a-zA-Z0-9_-]+$",
        description="User identifier (letters, digits, `_`, `-`).",
        examples=["user_abc123"],
    ),
]


@router.post(
    "/documents",
    status_code=status.HTTP_201_CREATED,
    summary="Submit a document for async processing",
    responses={
        201: {"description": "Document accepted and queued (or returned from cache)."},
        409: {"model": ErrorResponse, "description": "Concurrent identical submission already in progress."},
        422: {"model": ErrorResponse, "description": "Validation error."},
        429: {"model": ErrorResponse, "description": "Per-user concurrency limit exceeded."},
    },
    tags=["documents"],
)
def submit_document(
    body: DocumentSubmitRequest,
    response: Response,
    db: DatabaseDep,
    redis_conn: RedisDep,
    settings: SettingsDep,
) -> DocumentSubmitResponse:
    result = DocumentService(db, redis_conn, settings).submit_document(body)
    # REST: 201 Created must carry a Location header pointing to the new resource.
    response.headers["Location"] = f"/api/v1/documents/{result.document_id}"
    return result


@router.get(
    "/documents/{document_id}",
    status_code=status.HTTP_200_OK,
    summary="Get document processing status and result",
    responses={
        200: {"description": "Document found."},
        404: {"model": ErrorResponse, "description": "Document not found."},
        422: {"model": ErrorResponse, "description": "Invalid document ID format."},
    },
    tags=["documents"],
)
def get_document(
    db: DatabaseDep,
    redis_conn: RedisDep,
    settings: SettingsDep,
    document_id: DocumentIdDep,
) -> DocumentStatusResponse:
    return DocumentService(db, redis_conn, settings).get_document(document_id)


@router.get(
    "/users/{user_id}/documents",
    status_code=status.HTTP_200_OK,
    summary="List documents for a user (paginated)",
    responses={
        200: {"description": "Paginated document list (may be empty)."},
        422: {"model": ErrorResponse, "description": "Invalid query parameters."},
    },
    tags=["documents"],
)
def list_user_documents(
    db: DatabaseDep,
    redis_conn: RedisDep,
    settings: SettingsDep,
    params: QueryParamsDep,
    user_id: UserIdDep,
) -> PaginatedDocumentsResponse:
    return DocumentService(db, redis_conn, settings).list_user_documents(user_id, params)


@router.get(
    "/health",
    status_code=status.HTTP_200_OK,
    summary="Service health check",
    tags=["health"],
)
def health_check(db: DatabaseDep, redis_conn: RedisDep, settings: SettingsDep) -> HealthResponse:
    mongo_status = ServiceStatus(status="ok")
    try:
        t0 = time.perf_counter()
        db.command("ping")
        mongo_status.latency_ms = round((time.perf_counter() - t0) * 1000, 2)
    except Exception:
        mongo_status = ServiceStatus(status="unavailable")

    if redis_conn is not None:
        redis_status = ServiceStatus(status="ok")
        try:
            t0 = time.perf_counter()
            redis_conn.ping()
            redis_status.latency_ms = round((time.perf_counter() - t0) * 1000, 2)
        except Exception:
            redis_status = ServiceStatus(status="unavailable")
    else:
        redis_status = ServiceStatus(status="degraded")

    if mongo_status.status == "unavailable":
        overall = "unhealthy"
    elif redis_status.status in ("unavailable", "degraded"):
        overall = "degraded"
    else:
        overall = "healthy"

    return HealthResponse(
        status=overall,
        mongodb=mongo_status,
        redis=redis_status,
        timestamp=datetime.now(timezone.utc),
        version=settings.APP_VERSION,
    )
