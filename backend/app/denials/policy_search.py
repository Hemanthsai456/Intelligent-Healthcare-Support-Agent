"""Hybrid search over plan documents for one denial reason, with the version in force on a date (Phase 3).

Three ranked lists are combined by Reciprocal Rank Fusion, score = sum of 1 / (60 + rank):
- dense: cosine similarity with the existing embedding model;
- keyword: PostgreSQL full-text rank. Any word may match (the assistant's search needs every word, which a whole
  denial sentence never satisfies);
- exact: identifiers such as a policy number or procedure code, compared character by character.

Who may read a document, and for which plan, is decided in SQL before anything is scored: a document of another plan
is never a candidate. When a document applied is decided afterwards and shown on every passage, never hidden. If the
embedding model isn't available the other two lists still work, and the result says so."""

from __future__ import annotations

import math
import re
from collections import defaultdict
from dataclasses import dataclass, replace
from datetime import date
from typing import Any
from uuid import UUID

import numpy as np
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.rag.embeddings import Embedder
from app.rag.errors import AIServiceUnavailableError
from app.rag.retrieval import RRF_K

APPLICABLE = "APPLICABLE"
EXPIRED, REPLACED, NOT_YET_EFFECTIVE = "EXPIRED", "REPLACED", "NOT_YET_EFFECTIVE"
OVERLAPPING, NO_EFFECTIVE_DATE, DATE_UNKNOWN = "OVERLAPPING_VERSIONS", "EFFECTIVE_DATE_MISSING", "RELEVANT_DATE_UNKNOWN"
OUT_OF_PERIOD = frozenset({EXPIRED, REPLACED, NOT_YET_EFFECTIVE})
UNCERTAIN = frozenset({OVERLAPPING, NO_EFFECTIVE_DATE, DATE_UNKNOWN})

HYBRID, KEYWORD_ONLY = "HYBRID", "KEYWORD_ONLY"
MAX_QUERY_CHARS = 1000


@dataclass(frozen=True)
class Version:
    document_id: UUID
    document_key: str
    version: str
    effective: date | None
    expires: date | None


@dataclass(frozen=True)
class Passage:
    chunk_id: UUID
    document_id: UUID
    document_key: str
    title: str
    version: str
    document_type: str
    policy_identifier: str | None
    plan_code: str | None
    effective_date: date | None
    expiration_date: date | None
    heading: str | None
    page_start: int | None
    page_end: int | None
    content: str
    applicability: str
    similarity: float | None = None
    dense_rank: int | None = None
    keyword_rank: int | None = None
    exact_rank: int | None = None
    exact_terms: tuple[str, ...] = ()
    score: float = 0.0

    @property
    def method(self) -> str:
        used = [name for name, rank in (("DENSE", self.dense_rank), ("KEYWORD", self.keyword_rank),
                                        ("EXACT", self.exact_rank)) if rank]
        return used[0] if len(used) == 1 else HYBRID


@dataclass(frozen=True)
class SearchResult:
    passages: list[Passage]
    mode: str


def applicability(doc: Version, versions: list[Version], day: date | None) -> str:
    """Whether this version was in force on the day, from the dates its own documents state.

    A newer version ends an older one that states no end date. If the older one says it was still in force, both claim
    the day, and neither is chosen."""
    if doc.expires is not None and day is not None and doc.expires < day:
        return EXPIRED
    if doc.effective is None:
        return NO_EFFECTIVE_DATE
    if day is None:
        return DATE_UNKNOWN
    if doc.effective > day:
        return NOT_YET_EFFECTIVE
    for other in versions:
        if other.document_id == doc.document_id or other.document_key != doc.document_key or other.effective is None:
            continue
        if other.effective > day or (other.expires is not None and other.expires < day):
            continue
        older, newer = (doc, other) if doc.effective <= other.effective else (other, doc)
        if older.effective == newer.effective or older.expires is not None:
            return OVERLAPPING
        if older is doc:
            return REPLACED
    return APPLICABLE


_SCOPE = """d.ingestion_status = 'INGESTED' AND d.lifecycle_status IN ('ACTIVE', 'SUPERSEDED')
      AND d.audience && CAST(:audiences AS text[])
      AND (d.plan_id IS NULL OR d.plan_id = CAST(:plan_id AS uuid))"""
_VERSIONS = text(f"""SELECT d.id, d.document_key, d.version, d.effective_date, d.expiration_date, d.title,
                            d.policy_identifier, d.content_sha256, d.chunking_config, d.document_type
                     FROM knowledge_documents d WHERE {_SCOPE} ORDER BY d.document_key, d.version""")  # noqa: S608
# plainto_tsquery cleans the text and joins the words with &; turning & into | lets any of them match.
_PASSAGES = text(f"""
    WITH q AS (SELECT replace(plainto_tsquery('english', :q)::text, '&', '|')::tsquery AS query)
    SELECT c.id, c.document_id, c.section_heading, c.page_start, c.page_end, c.content, c.embedding, c.embedding_model,
           d.document_key, d.title, d.version, d.document_type, d.policy_identifier, d.effective_date,
           d.expiration_date, p.plan_code, ts_rank_cd(c.content_tsv, q.query) AS keyword_score
    FROM document_chunks c JOIN knowledge_documents d ON d.id = c.document_id
    LEFT JOIN plans p ON p.id = d.plan_id CROSS JOIN q
    WHERE {_SCOPE} AND d.document_type = ANY(CAST(:types AS text[]))
    ORDER BY d.document_key, d.version DESC, c.chunk_index""")  # noqa: S608 - only constants are formatted in


def documents_in_scope(db: Session, *, audiences: list[str], plan_id: UUID | None) -> list[dict[str, Any]]:
    """Every version the notice's owner may read, for that plan. Also the list the named policy is looked up in."""
    return [dict(r) for r in db.execute(_VERSIONS, {"audiences": audiences, "plan_id": plan_id}).mappings()]


def as_versions(rows: list[dict[str, Any]]) -> list[Version]:
    return [Version(r["id"], r["document_key"], r["version"], r["effective_date"], r["expiration_date"]) for r in rows]


def contains_term(haystack: str, term: str) -> bool:
    """The identifier as a whole: SYN-POL-IMG-01 isn't found inside SYN-POL-IMG-010."""
    return bool(re.search(rf"(?<![A-Za-z0-9-]){re.escape(term)}(?![A-Za-z0-9]|-[A-Za-z0-9])", haystack, re.I))


def _ranks(order: list[int], limit: int) -> dict[int, int]:
    return {i: rank for rank, i in enumerate(order[:limit], start=1)}


def search(db: Session, embedder: Embedder, *, query: str, exact_terms: list[str], document_types: tuple[str, ...],
           audiences: list[str], plan_id: UUID | None, versions: list[Version], day: date | None,
           candidates: int, use: tuple[str, ...] = ("dense", "keyword", "exact")) -> SearchResult:
    """`use` turns single lists off; only the benchmark does that."""
    query = " ".join(query.replace("\x00", " ").split())[:MAX_QUERY_CHARS]
    if not audiences or not query:
        return SearchResult([], HYBRID)
    rows = db.execute(_PASSAGES, {"q": query, "audiences": audiences, "plan_id": plan_id,
                                  "types": list(document_types)}).mappings().all()
    if not rows:
        return SearchResult([], HYBRID)
    mode = HYBRID
    similarity: dict[int, float] = {}
    if "dense" in use:
        try:
            vector = np.asarray(embedder.embed_query(query), dtype=np.float32)
            comparable = [i for i, r in enumerate(rows) if r["embedding_model"] == embedder.model_id]
            if comparable:
                matrix = np.asarray([rows[i]["embedding"] for i in comparable], dtype=np.float32)
                sims = matrix @ vector / (np.linalg.norm(matrix, axis=1) * (np.linalg.norm(vector) or 1.0) + 1e-9)
                similarity = {i: float(s) for i, s in zip(comparable, sims, strict=True) if math.isfinite(float(s))}
        except AIServiceUnavailableError:
            mode = KEYWORD_ONLY
    dense = _ranks(sorted(similarity, key=lambda i: -similarity[i]), candidates)
    scored = [i for i, r in enumerate(rows) if r["keyword_score"] > 0]
    keyword = _ranks(sorted(scored, key=lambda i: -rows[i]["keyword_score"]), candidates) if "keyword" in use else {}
    terms: dict[int, tuple[str, ...]] = {}
    if "exact" in use:
        for i, r in enumerate(rows):
            hay = f"{r['policy_identifier'] or ''}\n{r['section_heading'] or ''}\n{r['content']}"
            found = tuple(t for t in dict.fromkeys(exact_terms) if t and contains_term(hay, t))
            if found:
                terms[i] = found
    last = 10**6  # not in that list
    exact = _ranks(sorted(terms, key=lambda i: (-len(terms[i]), dense.get(i, last), keyword.get(i, last))), candidates)

    by_key: dict[str, list[Version]] = defaultdict(list)
    for v in versions:
        by_key[v.document_key].append(v)
    out: list[Passage] = []
    for i in dense.keys() | keyword.keys() | exact.keys():
        r = rows[i]
        me = Version(r["document_id"], r["document_key"], r["version"], r["effective_date"], r["expiration_date"])
        out.append(Passage(
            chunk_id=r["id"], document_id=r["document_id"], document_key=r["document_key"], title=r["title"],
            version=r["version"], document_type=r["document_type"], policy_identifier=r["policy_identifier"],
            plan_code=r["plan_code"], effective_date=r["effective_date"], expiration_date=r["expiration_date"],
            heading=r["section_heading"], page_start=r["page_start"], page_end=r["page_end"], content=r["content"],
            applicability=applicability(me, by_key[r["document_key"]], day), similarity=similarity.get(i),
            dense_rank=dense.get(i), keyword_rank=keyword.get(i), exact_rank=exact.get(i),
            exact_terms=terms.get(i, ()),
            score=sum(1 / (RRF_K + ranks[i]) for ranks in (dense, keyword, exact) if i in ranks)))
    out.sort(key=lambda p: (p.version, str(p.chunk_id)), reverse=True)  # on a tie the newer version comes first
    out.sort(key=lambda p: (-p.score, -(p.similarity or 0.0), p.document_key))
    return SearchResult(_without_repeats(out), mode)


def _without_repeats(passages: list[Passage]) -> list[Passage]:
    """The same text in the same document and period counts once (overlapping chunks, or a repeated paragraph)."""
    seen: set[tuple[str, str, str]] = set()
    out = []
    for p in passages:
        key = (p.document_key, p.applicability, " ".join(p.content.lower().split()))
        if key not in seen:
            seen.add(key)
            out.append(replace(p))
    return out
