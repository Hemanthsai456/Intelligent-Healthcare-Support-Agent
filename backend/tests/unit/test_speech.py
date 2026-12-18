"""IHSA 2.0 Phase 12: speech-to-text helpers (no model needed)."""

import io
import wave

import pytest

from app.core.config import get_settings
from app.speech.transcription import (
    VOCABULARY,
    AudioError,
    DisabledTranscriber,
    LocalWhisperTranscriber,
    SpeechUnavailable,
    audio_kind,
    build_transcriber,
    pick_language,
)


def wav(seconds: float, rate: int = 16_000) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(b"\x00\x00" * int(seconds * rate))
    return buf.getvalue()


@pytest.mark.parametrize(
    ("data", "kind"),
    [
        (b"\x1a\x45\xdf\xa3" + b"\x00" * 20, "webm"),
        (b"OggS" + b"\x00" * 20, "ogg"),
        (b"RIFF\x00\x00\x00\x00WAVEfmt ", "wav"),
        (b"\x00\x00\x00\x20ftypM4A " + b"\x00" * 8, "mp4"),
        (b"ID3\x04" + b"\x00" * 20, "mp3"),
        (b"\xff\xfb\x90\x00" + b"\x00" * 20, "mp3"),
        (b"%PDF-1.7\n", None),
        (b"\x89PNG\r\n\x1a\n", None),
        (b"", None),
    ],
)
def test_audio_kind_reads_the_bytes_not_the_name(data, kind):
    assert audio_kind(data) == kind


def test_pick_language_keeps_to_the_app_languages():
    assert pick_language([("ta", 0.6), ("te", 0.3), ("en", 0.1)]) == "te"
    assert pick_language([("hi", 0.2), ("en", 0.7)]) == "en"
    assert pick_language([("fr", 0.9)]) == "en"


def test_vocabulary_hint_is_english_only_and_names_no_one():
    assert set(VOCABULARY) == {"en"}
    assert "copay" in VOCABULARY["en"]
    assert "SYN-" not in VOCABULARY["en"] and "$" not in VOCABULARY["en"]


def test_disabled_transcriber():
    t = DisabledTranscriber()
    assert not t.available()
    with pytest.raises(SpeechUnavailable):
        t.transcribe(wav(1), "en")


def test_build_transcriber_follows_the_setting():
    settings = get_settings()
    off = settings.model_copy(update={"speech_engine": "disabled"})
    on = settings.model_copy(update={"speech_engine": "local"})
    assert isinstance(build_transcriber(off), DisabledTranscriber)
    assert isinstance(build_transcriber(on), LocalWhisperTranscriber)


def _local(tmp_path, **update):
    return LocalWhisperTranscriber(get_settings().model_copy(update={"speech_model_dir": str(tmp_path), **update}))


def test_missing_model_is_reported_unavailable(tmp_path):
    t = _local(tmp_path)
    assert not t.available()
    with pytest.raises(SpeechUnavailable, match="model_missing"):
        t.transcribe(wav(1), "en")


def test_unreadable_audio(tmp_path):
    with pytest.raises(AudioError) as err:
        _local(tmp_path).transcribe(b"OggS not really audio", "en")
    assert err.value.reason == "UNREADABLE_AUDIO"


def test_empty_audio(tmp_path):
    with pytest.raises(AudioError) as err:
        _local(tmp_path).transcribe(wav(0), "en")
    assert err.value.reason == "EMPTY_AUDIO"


def test_too_long_audio_is_refused_before_the_model_runs(tmp_path):
    with pytest.raises(AudioError) as err:
        _local(tmp_path, speech_max_seconds=5).transcribe(wav(6), "en")
    assert err.value.reason == "AUDIO_TOO_LONG"
