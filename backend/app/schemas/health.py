from typing import Literal

from app.schemas.common import ApiModel, UtcDatetime


class HealthChecks(ApiModel):
    api: Literal["ok"]
    database: Literal["ok", "unavailable"]


class HealthResponse(ApiModel):
    """Deliberately minimal: no versions, hosts or configuration (FR-036)."""

    status: Literal["ok", "degraded"]
    checks: HealthChecks
    time: UtcDatetime


class ReadinessChecks(ApiModel):
    database: Literal["ok", "unavailable"]
    schema_version: Literal["ok", "behind", "unknown"]  # no version numbers exposed (FR-036)
    document_storage: Literal["ok", "unavailable"]


class ReadinessResponse(ApiModel):
    """IHSA 2.0 Phase 6 readiness probe. Same minimal-disclosure rule as HealthResponse."""

    status: Literal["ok", "not_ready"]
    checks: ReadinessChecks
    time: UtcDatetime
