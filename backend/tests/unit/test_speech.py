"""IHSA 2.0 Phase 12: speech-to-text helpers (no model needed)."""

import io
import wave

import pytest

from app.core.config import get_settings
from app.speech import tinyasr, transcription
from app.speech.transcription import (
    VOCABULARY,
    AudioError,
    DisabledTranscriber,
    SpeechUnavailable,
    TinyAsrTranscriber,
    audio_kind,
    build_transcriber,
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
    assert isinstance(build_transcriber(on), TinyAsrTranscriber)


def _local(tmp_path, **update):
    return TinyAsrTranscriber(get_settings().model_copy(update={"speech_model_dir": str(tmp_path), **update}))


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


def test_a_short_file_that_unpacks_to_hours_is_cut_off(tmp_path):
    samples = transcription.decode_audio(wav(60), max_seconds=5)
    assert len(samples) // 4 < 10 * transcription.SAMPLE_RATE


def test_other_sample_rates_are_converted():
    assert abs(len(transcription.decode_audio(wav(2, rate=48_000), 60)) // 4 - 2 * transcription.SAMPLE_RATE) < 200


def _fill(folder):
    for name in tinyasr.SHA256:
        (folder / name).write_bytes(b"not the real file")


def test_a_file_that_is_not_the_pinned_one_is_never_used(tmp_path):
    _fill(tmp_path)
    t = _local(tmp_path)
    assert t.available()
    with pytest.raises(SpeechUnavailable, match="unexpected contents"):
        t.transcribe(wav(1), "en")


def test_one_missing_language_file_makes_voice_unavailable(tmp_path):
    _fill(tmp_path)
    (tmp_path / tinyasr.MODELS["te"]).unlink()
    assert not _local(tmp_path).available()


class FakeEngine:
    made = 0
    heard: str | None = None
    sure = 0.9
    silent: tuple[str, ...] = ()
    fail = False

    def __init__(self, folder):
        type(self).made += 1

    def detect(self, samples):
        return self.heard, self.sure

    def transcribe(self, samples, language, hint):
        if self.fail:
            raise tinyasr.EngineError("stopped")
        return "" if language in self.silent else f"{language}:{hint is not None}"


@pytest.fixture
def engine(tmp_path, monkeypatch):
    _fill(tmp_path)
    fake = type("Engine", (FakeEngine,), {})
    monkeypatch.setattr(transcription, "TinyAsr", fake)
    return fake


def test_the_chosen_language_is_used_and_only_english_gets_the_word_list(tmp_path, engine):
    t = _local(tmp_path)
    assert [t.transcribe(wav(1), code).text for code in ("en", "hi", "te")] == ["en:True", "hi:False", "te:False"]
    assert engine.made == 1


def test_without_a_language_the_detector_chooses_and_silence_means_english(tmp_path, engine):
    t = _local(tmp_path)
    engine.heard, engine.sure = "te", 0.3
    assert t.transcribe(wav(1), None).language == "te"
    engine.heard = None
    assert t.transcribe(wav(1), None).language == "en"


def test_speech_in_another_language_than_the_chat_is_recognised(tmp_path, engine):
    engine.heard = "te"
    heard = _local(tmp_path).transcribe(wav(1), "en")
    assert (heard.language, heard.text) == ("te", "te:False")


def test_an_unsure_detector_does_not_overrule_the_chat_language(tmp_path, engine):
    engine.heard, engine.sure = "hi", 0.5
    assert _local(tmp_path).transcribe(wav(1), "en").language == "en"


def test_when_the_chat_language_gives_no_words_the_heard_language_is_tried(tmp_path, engine):
    engine.heard, engine.sure, engine.silent = "hi", 0.5, ("en",)
    heard = _local(tmp_path).transcribe(wav(1), "en")
    assert (heard.language, heard.text) == ("hi", "hi:False")
    engine.silent = ("en", "hi")
    heard = _local(tmp_path).transcribe(wav(1), "en")
    assert (heard.language, heard.text) == ("en", "")


def test_a_stopped_engine_is_replaced_for_the_next_recording(tmp_path, engine):
    t = _local(tmp_path)
    engine.fail = True
    with pytest.raises(SpeechUnavailable):
        t.transcribe(wav(1), "en")
    engine.fail = False
    assert t.transcribe(wav(1), "en").text == "en:True"
    assert engine.made == 2


def test_words_are_joined_with_spaces_except_where_the_engine_says_not_to():
    words = [{"text": "$"}, {"text": "40", "join": True}, {"text": "copay."}]
    assert tinyasr.join_words(words) == "$40 copay."
    assert tinyasr.join_words([]) == ""


@pytest.mark.skipif(not build_transcriber(get_settings()).available(), reason="speech model not downloaded")
def test_the_real_engine_hears_nothing_in_silence():
    t = build_transcriber(get_settings())
    assert t.transcribe(wav(1), "en").text == ""
    assert t.transcribe(wav(1), None).language == "en"
