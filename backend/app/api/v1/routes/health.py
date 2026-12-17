from typing import Annotated

from fastapi import APIRouter, Depends, Response
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.db.session import get_db
from app.schemas.health import HealthResponse, ReadinessResponse
from app.services import health_service

router = APIRouter(tags=["system"])


@router.get(
    "/health",
    response_model=HealthResponse,
    summary="Liveness and database readiness (public)",
    responses={503: {"model": HealthResponse, "description": "Database unavailable (degraded)"}},
)
def get_health(response: Response, db: Annotated[Session, Depends(get_db)]) -> HealthResponse:
    result = health_service.check(db)
    if result.status != "ok":
        response.status_code = 503
    return result


# --- IHSA 2.0 Phase 6: separate liveness and readiness probes (public, no data) -----------------------


@router.get("/health/live", summary="Liveness: the process is up (no dependencies checked)")
def get_live() -> dict[str, str]:
    return {"status": "ok"}


@router.get(
    "/health/ready",
    response_model=ReadinessResponse,
    summary="Readiness: database reachable, schema at the expected migration, document storage writable",
    responses={503: {"model": ReadinessResponse, "description": "Not ready"}},
)
def get_ready(response: Response, db: Annotated[Session, Depends(get_db)],
              settings: Annotated[Settings, Depends(get_settings)]) -> ReadinessResponse:
    result = health_service.readiness(db, settings)
    if result.status != "ok":
        response.status_code = 503
    return result
