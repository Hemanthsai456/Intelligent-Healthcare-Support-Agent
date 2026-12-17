"""Job kinds and what runs them. Payloads hold identifiers only."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any
from uuid import UUID

from app.db.session import get_session_factory
from app.documents import pipeline
from app.models import DocumentProcessingJob


@dataclass(frozen=True)
class Handler:
    # (payload, final_attempt, **context); raises RetryableJobError to retry. In-process runs pass the request's
    # storage / OCR engine / settings as context; the separate worker uses the process defaults.
    run: Callable[..., None]
    on_dead: Callable[[dict[str, Any]], None]  # called once when the job is dead-lettered


def _analysis(payload: dict[str, Any], final_attempt: bool, **context: Any) -> None:
    job_id = UUID(payload["processing_job_id"])
    with get_session_factory()() as db:  # a crashed earlier attempt may have left it RUNNING
        job = db.get(DocumentProcessingJob, job_id)
        stuck = job is not None and job.status == "RUNNING"
    if stuck:
        pipeline.requeue(job_id)
    pipeline.run_job(job_id, final_attempt=final_attempt, storage=context.get("storage"), ocr=context.get("ocr"),
                     settings=context.get("settings"))


def _analysis_dead(payload: dict[str, Any]) -> None:
    pipeline.fail_job(UUID(payload["processing_job_id"]), "INTERNAL_ERROR",
                      "Processing failed after several attempts. Please try again later.")


HANDLERS: dict[str, Handler] = {
    "document_analysis": Handler(run=_analysis, on_dead=_analysis_dead),
}
