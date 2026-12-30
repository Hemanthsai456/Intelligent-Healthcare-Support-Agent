"""The adapters around outside programs and models (Phase 7): what they do when the thing behind them is missing,
slow or broken. Nothing outside is called; the real models are measured by the evaluation scripts."""

import subprocess
import threading
from types import SimpleNamespace

import pytest
from sqlalchemy.exc import OperationalError

from app.core.config import get_settings
from app.documents import ocr
from app.jobs import worker as jobs
from app.rag.embeddings import FastEmbedEmbedder, HashEmbedder, build_embedder
from app.rag.errors import AIServiceUnavailableError
from app.services import health_service, translation

# --- embeddings ---------------------------------------------------------------------------------------------


class Vector(list):
    def tolist(self):
        return list(self)


def embedder(dim=2, **model):
    e = FastEmbedEmbedder("stub", 2, "unused")
    row = Vector([0.5] * dim)
    e._model = SimpleNamespace(**{"embed": lambda texts, batch_size: [row for _ in texts],
                                  "query_embed": lambda texts: [row], **model})
    return e


def broken(*_, **__):
    raise RuntimeError("private text of a customer")


def test_embeddings_have_the_configured_size_or_are_refused():
    assert embedder().embed_documents(["a", "b"]) == [[0.5, 0.5]] * 2 and embedder().embed_query("a") == [0.5, 0.5]
    for call in (lambda e: e.embed_documents(["a"]), lambda e: e.embed_query("a")):
        with pytest.raises(AIServiceUnavailableError) as error:
            call(embedder(dim=3))
        assert "dimension 3" in error.value.reason and "dimension" not in str(error.value)


def test_a_broken_embedding_model_is_unavailable_and_repeats_no_text(caplog):
    e = embedder(embed=broken, query_embed=broken)
    for call in (lambda: e.embed_documents(["a"]), lambda: e.embed_query("a")):
        with pytest.raises(AIServiceUnavailableError) as error:
            call()
        assert error.value.reason == "embedding_failed"
    assert "private text" not in caplog.text


def test_the_configured_embedder_is_built():
    settings = get_settings()
    assert isinstance(build_embedder(settings.model_copy(update={"embedding_provider": "hash"})), HashEmbedder)
    assert isinstance(build_embedder(settings.model_copy(update={"embedding_provider": "fastembed"})),
                      FastEmbedEmbedder)


# --- text recognition ---------------------------------------------------------------------------------------

TSV = "level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext\n"


def tesseract(monkeypatch, result=None, error=None):
    monkeypatch.setattr(ocr.shutil, "which", lambda name: "C:/tesseract.exe")

    def run(command, **kw):
        assert isinstance(command, list) and "shell" not in kw and kw["timeout"] == 5
        if error:
            raise error
        return result
    monkeypatch.setattr(ocr.subprocess, "run", run)
    return ocr.TesseractOcr("tesseract", "eng")


def test_recognised_words_are_grouped_into_lines(monkeypatch):
    words = [("1", "1", "91", "Claim"), ("1", "2", "89", "denied"), ("2", "1", "-1", "x")]
    rows = "".join(f"5\t1\t1\t1\t{line}\t{n}\t0\t0\t1\t1\t{sure}\t{word}\n" for line, n, sure, word in words)
    done = SimpleNamespace(returncode=0, stdout=(TSV + rows).encode())
    page = tesseract(monkeypatch, done).recognize(b"png", 5)
    assert page.text == "Claim denied" and page.mean_confidence == 90


@pytest.mark.parametrize(("result", "error", "expected"), [
    (None, subprocess.TimeoutExpired("t", 5), ocr.OcrTimeoutError), (None, OSError("no"), ocr.OcrFailedError),
    (SimpleNamespace(returncode=1, stdout=b""), None, ocr.OcrFailedError)])
def test_text_recognition_that_fails_says_so_instead_of_returning_an_empty_page(monkeypatch, result, error, expected):
    with pytest.raises(expected):
        tesseract(monkeypatch, result, error).recognize(b"png", 5)


def test_missing_and_disabled_text_recognition_is_never_a_result(monkeypatch):
    monkeypatch.setattr(ocr.shutil, "which", lambda name: None)
    for engine in (ocr.TesseractOcr("tesseract", "eng"), ocr.DisabledOcr()):
        assert not engine.available()
        with pytest.raises(ocr.OcrUnavailableError):
            engine.recognize(b"png", 5)


# --- translation --------------------------------------------------------------------------------------------


def translator(reply):
    anthropic = SimpleNamespace(AnthropicError=type("AnthropicError", (Exception,), {}))
    t = object.__new__(translation.AnthropicTranslator)
    t._anthropic, t._settings = anthropic, get_settings()

    def create(**kw):
        assert "2026-000101" not in kw["messages"][0]["content"]  # identifiers never leave
        if reply is None:
            raise anthropic.AnthropicError("private text")
        return SimpleNamespace(content=[SimpleNamespace(type="text", text=reply)])
    t._client = SimpleNamespace(messages=SimpleNamespace(create=create))
    return t


def test_a_translation_keeps_identifiers_and_is_refused_when_one_is_lost(caplog):
    text = "Claim SYN-CLM-2026-000101 was denied."
    assert translator("दावा <<0>>").translate(text, "hi") == "दावा SYN-CLM-2026-000101"
    for reply in ("दावा", "दावा <<0>> <<1>>", "", None):
        with pytest.raises(translation.TranslationUnavailable):
            translator(reply).translate(text, "hi")
    assert "private text" not in caplog.text


# --- readiness and the job worker --------------------------------------------------------------------------


def test_readiness_names_what_is_missing(monkeypatch, tmp_path):
    settings = get_settings().model_copy(update={"document_storage_dir": str(tmp_path / "files")})
    db = SimpleNamespace(scalar=lambda *_: "0001")
    monkeypatch.setattr(health_service, "ping", lambda db: None)
    behind = health_service.readiness(db, settings)
    assert behind.status == "not_ready" and behind.checks.schema_version == "behind"
    db.scalar = lambda *_: health_service._expected_head()
    assert health_service.readiness(db, settings).status == "ok"

    def down(db):
        raise OperationalError("select 1", {}, Exception("password=secret"))
    monkeypatch.setattr(health_service, "ping", down)
    lost = health_service.readiness(db, settings)
    assert (lost.status, lost.checks.database) == ("not_ready", "unavailable") and "secret" not in str(lost)
    (tmp_path / "file").write_text("x")
    full = settings.model_copy(update={"document_storage_dir": str(tmp_path / "file")})
    assert health_service.readiness(db, full).checks.document_storage == "unavailable"


def test_the_worker_survives_a_database_that_is_away_for_a_moment(monkeypatch):
    stop, seen = threading.Event(), []
    w = jobs.Worker(get_settings().model_copy(update={"worker_poll_seconds": 0.5}))
    monkeypatch.setattr(w, "heartbeat", lambda *a, **k: None)
    monkeypatch.setattr(stop, "wait", lambda seconds: None)

    def run_once():
        seen.append(1)
        if len(seen) == 1:
            raise OperationalError("select 1", {}, Exception("gone"))
        stop.set()
        return False
    monkeypatch.setattr(w, "run_once", run_once)
    w.run_forever(stop)
    assert len(seen) == 2
