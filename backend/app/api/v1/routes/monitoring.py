"""IHSA 2.0 Phase 6: Prometheus metrics and the operations report. Both need metrics:read (admin)."""

from typing import Annotated, Any

from fastapi import APIRouter, Depends
from fastapi.responses import PlainTextResponse
from sqlalchemy.orm import Session

from app.authz.dependencies import Principal, require_any_permission
from app.authz.permissions import Permission
from app.core import metrics
from app.core.config import Settings, get_settings
from app.db.session import get_db
from app.models.enums import AuditOutcome
from app.schemas.common import ErrorResponse
from app.services import monitoring_service
from app.services.audit_service import AuditService, get_audit_service

router = APIRouter(tags=["monitoring"])
Db = Annotated[Session, Depends(get_db)]
Reader = Annotated[Principal, Depends(require_any_permission(Permission.METRICS_READ))]
Config = Annotated[Settings, Depends(get_settings)]
_ERRORS: dict[int | str, dict[str, Any]] = {s: {"model": ErrorResponse} for s in (401, 403)}


@router.get("/metrics", response_class=PlainTextResponse, responses=_ERRORS,
            summary="Prometheus text format: this API process's counters and timings, plus database-wide gauges")
def get_metrics(db: Db, principal: Reader, settings: Config) -> PlainTextResponse:
    body = metrics.render(monitoring_service.prometheus_lines(db, settings))
    return PlainTextResponse(body, media_type="text/plain; version=0.0.4; charset=utf-8")


@router.get("/admin/operations", responses=_ERRORS,
            summary="Operations report: queue, workers, uploads, assistant, timings, audit chain and alerts")
def get_operations(db: Db, principal: Reader, settings: Config,
                   audit: Annotated[AuditService, Depends(get_audit_service)]) -> dict[str, Any]:
    report = monitoring_service.operations(db, settings)
    audit.record("OPERATIONS_VIEWED", AuditOutcome.SUCCESS, actor=principal, resource_type="system",
                 metadata={"result_count": len(report["alerts"])})
    return report
