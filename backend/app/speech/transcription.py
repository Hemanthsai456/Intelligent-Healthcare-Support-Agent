"""Speech to text behind one interface (IHSA 2.0 Phase 12).

The browser records a short clip and sends it to POST /chat/transcriptions. This module turns it into text with a
local Whisper model (faster-whisper, CPU, int8), so the audio never leaves this server: the project's rule is that
patient information is not sent to an external service without an approved privacy and security design. The
audio is decoded in memory and dropped after the request. It is not stored or logged, and neither is the text.

Only English, Hindi and Telugu (the app's languages) are produced. The browser sends the chat's selected language;
only when none is given does the model guess, limited to those three (the guess costs a second pass). The text
goes back to the person to check before it is sent as a chat message: speech recognition makes mistakes, mostly
with names, numbers and IDs, and it is not medically validated."""

from __future__ import annotations

import io
import logging
import threading
import time
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Protocol

from app.core.config import Settings, get_settings

logger = logging.getLogger(__name__)

LANGUAGES = ("en", "hi", "te")
SAMPLE_RATE = 16_000
# A short list of plan words given to the model as earlier context, so "copay" is not heard as "copy". English
# only: an English hint could pull Hindi or Telugu speech towards English. It names no member, claim or amount.
VOCABULARY = {
    "en": "Health plan support: copay, coinsurance, deductible, out-of-pocket maximum, prior authorization, "
          "claim, EOB, in-network, specialist.",
}

# What a browser's MediaRecorder or a phone produces. The bytes are checked too, not only the declared type.
_SIGNATURES: tuple[tuple[str, int, bytes], ...] = (
    ("webm", 0, b"\x1a\x45\xdf\xa3"),
    ("ogg", 0, b"OggS"),
    ("wav", 8, b"WAVE"),
    ("mp4", 4, b"ftyp"),
    ("mp3", 0, b"ID3"),
)


class SpeechUnavailable(Exception):
    """Voice input is turned off, or the model or audio decoder could not be loaded."""


class AudioError(Exception):
    """The upload is not audio this service can read (reason is a stable code)."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


@dataclass(frozen=True)
class Transcript:
    text: str
    language: str
    audio_ms: int
    processing_ms: int


class Transcriber(Protocol):
    name: str

    def available(self) -> bool: ...

    def transcribe(self, audio: bytes, language: str | None) -> Transcript: ...


def audio_kind(data: bytes) -> str | None:
    """The container format from the file's own bytes, or None."""
    for kind, offset, magic in _SIGNATURES:
        if data[offset:offset + len(magic)] == magic:
            return kind
    if len(data) > 2 and data[0] == 0xFF and data[1] & 0xE0 == 0xE0:  # MPEG audio frame without an ID3 tag
        return "mp3"
    return None


def pick_language(probabilities: list[tuple[str, float]]) -> str:
    """The most likely of the app's languages; English when none of them was considered."""
    ranked = [(p, code) for code, p in probabilities if code in LANGUAGES]
    return max(ranked)[1] if ranked else "en"


class DisabledTranscriber:
    name = "disabled"

    def available(self) -> bool:
        return False

    def transcribe(self, audio: bytes, language: str | None) -> Transcript:
        raise SpeechUnavailable("disabled")


class LocalWhisperTranscriber:
    """faster-whisper on the CPU. The model is loaded on first use and kept; calls are serialised so one
    request at a time uses the CPU threads (a laptop-sized deployment)."""

    name = "local-whisper"

    def __init__(self, settings: Settings) -> None:
        self._dir = Path(settings.speech_model_dir)
        self._compute_type = settings.speech_compute_type
        self._threads = settings.speech_cpu_threads
        self._max_seconds = settings.speech_max_seconds
        self._model = None
        self._lock = threading.Lock()

    def available(self) -> bool:
        return (self._dir / "model.bin").is_file()

    def _load(self):
        if self._model is None:
            if not self.available():
                raise SpeechUnavailable("model_missing")
            try:
                from faster_whisper import WhisperModel
            except ImportError as exc:  # pragma: no cover - dependency is pinned in requirements.txt
                raise SpeechUnavailable("package_missing") from exc
            self._model = WhisperModel(str(self._dir), device="cpu", compute_type=self._compute_type,
                                       cpu_threads=self._threads, local_files_only=True)
        return self._model

    def transcribe(self, audio: bytes, language: str | None) -> Transcript:
        started = time.perf_counter()
        try:
            from faster_whisper import decode_audio
        except ImportError as exc:  # pragma: no cover
            raise SpeechUnavailable("package_missing") from exc
        try:
            samples = decode_audio(io.BytesIO(audio), sampling_rate=SAMPLE_RATE)
        except Exception as exc:  # PyAV raises many error types for damaged or unknown input
            raise AudioError("UNREADABLE_AUDIO") from exc
        audio_ms = int(len(samples) * 1000 / SAMPLE_RATE)
        if audio_ms == 0:
            raise AudioError("EMPTY_AUDIO")
        if audio_ms > self._max_seconds * 1000:
            raise AudioError("AUDIO_TOO_LONG")
        with self._lock:
            model = self._load()
            if language not in LANGUAGES:
                _, _, probabilities = model.detect_language(audio=samples, vad_filter=True)
                language = pick_language(probabilities)
            segments, _ = model.transcribe(samples, language=language, task="transcribe", beam_size=1,
                                           vad_filter=True, condition_on_previous_text=False,
                                           initial_prompt=VOCABULARY.get(language))
            text = " ".join(s.text.strip() for s in segments).strip()
        return Transcript(text=text, language=language, audio_ms=audio_ms,
                          processing_ms=int((time.perf_counter() - started) * 1000))


def build_transcriber(settings: Settings) -> Transcriber:
    if settings.speech_engine == "local":
        return LocalWhisperTranscriber(settings)
    return DisabledTranscriber()


@lru_cache
def get_transcriber() -> Transcriber:
    return build_transcriber(get_settings())
