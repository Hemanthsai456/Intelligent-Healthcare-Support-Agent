"""Measures the search behind the denial assistant on its own queries (Phase 7).
Run: python -m scripts.evaluate_retrieval [--out results.json]

60 questions in the words of a member (data/evaluation/retrieval_v2), each with the passages that answer it. Every
method runs on the same questions, the same passages, the same plan and date, and the same number of candidates; only
the ranked lists that are used differ. It builds its own database (ihsa_retrieval_eval) and drops it afterwards.

Besides the ranking scores it checks what must never go wrong: passages of another plan, documents the reader has no
right to, versions that didn't apply on the date, and quotes that aren't in the source file."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import random
import secrets
import statistics
import sys
import time
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import sqlalchemy as sa

from scripts.evaluate_denial_evidence import ADMIN_URL, VARIANTS, _check, is_relevant, key, traceable

DATA = Path("data/evaluation/retrieval_v2/queries.json")
DATABASE = "ihsa_retrieval_eval"
USED = "dense + full text + exact (used)"
KS = (1, 3, 5)


def scores(ranked: list[str], relevant: list[str]) -> dict[str, float]:
    found: set[str] = set()
    gains = []
    for k in ranked:  # a label counts once, so several chunks of one section don't add up
        label = is_relevant(relevant, k)
        gains.append(1 if label and label not in found else 0)
        found |= {label} if label else set()
    hits = [1 if is_relevant(relevant, k) else 0 for k in ranked]
    out: dict[str, float] = {}
    for k in KS:
        ideal = sum(1 / math.log2(i + 1) for i in range(1, min(len(relevant), k) + 1))
        out[f"recall@{k}"] = sum(gains[:k]) / len(relevant)
        out[f"precision@{k}"] = sum(hits[:k]) / k
        out[f"ndcg@{k}"] = sum(g / math.log2(i + 1) for i, g in enumerate(gains[:k], start=1)) / ideal
    out["mrr"] = next((1 / i for i, g in enumerate(hits, start=1) if g), 0.0)
    return out


def interval(a: list[float], b: list[float], rounds: int = 5000) -> list[float]:
    """95% interval of the mean difference a - b, resampling the questions. It contains 0 when there is no clear
    winner."""
    rng = random.Random(7)  # noqa: S311 - a repeatable sample, nothing secret
    d = [x - y for x, y in zip(a, b, strict=True)]
    means = sorted(statistics.mean(rng.choices(d, k=len(d))) for _ in range(rounds))
    return [round(means[int(rounds * 0.025)], 3), round(means[int(rounds * 0.975)], 3)]


def run() -> dict[str, Any]:
    from app.core.config import get_settings
    from app.db.session import get_session_factory
    from app.denials import policy_search as ps
    from app.models import KnowledgeDocument, Plan
    from app.rag.embeddings import get_embedder
    from app.services import policy_index_service

    settings, embedder = get_settings(), get_embedder()
    with get_session_factory()() as db, db.begin():
        _check(not policy_index_service.ingest(db, settings, embedder).failed)
    raw = DATA.read_bytes()
    items = json.loads(raw)["items"]
    with get_session_factory()() as db:
        plans = {p.plan_code: p.id for p in db.scalars(sa.select(Plan))}
        docs = {str(d.id): d for d in db.scalars(sa.select(KnowledgeDocument))}
        folder = {"GENERAL": Path(settings.rag_knowledge_dir), "DENIAL_POLICY": Path(settings.policy_knowledge_dir)}
        files = {i: folder[d.collection] / d.source_filename for i, d in docs.items()}
        types = tuple(sorted({d.document_type for d in docs.values()}))
        internal_only = {i for i, d in docs.items() if "MEMBER" not in d.audience}
        per: dict[str, list[dict[str, float]]] = {v: [] for v in VARIANTS}
        seconds: dict[str, list[float]] = {v: [] for v in VARIANTS}
        checks = {"passages returned": 0, "of another plan": 0, "the member may not read": 0,
                  "marked applicable outside their period": 0, "quotes checked": 0, "quotes found in the file": 0}
        misses, unrelated, by_kind = [], [], {}
        embedder.embed_query("warm up")
        for item in items:
            day, plan = date.fromisoformat(item["date"]), plans[item["plan"]]
            versions = ps.as_versions(ps.documents_in_scope(db, audiences=["MEMBER"], plan_id=plan))
            for name, use in VARIANTS.items():
                started = time.perf_counter()
                found = ps.search(db, embedder, query=item["query"], exact_terms=item["exact_terms"],
                                  document_types=types, audiences=["MEMBER"], plan_id=plan, versions=versions, day=day,
                                  candidates=settings.evidence_candidates, use=use).passages
                seconds[name].append(time.perf_counter() - started)
                offered = [p for p in found if p.applicability not in ps.OUT_OF_PERIOD]
                if item["kind"] == "older version" and not offered:
                    offered = found
                if item["relevant"]:
                    s = scores([key(p) for p in offered], item["relevant"])
                    per[name].append({**s, "kind": item["kind"]})  # type: ignore[dict-item]
                if name != USED:
                    continue
                if not item["relevant"]:
                    best = max((p.similarity or 0.0 for p in offered), default=0.0)
                    unrelated.append({"query": item["query"], "best similarity": round(best, 3),
                                      "above the relevance limit": best >= settings.rag_min_relevance})
                elif s["recall@5"] < 1:
                    misses.append({"id": item["id"], "query": item["query"], "expected": item["relevant"],
                                   "top 5": [key(p) for p in offered[:5]]})
                for p in found:
                    d = docs[str(p.document_id)]
                    checks["passages returned"] += 1
                    checks["of another plan"] += d.plan_id not in (None, plan)
                    checks["the member may not read"] += str(p.document_id) in internal_only
                    outside = (d.effective_date and d.effective_date > day) or (
                        d.expiration_date and d.expiration_date < day)
                    if outside and p.applicability == ps.APPLICABLE:
                        checks["marked applicable outside their period"] += 1
                for p in offered[:5]:
                    checks["quotes checked"] += 1
                    pages = range(p.page_start, (p.page_end or p.page_start) + 1) if p.page_start else [None]
                    checks["quotes found in the file"] += any(traceable(
                        {"source_document_id": str(p.document_id), "page_number": n, "text": line}, files)
                        for n in pages for line in [p.content.strip().split("\n")[-1]])
        answerable = [i for i in items if i["relevant"]]
        table = {}
        for name, rows in per.items():
            table[name] = {m: round(statistics.mean(r[m] for r in rows), 3) for m in rows[0] if m != "kind"}
            table[name]["median ms"] = round(1000 * statistics.median(seconds[name]), 1)
        for kind in dict.fromkeys(i["kind"] for i in answerable):
            by_kind[kind] = {"questions": sum(i["kind"] == kind for i in answerable), **{
                name: {m: round(statistics.mean(r[m] for r in rows if r["kind"] == kind), 2)
                       for m in ("recall@5", "mrr")}
                for name, rows in per.items()}}
        compared = {}
        for other in ("dense only", "full text only"):
            compared[f"used minus {other}"] = {m: interval([r[m] for r in per[USED]], [r[m] for r in per[other]])
                                               for m in ("recall@1", "recall@5", "mrr", "ndcg@5")}
    return {"data": str(DATA.parent.name), "sha256": hashlib.sha256(raw).hexdigest(), "questions": len(items),
            "with an answer": len(answerable), "embedding_model": settings.embedding_model,
            "candidates": settings.evidence_candidates, "relevance limit": settings.rag_min_relevance,
            "methods": table, "95% interval of the difference": compared, "by kind": by_kind, "checks": checks,
            "unrelated questions": unrelated, "not everything in the top 5": misses}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    admin = sa.create_engine(ADMIN_URL, isolation_level="AUTOCOMMIT")
    url = sa.make_url(ADMIN_URL).set(database=DATABASE).render_as_string(hide_password=False)
    os.environ.update({"APP_ENV": "development", "DATABASE_URL": url, "JWT_SECRET": secrets.token_hex(32),
                       "LLM_PROVIDER": "extractive", "EMBEDDING_PROVIDER": "fastembed", "OCR_ENGINE": "disabled",
                       "LOG_LEVEL": "ERROR"})
    with admin.connect() as c:
        c.execute(sa.text(f"DROP DATABASE IF EXISTS {DATABASE} WITH (FORCE)"))
        c.execute(sa.text(f"CREATE DATABASE {DATABASE}"))
    try:
        from alembic import command
        from alembic.config import Config

        from app.core.config import get_settings
        from app.db.session import get_engine, get_session_factory
        from app.rag.embeddings import get_embedder
        from app.rag.ingest import ingest_corpus
        from scripts.seed_demo_data import seed

        cfg = Config("alembic.ini")
        cfg.attributes["database_url"] = url
        command.upgrade(cfg, "head")
        s = get_settings()
        with get_session_factory()() as db, db.begin():
            seed(db, secrets.token_urlsafe(24))
            _check(not ingest_corpus(db, get_embedder(), Path(s.rag_knowledge_dir), chunk_words=s.rag_chunk_words,
                                     overlap_words=s.rag_chunk_overlap_words).failed)
        result = {"run_at": datetime.now(UTC).isoformat(timespec="seconds"), **run()}
        get_engine().dispose()
    finally:
        with admin.connect() as c:
            c.execute(sa.text(f"DROP DATABASE IF EXISTS {DATABASE} WITH (FORCE)"))
    text = json.dumps(result, indent=1, ensure_ascii=False)
    if args.out:
        args.out.write_text(text + "\n", encoding="utf-8", newline="\n")
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
