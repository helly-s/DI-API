from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class ServiceStatus(BaseModel):
    status: str = Field(..., description="Connectivity status: `ok` | `degraded` | `unavailable`.")
    latency_ms: float | None = Field(default=None, description="Round-trip ping latency in milliseconds.")

    model_config = ConfigDict(
        json_schema_extra={
            "example": {"status": "ok", "latency_ms": 1.2}
        }
    )


class HealthResponse(BaseModel):
    status: str = Field(
        ...,
        description=(
            "Overall service health: `healthy` (all services ok), "
            "`degraded` (Redis unavailable — API still functional), "
            "`unhealthy` (MongoDB unavailable — API non-functional)."
        ),
    )
    mongodb: ServiceStatus = Field(..., description="MongoDB connectivity and latency.")
    redis: ServiceStatus = Field(..., description="Redis connectivity and latency.")
    timestamp: datetime = Field(..., description="UTC timestamp of this health check.")
    version: str = Field(default="1.0.0", description="API version.")

    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "status": "healthy",
                "mongodb": {"status": "ok", "latency_ms": 1.2},
                "redis": {"status": "ok", "latency_ms": 0.4},
                "timestamp": "2024-06-15T10:00:00Z",
                "version": "1.0.0",
            }
        }
    )
