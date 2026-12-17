"""IHSA 2.0 Phase 9: possibly related cases for staff review (roadmap 3.8, "semantic case similarity ...
not automatic case merging or decisions").

A case is compared with other cases the caller may already see (support_case_service decides which). The
score is the cosine similarity of the two summaries' embeddings (chat boilerplate removed), plus a weighted
keyword overlap, plus a small bonus when both name the same claim or procedure. Each suggestion says why it
was suggested. Nothing is merged, linked or changed, and suggestions below MIN_SCORE are not shown.

`rank` is pure (no database) so that `scripts/evaluate_similar_cases.py` scores the same code.
"""

from __future__ import annotations

import math
import re
from collections import OrderedDict
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import datetime

# Chosen on the development set only (data/evaluation/similar_cases/dev.json); see docs/ihsa-2.0/phase-9-*.md.
MIN_SCORE = 0.80  # best F1 on dev (hybrid, keyword weight 1.0)
ID_BONUS = 0.10
KEYWORD_WEIGHT = 1.0  # weight of keyword overlap (Jaccard) added to the cosine
TOP_K = 3
MAX_CANDIDATES = 300

_BOILERPLATE = re.compile(r"Support requested from the assistant\.\s*User's question:\s*|"
                          r"Earlier in this conversation they asked:\s*", re.I)
_IDS = re.compile(r"\bSYN-(?:CLM-\d{4}-\d{6}|PROC-[A-Z0-9-]+|M-\d{6})\b")
_WORD = re.compile(r"[a-z][a-z'-]{2,}")
_STOP = frozenset("""the and for with that this from have has had was were are you your our they their them what
when where which who why how can could would should will about into over under after before again still not
but any all its it's i'm i've i'd don't didn't isn't wasn't please thanks thank help need want like just also
there here been being does did doing case support request requested assistant question asked user member
conversation earlier claim claims""".split())


def _stem(word: str) -> str:
    """Very light normalisation so 'visits' matches 'visit' (no dictionary, English only)."""
    if len(word) > 4 and word.endswith("ies"):
        return word[:-3] + "y"
    if len(word) > 4 and word.endswith("s") and not word.endswith("ss"):
        return word[:-1]
    return word


def jaccard(a: set[str], b: set[str]) -> float:
    return len(a & b) / len(a | b) if a | b else 0.0


@dataclass(frozen=True)
class CaseText:
    key: str
    summary: str
    category: str
    claim_number: str | None = None
    status: str = "OPEN"
    created_at: datetime | None = None
    extra: dict = field(default_factory=dict, compare=False, hash=False)

    @property
    def text(self) -> str:
        return " ".join(_BOILERPLATE.sub(" ", self.summary).split())

    @property
    def identifiers(self) -> set[str]:
        found = set(_IDS.findall(self.summary))
        return found | ({self.claim_number} if self.claim_number else set())

    @property
    def keywords(self) -> set[str]:
        return {_stem(w.strip("'-")) for w in _WORD.findall(self.text.lower())} - _STOP


@dataclass(frozen=True)
class Match:
    case: CaseText
    score: float
    cosine: float
    reasons: list[str]


def cosine(a: Sequence[float], b: Sequence[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b, strict=False))
    na, nb = math.sqrt(sum(x * x for x in a)), math.sqrt(sum(y * y for y in b))
    return dot / (na * nb) if na and nb else 0.0


class EmbeddingCache:
    """Summary embeddings by case key and text (summaries are immutable after creation). In-process only."""

    def __init__(self, size: int = 2000) -> None:
        self._items: OrderedDict[tuple[str, str], list[float]] = OrderedDict()
        self._size = size

    def vectors(self, cases: Sequence[CaseText], embed: Callable[[list[str]], list[list[float]]]) -> list[list[float]]:
        missing = [c for c in cases if (c.key, c.text) not in self._items]
        if missing:
            for c, v in zip(missing, embed([c.text for c in missing]), strict=True):
                self._items[(c.key, c.text)] = v
        out = []
        for c in cases:
            self._items.move_to_end((c.key, c.text))
            out.append(self._items[(c.key, c.text)])
        while len(self._items) > self._size:
            self._items.popitem(last=False)
        return out


def rank(target: CaseText, candidates: Sequence[CaseText], embed: Callable[[list[str]], list[list[float]]], *,
         cache: EmbeddingCache | None = None, min_score: float = MIN_SCORE, top_k: int = TOP_K,
         id_bonus: float = ID_BONUS, keyword_weight: float = KEYWORD_WEIGHT) -> list[Match]:
    pool = [c for c in candidates if c.key != target.key]
    if not pool:
        return []
    cache = cache or EmbeddingCache()
    vecs = cache.vectors([target, *pool], embed)
    tv, ids, kws = vecs[0], target.identifiers, target.keywords
    out = []
    for c, v in zip(pool, vecs[1:], strict=True):
        cos = cosine(tv, v)
        shared_ids = sorted(ids & c.identifiers)
        score = cos + keyword_weight * jaccard(kws, c.keywords) + (id_bonus if shared_ids else 0.0)
        reasons = [f"similar wording ({cos:.2f})"]
        reasons += [f"same {'claim' if i.startswith('SYN-CLM') else 'procedure' if 'PROC' in i else 'member'} {i}"
                    for i in shared_ids]
        if c.category == target.category:
            reasons.append(f"same category ({c.category.replace('_', ' ').lower()})")
        common = sorted(kws & c.keywords)[:4]
        if common:
            reasons.append("shared words: " + ", ".join(common))
        out.append(Match(c, round(score, 3), round(cos, 3), reasons))
    out.sort(key=lambda m: (-m.score, m.case.key))
    return [m for m in out if m.score >= min_score][:top_k]


def lexical_rank(target: CaseText, candidates: Sequence[CaseText], *, min_score: float = 0.2,
                 top_k: int = TOP_K) -> list[Match]:
    """Baseline for the evaluation: keyword Jaccard overlap, no embeddings."""
    out = []
    for c in candidates:
        if c.key == target.key:
            continue
        j = jaccard(target.keywords, c.keywords)
        out.append(Match(c, round(j, 3), 0.0, [f"keyword overlap ({j:.2f})"]))
    out.sort(key=lambda m: (-m.score, m.case.key))
    return [m for m in out if m.score >= min_score][:top_k]
