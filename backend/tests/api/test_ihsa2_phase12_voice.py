"""IHSA 2.0 Phase 12: voice input through /api/v1/chat/transcriptions (a stand-in transcriber, no model)."""

import pytest

from app.core.config import get_settings
from app.speech.transcription import AudioError, SpeechUnavailable, Transcript, get_transcriber
from tests.conftest import ADMIN_A, AGENT_A, MEMBER_A, PROVIDER_A
from tests.helpers import assert_error, latest_audit
from tests.unit.test_speech import wav

pytestmark = pytest.mark.postgres
URL = "/api/v1/chat/transcriptions"
SAID = "What is my copay for a specialist visit?"


class FakeTranscriber:
    name = "fake"

    def __init__(self, *, available=True, error=None, text=SAID):
        self._available, self._error, self._text = available, error, text
        self.calls: list[tuple[int, str | None]] = []

    def available(self):
        return self._available

    def transcribe(self, audio, language):
        self.calls.append((len(audio), language))
        if self._error:
            raise self._error
        return Transcript(text=self._text, language=language or "en", audio_ms=1000, processing_ms=12)


@pytest.fixture
def use_transcriber(app):
    def _use(fake):
        app.dependency_overrides[get_transcriber] = lambda: fake
        return fake

    yield _use
    app.dependency_overrides.pop(get_transcriber, None)


def _post(client, headers, data=None, language=None, name="voice.webm", mime="audio/webm"):
    form = {"language": language} if language else {}
    return client.post(URL, headers=headers, files={"file": (name, data if data is not None else wav(1), mime)},
                       data=form)


def test_requires_sign_in(client):
    assert_error(client.post(URL, files={"file": ("a.wav", wav(1), "audio/wav")}), 401, "UNAUTHENTICATED")
    assert_error(client.get("/api/v1/chat/speech"), 401, "UNAUTHENTICATED")


def test_status_reports_availability_and_limits(client, auth, use_transcriber):
    use_transcriber(FakeTranscriber())
    body = client.get("/api/v1/chat/speech", headers=auth(MEMBER_A)).json()
    assert body["available"] is True and body["engine"] == "fake"
    assert body["languages"] == ["en", "hi", "te"]
    assert body["max_seconds"] == get_settings().speech_max_seconds
    use_transcriber(FakeTranscriber(available=False))
    assert client.get("/api/v1/chat/speech", headers=auth(MEMBER_A)).json()["available"] is False


def test_transcribes_and_audits_without_the_words(client, auth, use_transcriber):
    fake = use_transcriber(FakeTranscriber())
    response = _post(client, auth(MEMBER_A), language="en", name="a.wav", mime="audio/wav")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body == {"text": SAID, "language": "en", "audio_ms": 1000, "processing_ms": 12, "engine": "fake"}
    assert fake.calls == [(len(wav(1)), "en")]
    event = latest_audit("CHAT_AUDIO_TRANSCRIBED")
    assert event.outcome == "SUCCESS" and event.resource_type == "chat_audio"
    assert event.event_metadata["mime_type"] == "wav" and event.event_metadata["language"] == "en"
    assert SAID not in str(event.event_metadata) and "copay" not in str(event.event_metadata)


def test_nothing_is_sent_to_the_chat_by_transcribing(client, auth, use_transcriber):
    use_transcriber(FakeTranscriber())
    before = client.get("/api/v1/chat/sessions", headers=auth(PROVIDER_A)).json()["items"]
    assert _post(client, auth(PROVIDER_A)).status_code == 200
    assert client.get("/api/v1/chat/sessions", headers=auth(PROVIDER_A)).json()["items"] == before


def test_every_chat_role_may_use_voice(client, auth, use_transcriber):
    use_transcriber(FakeTranscriber())
    for user in (AGENT_A, ADMIN_A):
        assert _post(client, auth(user), language="hi").json()["language"] == "hi"


def test_language_without_one_lets_the_model_choose(client, auth, use_transcriber):
    fake = use_transcriber(FakeTranscriber())
    assert _post(client, auth(MEMBER_A)).status_code == 200
    assert fake.calls[-1][1] is None


def test_unknown_language_is_rejected(client, auth, use_transcriber):
    use_transcriber(FakeTranscriber())
    assert_error(_post(client, auth(MEMBER_A), language="fr"), 422, "VALIDATION_ERROR")


def test_not_audio_is_rejected_by_its_bytes(client, auth, use_transcriber):
    fake = use_transcriber(FakeTranscriber())
    assert_error(_post(client, auth(MEMBER_A), data=b"%PDF-1.7\nnot audio", name="x.webm"), 415,
                 "UNSUPPORTED_AUDIO")
    assert fake.calls == []


def test_too_large_is_rejected_before_transcribing(client, auth, use_transcriber):
    fake = use_transcriber(FakeTranscriber())
    data = b"OggS" + b"\x00" * get_settings().speech_max_audio_bytes
    assert_error(_post(client, auth(MEMBER_A), data=data, name="x.ogg", mime="audio/ogg"), 413, "AUDIO_TOO_LARGE")
    assert fake.calls == []


def test_unreadable_audio_is_a_clear_error_and_audited(client, auth, use_transcriber):
    use_transcriber(FakeTranscriber(error=AudioError("AUDIO_TOO_LONG")))
    err = assert_error(_post(client, auth(MEMBER_A)), 422, "UNREADABLE_AUDIO")
    assert err["details"] == [{"field": "file", "issue": "AUDIO_TOO_LONG"}]
    event = latest_audit("CHAT_AUDIO_TRANSCRIBED")
    assert event.outcome == "FAILURE" and event.reason_code == "AUDIO_TOO_LONG"


def test_unavailable_engine_says_to_type_instead(client, auth, use_transcriber):
    use_transcriber(FakeTranscriber(available=False))
    assert_error(_post(client, auth(MEMBER_A)), 503, "SPEECH_UNAVAILABLE")
    use_transcriber(FakeTranscriber(error=SpeechUnavailable("model_missing")))
    assert_error(_post(client, auth(MEMBER_A)), 503, "SPEECH_UNAVAILABLE")


def test_rate_limited_per_user(client, auth, app, use_transcriber):
    use_transcriber(FakeTranscriber())
    settings = get_settings().model_copy(update={"speech_rate_limit_per_minute": 2})
    app.dependency_overrides[get_settings] = lambda: settings
    try:
        codes = [_post(client, auth(AGENT_A)).status_code for _ in range(4)]
    finally:
        app.dependency_overrides.pop(get_settings, None)
    assert codes[-1] == 429
