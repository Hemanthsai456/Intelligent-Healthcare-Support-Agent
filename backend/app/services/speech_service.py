"""Voice input for the chat assistant (IHSA 2.0 Phase 12).

Checks the upload, turns it into text with the configured transcriber, and audits the event with sizes, length
and language only. The audio is never stored and the text is not logged or audited: it is returned to the person,
who checks it and sends it as an ordinary chat message (which goes through the usual masking and audit)."""

from __future__ import annotations

import logging
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.authz.dependencies import Principal
from app.core.config import Settings
from app.core.exceptions import AppError, RateLimitedError, ServiceUnavailableError
from app.models.audit_log import AuditLog
from app.models.enums import AuditOutcome
from app.schemas.chat import SpeechStatus, TranscriptionResponse
from app.services.audit_service import AuditService
from app.speech.transcription import LANGUAGES, AudioError, SpeechUnavailable, Transcriber, audio_kind

logger = logging.getLogger(__name__)
ACTION = "CHAT_AUDIO_TRANSCRIBED"


class AudioTooLargeError(AppError):
    status_code = 413
    code = "AUDIO_TOO_LARGE"
    message = "The recording is larger than the voice input limit. Record a shorter message."


class UnsupportedAudioError(AppError):
    status_code = 415
    code = "UNSUPPORTED_AUDIO"
    message = "This recording format is not supported. Use WebM, Ogg, WAV, MP4/M4A or MP3 audio."


class UnreadableAudioError(AppError):
    status_code = 422
    code = "UNREADABLE_AUDIO"
    message = "The recording could not be understood as audio."

    def __init__(self, reason: str) -> None:
        messages = {
            "EMPTY_AUDIO": "The recording is empty. Hold the microphone button a little longer and try again.",
            "AUDIO_TOO_LONG": "The recording is too long. Keep voice messages under the time limit.",
        }
        super().__init__(messages.get(reason), details=[{"field": "file", "issue": reason}])
        self.reason = reason


class SpeechUnavailableError(ServiceUnavailableError):
    code = "SPEECH_UNAVAILABLE"
    message = "Voice input isn't available right now. Please type your message instead."


def status(settings: Settings, transcriber: Transcriber) -> SpeechStatus:
    return SpeechStatus(available=transcriber.available(), engine=transcriber.name, languages=list(LANGUAGES),
                        max_seconds=settings.speech_max_seconds, max_audio_bytes=settings.speech_max_audio_bytes)


def _check_rate(db: Session, settings: Settings, principal: Principal) -> None:
    since = datetime.now(UTC) - timedelta(minutes=1)
    recent = db.scalar(
        select(func.count()).select_from(AuditLog).where(
            AuditLog.actor_user_id == principal.user_id, AuditLog.action == ACTION, AuditLog.occurred_at >= since)
    )
    if (recent or 0) >= settings.speech_rate_limit_per_minute:
        raise RateLimitedError(60)


def transcribe(
    db: Session,
    settings: Settings,
    audit: AuditService,
    transcriber: Transcriber,
    principal: Principal,
    *,
    data: bytes,
    language: str | None,
) -> TranscriptionResponse:
    if not transcriber.available():
        raise SpeechUnavailableError()
    if len(data) > settings.speech_max_audio_bytes:
        raise AudioTooLargeError()
    if not data:
        raise UnreadableAudioError("EMPTY_AUDIO")
    kind = audio_kind(data)
    if kind is None:
        raise UnsupportedAudioError()
    _check_rate(db, settings, principal)
    meta = {"mime_type": kind, "size_bytes": len(data), "speech_engine": transcriber.name}
    try:
        result = transcriber.transcribe(data, language if language in LANGUAGES else None)
    except AudioError as exc:
        audit.record(ACTION, AuditOutcome.FAILURE, actor=principal, resource_type="chat_audio",
                     reason_code=exc.reason, metadata=meta)
        raise UnreadableAudioError(exc.reason) from None
    except SpeechUnavailable as exc:
        logger.warning("speech_unavailable", extra={"reason": str(exc)})
        raise SpeechUnavailableError() from None
    audit.record(ACTION, AuditOutcome.SUCCESS, actor=principal, resource_type="chat_audio",
                 metadata={**meta, "audio_ms": result.audio_ms, "language": result.language,
                           "latency_ms": result.processing_ms})
    return TranscriptionResponse(text=result.text, language=result.language, audio_ms=result.audio_ms,
                                 processing_ms=result.processing_ms, engine=transcriber.name)
