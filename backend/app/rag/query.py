"""Query rewriting for document search (IHSA 2.0 Phase 5).

Only the text that is searched changes. The member's own question is what gets stored, shown, routed and
answered, and the rewrite is reported next to it. Three conservative steps:

1. Conversational references: a short follow-up ("what's the deadline for that?", "how fast do they
   respond?") is searched together with the previous question.
2. Abbreviations: a fixed list of plan and claims abbreviations is expanded, keeping the original token.
3. Spelling: a word of 5+ letters that is neither in the documents the caller may read nor a known
   English word (the embedding model's tokenizer vocabulary, plus a short common-word list) is replaced
   by a document word at Damerau-Levenshtein distance 1 (2 for words of 8+ letters) with the same first
   letter, when exactly one such word is closest. Real words are never "corrected" (so "dental" never
   becomes "denial"), and unknown words with no close match (e.g. "chiropractic") are left alone, so a
   question about something the documents don't cover still finds nothing.
"""

from __future__ import annotations

import glob
import json
import logging
import re
import time
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from threading import Lock
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.rag.intent import is_follow_up
from app.rag.retrieval import RetrievalScope
from app.rag.wording import plain_words

# Case-sensitive where the lowercase form is an ordinary word ("pa", "er").
ABBREVIATIONS: tuple[tuple[re.Pattern[str], str], ...] = tuple(
    (re.compile(p, flags), expansion) for p, flags, expansion in (
        (r"\bPCPs?\b", re.I, "primary care provider office visit"),
        (r"\b(ER|ED)\b", 0, "emergency room"),
        (r"\bE\.R\.", 0, "emergency room"),
        (r"\bOOP\b", re.I, "out-of-pocket"),
        (r"\bOON\b", re.I, "out-of-network"),
        (r"\bINN\b", 0, "in-network"),
        (r"\bEOBs?\b", re.I, "explanation of benefits"),
        (r"\bPA\b", 0, "prior authorization"),
        (r"\bCABG\b", re.I, "heart bypass surgery"),
        (r"\bRx\b", re.I, "prescription"),
        (r"\bmax\b", re.I, "maximum"),
        (r"\bappt\b", re.I, "appointment"),
        (r"\bdocs?\b", re.I, "doctor"),
    )
)
_FOLLOW_UP_EXTRA = re.compile(r"^(what if|how fast|how soon|how long|how early|and)\b|\b(they|their|one|there)\b",
                              re.I)
_WORD = re.compile(r"[A-Za-z][A-Za-z'-]+")
# Common English words that may be missing from the small document vocabulary but are not misspellings.
COMMON_WORDS = frozenset("""
about above after again against along already also although always among another anyone anything around
because become before behind being below between both bring cannot could didn doesn doing during each
either else enough even every everyone everything first found from given going gotten having hello
here however instead into itself just know later least less maybe might more most much must myself
never next none nothing often only other others otherwise ought ours over perhaps please quite rather
really right said same shall should since some someone something sometimes soon still such sure than
thank thanks that their theirs them themselves then there therefore these they thing things think this
those though through thus today together tomorrow too toward under unless until upon very want wanted
wants were what whatever when whenever where whether which while whom whose will with within without
would yesterday your yours yourself money people person someone sorry hey hi okay week weeks month
months year years day days time times thing world place great small large little long short high low
""".split())
logger = logging.getLogger(__name__)
_VOCAB_TTL_S = 300.0
_vocab_cache: dict[tuple, tuple[float, frozenset[str]]] = {}
_vocab_lock = Lock()


@dataclass(frozen=True)
class Rewrite:
    original: str
    search_text: str
    changes: list[str] = field(default_factory=list)  # human-readable, e.g. "specailist → specialist"


def _follows_up(question: str) -> bool:
    words = _WORD.findall(question)
    return is_follow_up(question) or (len(words) <= 8 and bool(_FOLLOW_UP_EXTRA.search(question.strip())))


def _distance(a: str, b: str, limit: int) -> int:
    """Damerau-Levenshtein (optimal string alignment), stopping early past `limit`."""
    if abs(len(a) - len(b)) > limit:
        return limit + 1
    prev2: list[int] = []
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i] + [0] * len(b)
        for j, cb in enumerate(b, 1):
            cur[j] = min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb))
            if i > 1 and j > 1 and ca == b[j - 2] and a[i - 2] == cb:
                cur[j] = min(cur[j], prev2[j - 2] + 1)
        if min(cur) > limit:
            return limit + 1
        prev2, prev = prev, cur
    return prev[-1]


@lru_cache
def known_words() -> frozenset[str]:
    """Whole English words from the local embedding model's tokenizer vocabulary (WordPiece), used only to
    tell a real word from a misspelling. Empty when the model isn't on disk (tests use the hash embedder)."""
    settings = get_settings()
    folder = "models--" + settings.embedding_model.replace("/", "--")
    pattern = str(Path(settings.embedding_cache_dir) / "*" / "snapshots" / "*" / "tokenizer.json")
    files = [f for f in glob.glob(pattern) if settings.embedding_model.split("/")[-1].lower() in f.lower()]
    files += glob.glob(str(Path(settings.embedding_cache_dir) / folder / "snapshots" / "*" / "tokenizer.json"))
    for f in files:
        try:
            vocab = json.loads(Path(f).read_text(encoding="utf-8"))["model"]["vocab"]
            return frozenset(w for w in vocab if w.isalpha() and w.islower())
        except (OSError, ValueError, KeyError, TypeError):
            continue
    logger.info("spelling_dictionary_unavailable")
    return frozenset()


def correct(word: str, vocabulary: frozenset[str], known: frozenset[str] = frozenset()) -> str | None:
    w = word.lower()
    if len(w) < 5 or w in vocabulary or w in COMMON_WORDS or w in known or not w.isalpha():
        return None
    limit = 2 if len(w) >= 8 else 1
    best: list[tuple[int, str]] = []
    for v in vocabulary:
        if v[0] != w[0] or abs(len(v) - len(w)) > limit:
            continue
        d = _distance(w, v, limit)
        if d <= limit:
            best.append((d, v))
    if not best:
        return None
    best.sort()
    if len(best) > 1 and best[0][0] == best[1][0]:
        return None  # ambiguous: leave the word as typed
    fixed = best[0][1]
    if fixed.rstrip("s") == w.rstrip("s"):
        return None  # only singular/plural differs: a real word, not a misspelling
    return fixed


_VOCAB_SQL = text(
    """
    SELECT c.content FROM document_chunks c JOIN knowledge_documents d ON d.id = c.document_id
    WHERE d.ingestion_status = 'INGESTED' AND d.collection = 'GENERAL'
      AND d.lifecycle_status IN ('ACTIVE', 'SUPERSEDED')
      AND d.audience && CAST(:audiences AS text[])
      AND (NOT :restrict_plan OR d.plan_id IS NULL OR d.plan_id = :plan_id)
    """
)


def vocabulary(db: Session, scope: RetrievalScope) -> frozenset[str]:
    """Words of the documents this caller may read (so a correction never points at hidden text)."""
    key: tuple[tuple[str, ...], UUID | None, bool] = (tuple(sorted(scope.audiences)), scope.plan_id,
                                                      scope.restrict_plan)
    now = time.monotonic()
    with _vocab_lock:
        hit = _vocab_cache.get(key)
        if hit and now - hit[0] < _VOCAB_TTL_S:
            return hit[1]
    words: set[str] = set()
    if scope.audiences:
        for (content,) in db.execute(_VOCAB_SQL, {"audiences": scope.audiences, "restrict_plan": scope.restrict_plan,
                                                  "plan_id": scope.plan_id}):
            for w in _WORD.findall(str(content)):  # "out-of-pocket" contributes "out", "of", "pocket"
                words.update(p.lower() for p in re.split(r"[-']", w) if p.isalpha())
    vocab = frozenset(words)
    with _vocab_lock:
        _vocab_cache[key] = (now, vocab)
    return vocab


def clear_cache() -> None:
    with _vocab_lock:
        _vocab_cache.clear()


def rewrite(question: str, history: list[tuple[str, str]], vocab: frozenset[str],
            known: frozenset[str] = frozenset()) -> Rewrite:
    changes: list[str] = []
    query = question
    if history and _follows_up(question):
        last_user = next((t for role, t in reversed(history) if role == "user"), "")
        if last_user:
            query = f"{last_user} {question}".strip()
            changes.append("searched together with the previous question")
    for pattern, expansion in ABBREVIATIONS:
        def _expand(m: re.Match[str], expansion: str = expansion) -> str:
            changes.append(f"{m.group(0)} → {expansion}")
            return f"{m.group(0)} {expansion}"
        query = pattern.sub(_expand, query)
    if vocab:
        def _fix(m: re.Match[str]) -> str:
            fixed = correct(m.group(0), vocab, known)
            if fixed is None:
                return m.group(0)
            changes.append(f"{m.group(0)} → {fixed}")
            return fixed
        query = _WORD.sub(_fix, query)
    return Rewrite(question, plain_words(query), changes)
