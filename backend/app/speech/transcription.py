"""Speech to text behind one interface (IHSA 2.0 Phase 12).

The browser records a short clip and sends it to POST /chat/transcriptions. This module turns it into text with a
small local model (Telegram's TinyASR, on the CPU), so the audio never leaves this server: the project's rule is that
patient information is not sent to an external service without an approved privacy and security design. The
audio is decoded in memory and dropped after the request. It is not stored or logged, and neither is the text.

Only English, Hindi and Telugu (the app's languages) are produced. People often speak another language than the one
the chat is set to, so a small detector listens first; the chat's language is used when the detector isn't sure. The
text goes back to the person to check before it is sent as a chat message: speech recognition makes mistakes, mostly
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
from app.speech.tinyasr import SHA256, EngineError, TinyAsr

logger = logging.getLogger(__name__)

LANGUAGES = ("en", "hi", "te")
SAMPLE_RATE = 16_000
# How sure the detector must be to overrule the chat's language: the value TinyASR's own guide uses for 5 s of speech.
SURE = 0.6
# A short list of plan words the model listens for, so "copay" is not heard as "copy". English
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


class DisabledTranscriber:
    name = "disabled"

    def available(self) -> bool:
        return False

    def transcribe(self, audio: bytes, language: str | None) -> Transcript:
        raise SpeechUnavailable("disabled")


def decode_audio(audio: bytes, max_seconds: int) -> bytes:
    """Any supported recording as mono 16 kHz little-endian float32 samples. Decoding stops once the limit is
    passed, so a small file that unpacks to hours of sound can't fill the memory."""
    import av

    out = bytearray()
    limit = (max_seconds + 1) * SAMPLE_RATE * 4
    try:
        with av.open(io.BytesIO(audio), mode="r") as container:
            resampler = av.AudioResampler(format="flt", layout="mono", rate=SAMPLE_RATE)
            for frame in container.decode(audio=0):
                for part in resampler.resample(frame):
                    out += part.to_ndarray().astype("<f4").tobytes()
                if len(out) > limit:
                    return bytes(out)
            for part in resampler.resample(None):
                out += part.to_ndarray().astype("<f4").tobytes()
    except Exception as exc:  # PyAV raises many error types for damaged or unknown input
        raise AudioError("UNREADABLE_AUDIO") from exc
    return bytes(out)


class TinyAsrTranscriber:
    """TinyASR on the CPU. The engine and each language are loaded on first use and kept; calls run one at a
    time (a laptop-sized deployment)."""

    name = "local-tinyasr"

    def __init__(self, settings: Settings) -> None:
        self._dir = Path(settings.speech_model_dir)
        self._max_seconds = settings.speech_max_seconds
        self._engine: TinyAsr | None = None
        self._lock = threading.Lock()

    def available(self) -> bool:
        return all((self._dir / name).is_file() for name in SHA256)

    def transcribe(self, audio: bytes, language: str | None) -> Transcript:
        started = time.perf_counter()
        samples = decode_audio(audio, self._max_seconds)
        audio_ms = len(samples) // 4 * 1000 // SAMPLE_RATE
        if audio_ms == 0:
            raise AudioError("EMPTY_AUDIO")
        if audio_ms > self._max_seconds * 1000:
            raise AudioError("AUDIO_TOO_LONG")
        if not self.available():
            raise SpeechUnavailable("model_missing")
        with self._lock:
            try:
                if self._engine is None:
                    self._engine = TinyAsr(self._dir)
                heard, sure = self._engine.detect(samples)
                if heard and (sure >= SURE or language not in LANGUAGES):
                    language = heard
                elif language not in LANGUAGES:
                    language = "en"
                text = self._engine.transcribe(samples, language, VOCABULARY.get(language))
                if not text and heard and heard != language:  # the wrong language's model often returns nothing
                    text = self._engine.transcribe(samples, heard, VOCABULARY.get(heard))
                    language = heard if text else language
            except EngineError as exc:
                self._engine = None  # a stopped engine can't be used again; the next request starts a new one
                raise SpeechUnavailable(f"engine: {exc}") from exc
        return Transcript(text=text, language=language, audio_ms=audio_ms,
                          processing_ms=int((time.perf_counter() - started) * 1000))


def build_transcriber(settings: Settings) -> Transcriber:
    if settings.speech_engine == "local":
        return TinyAsrTranscriber(settings)
    return DisabledTranscriber()


@lru_cache
def get_transcriber() -> Transcriber:
    return build_transcriber(get_settings())
