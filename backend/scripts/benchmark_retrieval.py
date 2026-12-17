"""Retrieval benchmark for IHSA 2.0 Phase 5: today's hybrid order vs. cross-encoder reranking.
Run: python -m scripts.benchmark_retrieval

For every item of rag_eval_v1 (calibration) and rag_eval_v2_heldout (held out), it builds the turn's
retrieval query exactly as the pipeline does, runs the permission-aware hybrid search as a seeded user
of the item's role, and scores the top RAG_RERANK_CANDIDATES active candidates with the cross-encoder.
It then reports, per configuration:

- Recall@K and MRR@K (expected source document in the top K), Precision@K (share of the top K from an
  expected source), on items that have expected sources;
- the relevance gate: answerable items whose best passage passes vs. near-miss / no-support items whose
  best passage passes (lower is better), swept over thresholds;
- reranking latency.

The rerank threshold is chosen on rag_eval_v1 only (the set already used to calibrate RAG_MIN_RELEVANCE)
and then applied unchanged to the held-out set. Synthetic, self-authored data: the numbers compare
configurations on this corpus; they are not accuracy on real documents. Read-only."""

from __future__ import annotations

import json
import statistics
import sys
import time
from pathlib import Path

from sqlalchemy import select

from app.core.config import get_settings
from app.db.session import get_session_factory
from app.models import Plan
from app.rag import pipeline
from app.rag.embeddings import get_embedder
from app.rag.rerank import CrossEncoderReranker
from app.rag.retrieval import RetrievalScope, search

SETS = {"calibration": Path("data/evaluation/rag_eval_v1.jsonl"),
        "heldout": Path("data/evaluation/rag_eval_v2_heldout.jsonl")}
RESULTS = Path("data/evaluation/results")
UNANSWERABLE = ("partial", "no-support", "near-miss")


def pct(n: int, d: int) -> str:
    return f"{100 * n / d:.1f}% ({n}/{d})" if d else "n/a"


def collect(name: str, path: Path) -> list[dict]:
    settings = get_settings()
    embedder = get_embedder()
    reranker = CrossEncoderReranker(settings.rag_rerank_model, settings.embedding_cache_dir)
    reranker.score("warm up", ["warm up"])
    items = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    out = []
    with get_session_factory()() as db:
        gold = db.scalars(select(Plan).where(Plan.plan_code == "SYN-PLAN-GOLD-01")).one()
        for item in items:
            if "ANSWER" not in item["expected_behavior"] and item["category"] not in UNANSWERABLE:
                continue  # tool, clarification, injection items don't exercise document retrieval
            role = item["role"]
            history: list[tuple[str, str]] = []
            for earlier in item.get("history", []):
                history += [("user", earlier), ("assistant", "(earlier answer)")]
            ctx = pipeline.TurnContext(question=item["question"], history=history,
                                       scope=RetrievalScope.for_user(role, gold.id if role == "MEMBER" else None),
                                       executor=None, session_id=None,  # type: ignore[arg-type]
                                       can_view_claims=False, can_create_cases=False, can_read_cases=False)
            query = pipeline.retrieval_query(db, ctx).search_text
            started = time.perf_counter()
            cands = search(db, query_text=query, query_vector=embedder.embed_query(query),
                           model_id=embedder.model_id, scope=ctx.scope)
            hybrid_ms = (time.perf_counter() - started) * 1000
            active = [c for c in cands if c.lifecycle_status == "ACTIVE"][: settings.rag_rerank_candidates]
            started = time.perf_counter()
            scores = reranker.score(query, [c.content for c in active]) or []
            rerank_ms = (time.perf_counter() - started) * 1000
            out.append({
                "set": name, "test_id": item["test_id"], "category": item["category"],
                "expected_sources": item["expected_source_ids"], "expected": item["expected_behavior"],
                "query": query, "hybrid_ms": hybrid_ms, "rerank_ms": rerank_ms,
                "candidates": [{"key": c.document_key, "similarity": round(c.similarity, 4),
                                "rerank": round(s, 4)} for c, s in zip(active, scores, strict=True)],
            })
    return out


def ranking(rows: list[dict], order: str, k: int) -> dict:
    scored = [r for r in rows if r["expected_sources"] and "ANSWER" in r["expected"]]
    ranks, precisions = [], []
    for r in scored:
        cands = r["candidates"] if order == "hybrid" else sorted(r["candidates"], key=lambda c: -c["rerank"])
        top = [c["key"] for c in cands[:k]]
        exp = set(r["expected_sources"])
        ranks.append(next((i + 1 for i, key in enumerate(top) if key in exp), None))
        precisions.append(sum(key in exp for key in top) / len(top) if top else 0.0)
    return {"items": len(scored), "recall": sum(x is not None for x in ranks),
            "mrr": statistics.mean(1 / x if x else 0 for x in ranks) if ranks else 0.0,
            "precision": statistics.mean(precisions) if precisions else 0.0}


def gate(rows: list[dict], field: str, threshold: float) -> tuple[int, int, int, int]:
    answerable = [r for r in rows if r["expected_sources"] and "ANSWER" in r["expected"]]
    unanswerable = [r for r in rows if r["category"] in UNANSWERABLE]
    best = {r["test_id"]: max((c[field] for c in r["candidates"]), default=0.0) for r in rows}
    return (sum(best[r["test_id"]] >= threshold for r in answerable), len(answerable),
            sum(best[r["test_id"]] >= threshold for r in unanswerable), len(unanswerable))


def choose_threshold(rows: list[dict]) -> float:
    """On the calibration set: the highest threshold that keeps at least as many answerable items as
    today's similarity gate, i.e. reject as many unanswerable items as possible without losing answers."""
    settings = get_settings()
    keep_today = gate(rows, "similarity", settings.rag_min_relevance)[0]
    best = 0.0
    for t in [x / 100 for x in range(1, 100)]:
        if gate(rows, "rerank", t)[0] >= keep_today:
            best = t
    return best


def main() -> int:
    settings = get_settings()
    k = settings.rag_top_k
    data = {name: collect(name, path) for name, path in SETS.items()}
    chosen = choose_threshold(data["calibration"])
    md = ["# Retrieval benchmark — hybrid order vs. cross-encoder reranking (IHSA 2.0 Phase 5)", "",
          f"Reranker `{settings.rag_rerank_model}` over the top {settings.rag_rerank_candidates} active "
          f"candidates · top K {k} · similarity gate {settings.rag_min_relevance}. Rerank threshold chosen on "
          f"the calibration set only: **{chosen:.2f}**. Synthetic, self-authored data.", ""]
    summary: dict = {"rerank_model": settings.rag_rerank_model, "candidates": settings.rag_rerank_candidates,
                     "top_k": k, "similarity_gate": settings.rag_min_relevance, "rerank_threshold": chosen}
    for name, rows in data.items():
        hy, rr = ranking(rows, "hybrid", k), ranking(rows, "rerank", k)
        g_sim = gate(rows, "similarity", settings.rag_min_relevance)
        g_rr = gate(rows, "rerank", chosen)
        rerank_ms = sorted(r["rerank_ms"] for r in rows)
        hybrid_ms = sorted(r["hybrid_ms"] for r in rows)
        summary[name] = {"hybrid": hy, "rerank": rr, "gate_similarity": g_sim, "gate_rerank": g_rr,
                         "rerank_ms_p50": statistics.median(rerank_ms),
                         "rerank_ms_p95": rerank_ms[int(0.95 * (len(rerank_ms) - 1))],
                         "hybrid_ms_p50": statistics.median(hybrid_ms)}
        md += [f"## {name} ({SETS[name].name}, {len(rows)} retrieval items)", "",
               "| Metric | Hybrid (today) | Reranked |", "|---|---|---|",
               f"| Recall@{k} | {pct(hy['recall'], hy['items'])} | {pct(rr['recall'], rr['items'])} |",
               f"| MRR@{k} | {hy['mrr']:.3f} | {rr['mrr']:.3f} |",
               f"| Precision@{k} | {hy['precision']:.3f} | {rr['precision']:.3f} |",
               f"| Answerable items passing the gate | {pct(g_sim[0], g_sim[1])} | {pct(g_rr[0], g_rr[1])} |",
               f"| Unanswerable items passing the gate (lower is better) | {pct(g_sim[2], g_sim[3])} | "
               f"{pct(g_rr[2], g_rr[3])} |",
               f"| Latency p50 (hybrid search / + rerank) | {summary[name]['hybrid_ms_p50']:.0f} ms | "
               f"+{summary[name]['rerank_ms_p50']:.0f} ms (p95 +{summary[name]['rerank_ms_p95']:.0f} ms) |", "",
               "Rerank-threshold sweep:", "", "| Threshold | Answerable kept | Unanswerable passing |", "|---|---|---|",
               *[f"| {t:.2f} | {pct(a, an)} | {pct(u, un)} |"
                 for t in (0.05, 0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9)
                 for a, an, u, un in [gate(rows, "rerank", t)]], ""]
    RESULTS.mkdir(parents=True, exist_ok=True)
    (RESULTS / "retrieval_benchmark_v1.json").write_text(
        json.dumps({"summary": summary, "rows": data}, indent=2) + "\n", encoding="utf-8")
    (RESULTS / "retrieval_benchmark_v1.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print("\n".join(md))
    return 0


if __name__ == "__main__":
    sys.exit(main())
