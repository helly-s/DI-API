from pydantic import BaseModel, ConfigDict, Field


class ErrorResponse(BaseModel):
    detail: str = Field(..., description="Human-readable error description.")
    error_code: str = Field(..., description="Machine-readable error code (e.g. `DOCUMENT_NOT_FOUND`).")
    request_id: str | None = Field(default=None, description="X-Request-ID from the request headers, for log correlation.")

    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "detail": "Document '6671a3c8e4b0f1a2b3c4d5e6' not found.",
                "error_code": "DOCUMENT_NOT_FOUND",
                "request_id": "a1b2c3d4-e5f6-7890-abcd-ef1234567890",
            }
        }
    )
