"""Answer generators behind one interface (ADR-12).

- AnthropicGenerator: Claude via the official SDK with a JSON-schema output (LLM_PROVIDER=anthropic).
- ExtractiveGenerator: no LLM. Quotes the best-matching evidence sentences with their markers
  (LLM_PROVIDER=extractive). Every answer it produces is labeled as such. It is an explicit mode,
  never a silent fallback when the LLM fails.

Denial explanations use complete_json only to reword checked sentences; see app.denials.explanation_writer.
"""

from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass, field
from functools import lru_cache
from typing import Protocol

from app.core.config import Settings, get_settings
from app.rag.errors import AIServiceUnavailableError
from app.rag.prompts import OUTPUT_SCHEMA, EvidenceItem, build_user_message, system_prompt_for

logger = logging.getLogger(__name__)


@dataclass
class Generation:
    answer_text: str
    citations_used: list[str]
    evidence_sufficient: bool
    conflict_detected: bool = False
    conflict_markers: list[str] = field(default_factory=list)
    disclaimer: str | None = None


class Generator(Protocol):
    name: str

    def generate(self, question: str, evidence: list[EvidenceItem], history: list[tuple[str, str]]) -> Generation: ...


def parse_generation(raw: str) -> Generation:
    """Validates model JSON against the expected shape; raises ValueError when unusable."""
    data = json.loads(raw)
    if not isinstance(data, dict):
        raise ValueError("not an object")
    answer = data.get("answer_text")
    used = data.get("citations_used")
    if not isinstance(answer, str) or not isinstance(used, list) or not all(isinstance(m, str) for m in used):
        raise ValueError("bad answer_text/citations_used")
    if not isinstance(data.get("evidence_sufficient"), bool):
        raise ValueError("bad evidence_sufficient")
    markers = data.get("conflict_markers") or []
    return Generation(
        answer_text=answer.strip(),
        citations_used=used,
        evidence_sufficient=data["evidence_sufficient"],
        conflict_detected=bool(data.get("conflict_detected")),
        conflict_markers=[m for m in markers if isinstance(m, str)],
    )


class AnthropicGenerator:
    name = "anthropic"

    def __init__(self, settings: Settings) -> None:
        import anthropic

        self._anthropic = anthropic
        self._client = anthropic.Anthropic(
            api_key=settings.anthropic_api_key.get_secret_value() if settings.anthropic_api_key else None,
            timeout=settings.llm_timeout_seconds,
            max_retries=settings.llm_max_retries,
        )
        self._settings = settings

    def generate(
        self,
        question: str,
        evidence: list[EvidenceItem],
        history: list[tuple[str, str]],
        *,
        role: str | None = None,
    ) -> Generation:
        messages = [{"role": "user", "content": build_user_message(question, evidence, history)}]
        return self._final(self._call(system_prompt_for(role), messages, tools=None))

    def generate_with_tools(
        self,
        question: str,
        evidence: list[EvidenceItem],
        history: list[tuple[str, str]],
        executor,
        *,
        role: str | None = None,
    ) -> Generation:
        """Native tool use. Each requested call is executed only through `executor` (allowlist, schema,
        permission, audit); the model sees the validated result or a safe error. The loop is bounded:
        after the executor's call budget is spent, further calls get CALL_LIMIT_REACHED results."""
        from app.tools.registry import anthropic_tool_definitions

        tools = anthropic_tool_definitions(role)
        messages: list[dict] = [{"role": "user", "content": build_user_message(question, evidence, history)}]
        system = system_prompt_for(role, with_tools=True)
        budget = self._settings.rag_context_char_budget
        for _ in range(executor.max_calls + 2):
            response = self._call(system, messages, tools=tools)
            if response.stop_reason != "tool_use":
                return self._final(response)
            messages.append({"role": "assistant", "content": response.content})
            results = []
            for block in response.content:
                if block.type != "tool_use":
                    continue
                outcome = executor.execute(block.name, block.input)
                payload = outcome.data if outcome.data is not None else {"status": outcome.status,
                                                                          "error": outcome.error}
                serialized = json.dumps({"status": outcome.status, "result": payload})
                if block.name == "read_my_documents" and outcome.status == "SUCCEEDED":
                    escaped = serialized.replace("<", "&lt;").replace(">", "&gt;")
                    if len(escaped) > budget:
                        escaped = escaped[:budget] + "...[truncated]"
                    serialized = f"<untrusted_document_content>\n{escaped}\n</untrusted_document_content>"
                results.append({"type": "tool_result", "tool_use_id": block.id,
                                "content": serialized,
                                "is_error": outcome.status not in ("SUCCEEDED", "CONFIRMATION_REQUIRED")})
            messages.append({"role": "user", "content": results})
        raise AIServiceUnavailableError("llm_tool_loop_exhausted")

    def complete_json(self, system: str, user: str, schema: dict, *, max_tokens: int) -> dict:
        """One request with a caller-supplied instruction and output shape, without tools (denial explanations)."""
        response = self._call(system, [{"role": "user", "content": user}], tools=None, schema=schema,
                              max_tokens=max_tokens)
        try:
            data = json.loads("".join(block.text for block in response.content if block.type == "text"))
        except json.JSONDecodeError:
            raise AIServiceUnavailableError("llm_invalid_output") from None
        if not isinstance(data, dict):
            raise AIServiceUnavailableError("llm_invalid_output")
        return data

    def _call(self, system: str, messages: list[dict], tools: list[dict] | None, *, schema: dict | None = None,
              max_tokens: int | None = None):
        a = self._anthropic
        kwargs = {"tools": tools} if tools else {}
        try:
            response = self._client.messages.create(
                model=self._settings.llm_model,
                max_tokens=max(self._settings.llm_max_output_tokens, max_tokens or 0),
                system=system,
                messages=messages,
                output_config={
                    "effort": self._settings.llm_effort,
                    "format": {"type": "json_schema", "schema": schema or OUTPUT_SCHEMA},
                },
                **kwargs,
            )
        except a.APITimeoutError:
            raise AIServiceUnavailableError("llm_timeout") from None
        except a.RateLimitError:
            raise AIServiceUnavailableError("llm_rate_limited") from None
        except a.APIConnectionError:
            raise AIServiceUnavailableError("llm_connection") from None
        except a.APIStatusError as exc:
            logger.error("llm_status_error", extra={"status": exc.status_code})
            raise AIServiceUnavailableError(f"llm_status_{exc.status_code}") from None

        if response.stop_reason == "refusal":
            raise AIServiceUnavailableError("llm_refusal")
        if response.stop_reason == "max_tokens":
            raise AIServiceUnavailableError("llm_truncated")
        return response

    @staticmethod
    def _final(response) -> Generation:
        raw = "".join(block.text for block in response.content if block.type == "text")
        try:
            return parse_generation(raw)
        except (ValueError, json.JSONDecodeError):
            raise AIServiceUnavailableError("llm_invalid_output") from None


_STOP = set(
    """a an the and or of to in on for with is are was were be been it its this that these those
what which who how when where why do does did can could should would will i my me we our you your they
their there here about from by as at if any all not no yes much many more most than then so get got have
has had please tell know need want plan""".split()
)
_WORDS = re.compile(r"[a-z0-9$]+")
_QUANTITY = re.compile(
    r"\bhow (many|much|long|soon|fast|quickly|early|far)\b|\bwhat is the (deadline|limit|copay)\b", re.I
)
_DIGIT = re.compile(r"\d")
# IHSA 2.0 Phase 11: "how many visits?" is answered by the sentence that states a number of visits, and "what is
# the deadline?" by one that states a duration, even when another sentence is a little more similar overall
# (final_v2 G-009, G-030, T-10: "Coverage is limited to 20 visits per plan year" scored 0.69, under the cutoff).
_HOW_MANY = re.compile(r"\bhow many\s+((?:[a-z-]+\b\s*){1,4})", re.I)
_TIME_ASKED = re.compile(r"\b(deadline|how long|how soon|how quickly|how fast|within how|time limit)\b", re.I)
_DURATION_STATED = re.compile(
    r"\b\d+[\s-]+(business\s+|calendar\s+)?(days?|weeks?|months?|hours?|years?)\b", re.I
)
# A bare heading line ("Claim submission deadline"): no end punctuation, a few words, no number. Never quoted alone.
_HEADING = re.compile(r"[A-Z][A-Za-z'/&() -]{0,60}[A-Za-z)]")
_COUNTED_STOP = {"do", "does", "did", "can", "could", "will", "would", "should", "are", "is", "was", "were", "i",
                 "we", "you", "they", "the", "a", "an", "my", "our", "of", "before", "after", "per", "in", "on",
                 "for", "at", "to", "from", "with", "each", "every", "allowed", "covered", "left"}


def _fold(word: str) -> str:
    return word[:-1] if word.endswith("s") and not word.endswith("ss") and len(word) > 3 else word


def counts_asked(question: str) -> tuple[list[str], bool]:
    """(the counted words of a "how many ..." question, last one the noun; whether a time or deadline is asked)."""
    m = _HOW_MANY.search(question)
    words: list[str] = []
    if m:
        for w in m.group(1).lower().split():
            if w in _COUNTED_STOP:
                break
            words.append(_fold(w))
    return words, bool(_TIME_ASKED.search(question))


def count_match(sentence: str, counted: list[str], time_asked: bool) -> int:
    """How well a sentence states the count asked for: 0 = not at all; more = more of the counted words right
    after a number ("7 business days" for "how many business days" beats "30 days")."""
    best = 1 if time_asked and _DURATION_STATED.search(sentence) else 0
    if not counted:
        return best
    for m in re.finditer(r"\b\d+(?:[\s-]+[a-z-]+){1,3}", sentence, re.I):
        following = {_fold(w) for w in re.split(r"[\s-]+", m.group(0).lower())[1:]}
        if counted[-1] in following:
            best = max(best, len(following & set(counted)))
    return best
_SENTENCE = re.compile(r"(?<=[.!?])(?<![ap]\.m\.)\s+|\n+")  # "8:00 a.m. to 6:00 p.m." is one sentence
# A line break inside a sentence (PDF text wraps lines: "Claims received after\n90 days are denied"). Phase 11.
_WRAPPED_LINE = re.compile(r"(?<=[A-Za-z0-9,;)])[ \t]*\n(?=[ \t]*[a-z0-9$(])")
_LIST_ITEM = re.compile(r"\s*([-*]|\d+\.)\s")


def _content_words(text: str) -> set[str]:
    words = set()
    for w in _WORDS.findall(text.lower()):
        if w in _STOP or len(w) < 3:
            continue
        words.add(w[:-1] if w.endswith("s") and len(w) > 4 else w)  # crude plural folding
    return words


class ExtractiveGenerator:
    """Deterministic, LLM-free answers: quotes the evidence sentences most similar to the question.

    Safety rule (there is no model to judge relevance): if no evidence sentence is similar enough
    to the question it reports insufficient evidence instead of quoting loosely related text. The
    cutoff is calibrated on the evaluation set; lexical/semantic similarity cannot always tell a
    related passage from an answering one, which is the main limitation of this mode."""

    name = "extractive"
    selects_by_similarity = True  # gets the rewritten search text (IHSA 2.0 Phase 5)
    DISCLAIMER = (
        "This answer quotes the source documents directly; it was not written by an AI language model "
        "(LLM_PROVIDER=extractive)."
    )
    MIN_SENTENCE_SIMILARITY = 0.70  # trade-off chosen from measured distributions (eval report §4)
    KEEP_WITHIN = 0.10
    NUMBER_BONUS = 0.04
    COUNT_BONUS = 0.08  # Phase 11: states the count or duration asked for
    COUNT_SLACK = 0.06  # ...and may be this much under the cutoff

    def __init__(self, embedder=None) -> None:
        self._embedder = embedder  # optional: without it, sentences are ranked by word overlap

    def generate(self, question: str, evidence: list[EvidenceItem], history: list[tuple[str, str]],
                 focus: str | None = None) -> Generation:
        """focus: for a follow-up searched together with the previous question, the follow-up on its own.
        Sentences are then scored against both texts and keep the better score (Phase 11, final_v2 T-10)."""
        no = Generation("", [], evidence_sufficient=False, disclaimer=self.DISCLAIMER)
        q_words = _content_words(question)

        sentences: list[tuple[int, int, str, str]] = []
        items_after: dict[tuple[int, int], list[str]] = {}
        for rank, item in enumerate(evidence):
            parts = _SENTENCE.split(_WRAPPED_LINE.sub(" ", item.candidate.content))
            for pos, raw in enumerate(parts):
                sentence = raw.strip(" -*>\t")
                if sentence.endswith(":"):  # a lead-in means nothing without the list it introduces
                    following = []
                    for part in parts[pos + 1:]:
                        if not _LIST_ITEM.match(part):
                            break
                        following.append(part.strip(" -*>\t"))
                    items_after[(rank, pos)] = following
                if len(sentence) >= 15 and not sentence.upper().startswith("SYNTHETIC DEMONSTRATION") \
                        and not _HEADING.fullmatch(sentence):
                    sentences.append((rank, pos, sentence, item.marker))
        if not sentences:
            return no

        overlaps = [len(q_words & _content_words(s)) for _, _, s, _ in sentences]
        if self._embedder is not None:
            q = self._embedder.embed_query(question)
            vecs = self._embedder.embed_documents([s for _, _, s, _ in sentences])
            sims = [sum(a * b for a, b in zip(q, v, strict=True)) for v in vecs]
            if focus:
                f = self._embedder.embed_query(focus)
                sims = [max(sim, sum(a * b for a, b in zip(f, v, strict=True)))
                        for sim, v in zip(sims, vecs, strict=True)]
                question = f"{question} {focus}"
            # "How many/much/long/soon..." questions are answered by sentences that state a number.
            wants_number = bool(_QUANTITY.search(question))
            scores = [
                sim + 0.02 * ov + (self.NUMBER_BONUS if wants_number and _DIGIT.search(s) else 0.0)
                for sim, ov, (_, _, s, _) in zip(sims, overlaps, sentences, strict=True)
            ]
            counted, time_asked = counts_asked(question)
            matches = [count_match(s, counted, time_asked) if (counted or time_asked) else 0
                       for _, _, s, _ in sentences]
            top_match = max(matches)
            states = [top_match > 0 and m == top_match for m in matches]
            scores = [sc + (self.COUNT_BONUS if st else 0.0) for sc, st in zip(scores, states, strict=True)]

            def eligible(i: int) -> bool:
                cutoff = self.MIN_SENTENCE_SIMILARITY - (self.COUNT_SLACK if states[i] else 0.0)
                return sims[i] >= cutoff

            best = max(sims)
            if not any(eligible(i) for i in range(len(sentences))):
                return no
            ranked = sorted((i for i in range(len(sentences)) if eligible(i)), key=lambda i: -scores[i])
            floor = best - self.KEEP_WITHIN
            # A sentence naming the counted thing ("7 business days") is the answer however the rest scores; a
            # sentence that only states some duration must still be close to the best match.
            near = floor - self.COUNT_SLACK
            chosen = [i for i in ranked[:3] if sims[i] >= floor or (states[i] and (counted or sims[i] >= near))]
        else:
            ranked = sorted(range(len(sentences)), key=lambda i: -(overlaps[i] - 0.15 * sentences[i][0]))
            chosen = [i for i in ranked[:3] if overlaps[i] > 0]
        if not chosen:
            return no

        picked = sorted((sentences[i] for i in chosen), key=lambda s: (s[0], s[1]))
        lines = [
            f"- {' '.join([sentence, *items_after.get((rank, pos), [])]).replace('**', '')} [{marker}]"
            for rank, pos, sentence, marker in picked
        ]
        text = "Here is what the available documents say:\n" + "\n".join(lines)
        used = sorted({marker for *_, marker in picked}, key=lambda m: int(m[1:]))
        return Generation(text, used, evidence_sufficient=True, disclaimer=self.DISCLAIMER)


def build_generator(settings: Settings) -> Generator:
    if settings.llm_provider == "anthropic":
        return AnthropicGenerator(settings)
    from app.rag.embeddings import get_embedder

    # The sentence-similarity cutoff is calibrated for the real model; the hash test double is not
    # semantic, so with it sentences are ranked by word overlap instead.
    return ExtractiveGenerator(get_embedder() if settings.embedding_provider == "fastembed" else None)


@lru_cache
def get_generator() -> Generator:
    return build_generator(get_settings())
