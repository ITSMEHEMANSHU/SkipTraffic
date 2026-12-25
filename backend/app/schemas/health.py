from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

IntegrationStatus = Literal["healthy", "unhealthy", "not_configured", "timeout"]
OverallHealthStatus = Literal["healthy", "degraded", "unhealthy"]


class IntegrationCheckResult(BaseModel):
    """Sanitized health result for a single integration or internal component."""

    name: str
    status: IntegrationStatus
    required: bool = False
    latency_ms: float = Field(..., ge=0.0)
    message: str
    metadata: dict[str, Any] = Field(default_factory=dict)


class HealthSummary(BaseModel):
    total: int
    healthy: int
    unhealthy: int
    not_configured: int
    timeout: int


class IntegrationsHealthResponse(BaseModel):
    overall_status: OverallHealthStatus
    checked_at: datetime
    timeout_seconds: float
    summary: HealthSummary
    integrations: dict[str, IntegrationCheckResult]
