from __future__ import annotations

import logging
import tempfile
from datetime import UTC, datetime
from functools import lru_cache
from pathlib import Path

from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.db.session import ping
from app.schemas.health import HealthChecks, HealthResponse, ReadinessChecks, ReadinessResponse

logger = logging.getLogger(__name__)


def check(db: Session) -> HealthResponse:
    """Process liveness (`checks.api`) plus database readiness (`checks.database`)."""
    try:
        ping(db)
        database = "ok"
    except SQLAlchemyError as exc:
        logger.warning("readiness_check_failed", extra={"error_type": type(exc).__name__})
        database = "unavailable"
    return HealthResponse(
        status="ok" if database == "ok" else "degraded",
        checks=HealthChecks(api="ok", database=database),
        time=datetime.now(UTC),
    )


# --- IHSA 2.0 Phase 6: readiness ------------------------------------------------------------------------


@lru_cache
def _expected_head() -> str | None:
    """The newest migration shipped with this code (read once from migrations/)."""
    try:
        from alembic.config import Config
        from alembic.script import ScriptDirectory

        root = Path(__file__).resolve().parents[2]
        config = Config(str(root / "alembic.ini"))
        config.set_main_option("script_location", str(root / "migrations"))
        return ScriptDirectory.from_config(config).get_current_head()
    except Exception as exc:  # noqa: BLE001 - reported as "unknown", never fatal
        logger.warning("schema_head_unknown", extra={"error_type": type(exc).__name__})
        return None


def _storage_writable(settings: Settings) -> bool:
    if settings.document_storage_backend == "s3":  # IHSA 2.0 Phase 10: the bucket answers and isn't public
        from app.documents.storage import S3FileStorage, get_storage

        storage = get_storage()
        if not isinstance(storage, S3FileStorage):
            return False
        try:
            storage.client.head_bucket(Bucket=storage.bucket)
        except Exception as exc:  # noqa: BLE001 - any failure means "not ready"
            logger.warning("s3_bucket_unavailable", extra={"error_type": type(exc).__name__})
            return False
        public = storage.public_access_findings()
        if public:
            logger.error("s3_bucket_public", extra={"findings": public})
        return not public
    folder = Path(settings.document_storage_dir)
    try:
        folder.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=folder, prefix=".ready-", delete=True):
            pass
        return True
    except OSError:
        return False


def readiness(db: Session, settings: Settings) -> ReadinessResponse:
    database, schema = "ok", "unknown"
    try:
        ping(db)
        current = db.scalar(text("SELECT version_num FROM alembic_version"))
        expected = _expected_head()
        if expected is not None:
            schema = "ok" if current == expected else "behind"
    except SQLAlchemyError as exc:
        logger.warning("readiness_check_failed", extra={"error_type": type(exc).__name__})
        database = "unavailable"
    storage = "ok" if _storage_writable(settings) else "unavailable"
    ready = database == "ok" and schema != "behind" and storage == "ok"
    return ReadinessResponse(
        status="ok" if ready else "not_ready",
        checks=ReadinessChecks(database=database, schema_version=schema, document_storage=storage),  # type: ignore[arg-type]
        time=datetime.now(UTC),
    )
