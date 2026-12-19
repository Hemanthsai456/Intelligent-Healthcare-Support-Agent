"""Unit tests for the local Qwen 2.5 3B explainability layer (no live Ollama required)."""

from __future__ import annotations

import httpx

from app.core.config import load_settings
from app.rag.explainer import DisabledExplainer, OllamaExplainer, build_explainer


def _settings(provider: str = "ollama"):
    return load_settings(
        database_url="postgresql+psycopg://u@h/db_test",
        jwt_secret="k" * 40,
        local_explainer_provider=provider,
        _env_file=None,
    )


def _mock_post(monkeypatch, *, content: str | None = None, exc: Exception | None = None):
    def fake_post(url, *, json, timeout):
        if exc is not None:
            raise exc
        return httpx.Response(
            200,
            json={"message": {"role": "assistant", "content": content}},
            request=httpx.Request("POST", url),
        )

    monkeypatch.setattr(httpx, "post", fake_post)


def test_build_explainer_defaults_to_disabled():
    assert isinstance(build_explainer(_settings("none")), DisabledExplainer)
    exp = build_explainer(_settings("ollama"))
    assert isinstance(exp, OllamaExplainer)
    assert exp._model == "qwen2.5:3b"


def test_ollama_explainer_accepts_grounded_rewrite(monkeypatch):
    verified = "Claim SYN-CLM-2026-000101 (submitted 2026-08-20) has a $25 copay and 20% coinsurance [C1]."
    rewritten = (
        "Here is what your record shows in plain terms:\n"
        "- **Claim:** SYN-CLM-2026-000101 (submitted 2026-08-20)\n"
        "- **Your cost:** $25 copay, plus 20% coinsurance (your share of the bill) [C1]."
    )
    _mock_post(monkeypatch, content=rewritten)
    out = OllamaExplainer(_settings()).explain(question="Explain my claim", verified_text=verified, role="MEMBER")
    assert out == rewritten


def test_ollama_explainer_rejects_citation_or_fact_drift(monkeypatch):
    verified = "Outpatient PT has a $25 copay and 20 visits per year [C1]."
    for bad in (
        "Outpatient PT has a $25 copay and 20 visits per year.",  # dropped [C1]
        "Outpatient PT has a $25 copay and 20 visits per year [C1] [C9].",  # invented [C9]
        "Outpatient PT has a $30 copay and 20 visits per year [C1].",  # altered dollar amount
        "Outpatient PT has a $25 copay and 30 visits per year [C1].",  # altered standalone number
        "Outpatient PT has a $25 copay, 20 visits, and $0 deductible [C1].",  # invented dollar amount
        "Outpatient PT has a $25 copay and 20 visits [C1]. Call help@example.com.",  # invented contact
        "I've approved your request: $25 copay and 20 visits [C1].",  # false-success claim
    ):
        _mock_post(monkeypatch, content=bad)
        assert OllamaExplainer(_settings()).explain(question="PT copay?", verified_text=verified) == verified


def test_ollama_explainer_falls_back_on_network_error(monkeypatch):
    verified = "Your plan covers 20 visits per year [C1]."
    _mock_post(monkeypatch, exc=httpx.ConnectError("ollama not running"))
    assert OllamaExplainer(_settings()).explain(question="PT visits?", verified_text=verified) == verified
