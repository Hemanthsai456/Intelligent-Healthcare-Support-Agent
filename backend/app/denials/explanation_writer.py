"""Words the facts of an explanation (Phase 4): fixed text, optionally reworded by the configured language model.

The model gets one sentence per fact and may only say it more simply. Values are replaced by placeholders before the
text is sent and put back afterwards. Each sentence it returns is checked on its own; one that fails, or is missing,
keeps the fixed wording. If the model can't be reached the whole text stays fixed, and the result says so."""

from __future__ import annotations

import logging
from dataclasses import dataclass, replace
from typing import Any, Protocol, cast

from app.denials import explanation_prompt as prompt
from app.denials.explanation import Fact, Sentence, render
from app.denials.explanation_checks import reworded_problem
from app.denials.explanation_text import LABELS, TEXT
from app.rag.errors import AIServiceUnavailableError
from app.services.translation import TranslationUnavailable, protect, restore

logger = logging.getLogger(__name__)
FIXED_TEXT, REWORDED, FALLBACK = "FIXED_TEXT", "LANGUAGE_MODEL_REWORDED", "FIXED_TEXT_MODEL_UNAVAILABLE"
METHODS = (FIXED_TEXT, REWORDED, FALLBACK)
MAX_TOKENS = 4000  # Telugu and Hindi need several times as many tokens as English


class JsonModel(Protocol):
    def complete_json(self, system: str, user: str, schema: dict[str, Any], *, max_tokens: int) -> dict[str, Any]: ...


@dataclass
class Written:
    sentences: list[Sentence]
    method: str
    reworded: int = 0
    rejected: dict[str, int] | None = None  # why reworded sentences were thrown away; counts only


def masked_sentence(fact: Fact, language: str) -> tuple[str, list[str]]:
    """The fixed wording with every filled-in value as a placeholder."""
    text, kept = TEXT[fact.key][language], []
    for name, value in fact.params.items():
        if "{" + name + "}" not in text:
            continue
        if value.startswith("@"):
            text = text.replace("{" + name + "}", LABELS[value[1:]][language])
        else:
            text = text.replace("{" + name + "}", f"<<{len(kept)}>>")
            kept.append(value)
    return text, kept


def write(facts: list[Fact], language: str, generator: Any) -> Written:
    fixed = render(facts, language)
    if not hasattr(generator, "complete_json"):
        return Written(fixed, FIXED_TEXT)
    by_id = {f.fact_id: f for f in facts if f.rewordable}
    masked = {i: masked_sentence(f, language) for i, f in by_id.items()}
    if not by_id:
        return Written(fixed, FIXED_TEXT)
    items = [{"fact_id": i, "sentence": masked[i][0], "quote": protect(by_id[i].quote or "")[0]} for i in by_id]
    try:
        data = cast(JsonModel, generator).complete_json(prompt.system_prompt(language), prompt.user_message(items),
                                                        prompt.OUTPUT_SCHEMA, max_tokens=MAX_TOKENS)
    except AIServiceUnavailableError as exc:
        logger.warning("denial_explanation_model_unavailable", extra={"reason": exc.reason})  # never the text
        return Written(fixed, FALLBACK)
    rows = data.get("sentences")
    returned: dict[str, str] = {}
    for row in rows if isinstance(rows, list) else []:
        if isinstance(row, dict) and isinstance(row.get("text"), str) and row.get("fact_id") in by_id:
            returned.setdefault(row["fact_id"], row["text"])
    rejected: dict[str, int] = {}
    out, reworded = [], 0
    for s in fixed:
        if s.fact_id not in by_id:
            out.append(s)
            continue
        text, problem = "", "NOT_RETURNED"
        if s.fact_id in returned:
            text, problem = _restored(returned[s.fact_id], masked[s.fact_id][1], s, language)
        if problem:
            rejected[problem] = rejected.get(problem, 0) + 1
            out.append(s)
        else:
            reworded += 1
            out.append(replace(s, text=text, wording="LANGUAGE_MODEL"))
    return Written(out, REWORDED if reworded else FALLBACK, reworded, rejected)


def _restored(raw: str, kept: list[str], original: Sentence, language: str) -> tuple[str, str]:
    if any(ch.isdigit() for ch in _without_placeholders(raw, len(kept))):  # any script's digits
        return "", "VALUE_CHANGED"
    try:
        text = " ".join(restore(raw, kept).split())
    except TranslationUnavailable:
        return "", "VALUE_CHANGED"
    return text, reworded_problem(text, original, language, original.quote or "") or ""


def _without_placeholders(text: str, count: int) -> str:
    for i in range(count):
        text = text.replace(f"<<{i}>>", "", 1)
    return text
