from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator

from src.config.constants import DocumentStatus


class DocumentSubmitRequest(BaseModel):
    user_id: str = Field(
        ...,
        min_length=1,
        max_length=64,
        pattern=r"^[a-zA-Z0-9_-]+$",
        description="Alphanumeric user identifier (letters, digits, underscores, hyphens).",
        examples=["user_abc123"],
    )
    title: str = Field(
        ...,
        min_length=1,
        max_length=200,
        description="Human-readable document title. Not used for deduplication.",
        examples=["Q3 Financial Report"],
    )
    content: str = Field(
        ...,
        min_length=10,
        max_length=50_000,
        description="Raw document text to be summarised. Must contain at least one non-whitespace character.",
        examples=["This document covers the quarterly earnings and financial outlook for Q3 2024..."],
    )

    @field_validator("content")
    @classmethod
    def content_not_whitespace_only(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("content must not be empty or whitespace only")
        return value

    @field_validator("title")
    @classmethod
    def strip_title(cls, value: str) -> str:
        return value.strip()

    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "user_id": "user_abc123",
                "title": "Q3 Financial Report",
                "content": "This document covers the quarterly earnings and financial outlook for Q3 2024...",
            }
        }
    )


class DocumentSubmitResponse(BaseModel):
    document_id: str = Field(..., description="MongoDB ObjectId of the created or existing document.")
    status: str = Field(..., description="Current processing status: `queued`, `processing`, or `completed` (on cache hit).")
    message: str = Field(..., description="Human-readable description of the submission outcome.")
    cached: bool = Field(
        default=False,
        description="True when the summary was returned from cache without re-processing.",
    )

    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "document_id": "6671a3c8e4b0f1a2b3c4d5e6",
                "status": "queued",
                "message": "Document accepted and queued for processing.",
                "cached": False,
            }
        }
    )


class DocumentStatusResponse(BaseModel):
    document_id: str = Field(..., description="MongoDB ObjectId of the document.")
    user_id: str = Field(..., description="Owner of the document.")
    title: str = Field(..., description="Document title as submitted.")
    status: str = Field(..., description="Current status: `queued` | `processing` | `completed` | `failed`.")
    summary: str | None = Field(default=None, description="AI-generated summary. Present only when `status=completed`.")
    word_count: int = Field(..., description="Number of words in the submitted content.")
    retry_count: int = Field(..., description="Number of processing attempts made (0 on first try).")
    error_message: str | None = Field(default=None, description="Failure reason. Present only when `status=failed`.")
    created_at: datetime = Field(..., description="UTC timestamp of initial submission.")
    updated_at: datetime = Field(..., description="UTC timestamp of the most recent status change.")
    processing_started_at: datetime | None = Field(default=None, description="UTC timestamp when the worker claimed the document.")
    completed_at: datetime | None = Field(default=None, description="UTC timestamp of completion or permanent failure.")

    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "document_id": "6671a3c8e4b0f1a2b3c4d5e6",
                "user_id": "user_abc123",
                "title": "Q3 Report",
                "status": "completed",
                "summary": "The document discusses Q3 earnings showing a 12% revenue increase...",
                "word_count": 1240,
                "retry_count": 0,
                "error_message": None,
                "created_at": "2024-06-15T10:00:00Z",
                "updated_at": "2024-06-15T10:00:25Z",
                "processing_started_at": "2024-06-15T10:00:01Z",
                "completed_at": "2024-06-15T10:00:25Z",
            }
        }
    )


class PaginatedDocumentsResponse(BaseModel):
    documents: list[DocumentStatusResponse] = Field(..., description="Documents on the current page.")
    total: int = Field(..., description="Total number of documents matching the query.")
    page: int = Field(..., description="Current page number (1-indexed).")
    page_size: int = Field(..., description="Maximum documents per page.")
    total_pages: int = Field(..., description="Total number of pages (0 when total=0).")

    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "documents": [],
                "total": 12,
                "page": 1,
                "page_size": 10,
                "total_pages": 2,
            }
        }
    )


class ListDocumentsQueryParams(BaseModel):
    page: int = Field(default=1, ge=1, description="Page number (1-indexed).")
    page_size: int = Field(default=10, ge=1, le=100, description="Items per page (max 100).")
    status: DocumentStatus | None = Field(
        default=None,
        description="Filter by processing status. Omit to return all statuses.",
    )
