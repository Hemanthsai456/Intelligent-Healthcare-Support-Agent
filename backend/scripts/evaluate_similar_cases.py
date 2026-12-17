"""Evaluate similar-case suggestions (IHSA 2.0 Phase 9) on the synthetic sets in
data/evaluation/similar_cases.

Every case is used once as the target, with all other cases in the same file as candidates (the same
code path as the API: app.cases.similar.rank). Metrics:

- precision: of the suggestions shown, the share that are in the target's group;
- recall: for targets that have related cases, the share of related cases shown (at most TOP_K counted);
- quiet: for targets with no related case, the share that got no suggestion at all.

    python -m scripts.evaluate_similar_cases --set dev --sweep      # choose settings (dev only)
    python -m scripts.evaluate_similar_cases --set test --out results/similar_cases_test.json
"""

from __future__ import annotations

import argparse
import hashlib
import json
import platform
from datetime import UTC, datetime
from pathlib import Path

from app.cases import similar
from app.cases.similar import CaseText
from app.core.config import get_settings
from app.rag.embeddings import FastEmbedEmbedder

# Baselines' thresholds, chosen on dev like the hybrid's (best F1 per method).
LEXICAL_MIN = 0.15
EMBEDDING_MIN = 0.72
DATA = Path(__file__).resolve().parents[1] / "data" / "evaluation" / "similar_cases"


def load(name: str) -> tuple[list[CaseText], dict[str, str | None], str]:
    raw = (DATA / f"{name}.json").read_bytes()
    cases = json.loads(raw)["cases"]
    items = [CaseText(key=c["id"], summary=c["summary"], category=c["category"],
                      claim_number=c.get("claim_number")) for c in cases]
    return items, {c["id"]: c["group"] for c in cases}, hashlib.sha256(raw).hexdigest()


def score(results: dict[str, list[str]], groups: dict[str, str | None]) -> dict:
    shown = correct = related_total = related_found = singles = quiet = 0
    for key, picks in results.items():
        g = groups[key]
        hits = [p for p in picks if g is not None and groups[p] == g]
        shown += len(picks)
        correct += len(hits)
        if g is None:
            singles += 1
            quiet += not picks
        else:
            n = min(sum(1 for k, v in groups.items() if v == g and k != key), similar.TOP_K)
            related_total += n
            related_found += len(hits)
    return {
        "precision": {"n": shown, "ok": correct, "pct": round(100 * correct / shown, 1) if shown else None},
        "recall": {"n": related_total, "ok": related_found,
                   "pct": round(100 * related_found / related_total, 1) if related_total else None},
        "quiet_on_unrelated": {"n": singles, "ok": quiet, "pct": round(100 * quiet / singles, 1) if singles else None},
        "wrong_suggestions": shown - correct,
    }


def run(items, groups, embed, method: str, min_score: float, id_bonus: float, cache,
        keyword_weight: float = similar.KEYWORD_WEIGHT) -> dict:
    results = {}
    for t in items:
        if method == "lexical":
            picks = similar.lexical_rank(t, items, min_score=min_score)
        else:
            picks = similar.rank(t, items, embed, cache=cache, min_score=min_score,
                                 id_bonus=id_bonus if method == "hybrid" else 0.0,
                                 keyword_weight=keyword_weight if method == "hybrid" else 0.0)
        results[t.key] = [m.case.key for m in picks]
    return {"method": method, "min_score": min_score, "id_bonus": id_bonus if method == "hybrid" else 0.0,
            "keyword_weight": keyword_weight if method == "hybrid" else 0.0,
            **score(results, groups), "suggestions": results}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--set", choices=("dev", "test"), required=True)
    ap.add_argument("--sweep", action="store_true", help="try thresholds (use on dev only)")
    ap.add_argument("--out")
    args = ap.parse_args()
    if args.sweep and args.set != "dev":
        raise SystemExit("Sweeps are for the dev set only; the test set is scored once.")
    s = get_settings()
    embedder = FastEmbedEmbedder(s.embedding_model, s.embedding_dim, s.embedding_cache_dir)
    items, groups, digest = load(args.set)
    cache = similar.EmbeddingCache()
    embed = embedder.embed_documents
    if args.sweep:
        grids = [("lexical", 0.0, (0.08, 0.1, 0.12, 0.15)), ("embedding", 0.0, (0.72, 0.75, 0.78, 0.80))]
        grids += [("hybrid", w, (0.80, 0.82, 0.84, 0.86, 0.88, 0.90)) for w in (0.5, 1.0)]
        for method, w, grid in grids:
            for t in grid:
                r = run(items, groups, embed, method, t, similar.ID_BONUS, cache, keyword_weight=w)
                print(f"{method:9} w={w:.1f} min={t:.2f}  precision {r['precision']['ok']}/{r['precision']['n']}  "
                      f"recall {r['recall']['ok']}/{r['recall']['n']}  quiet {r['quiet_on_unrelated']['ok']}/"
                      f"{r['quiet_on_unrelated']['n']}")
        return
    report = {
        "set": args.set, "sha256": digest, "cases": len(items),
        "run_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "embedding_model": s.embedding_model, "python": platform.python_version(), "machine": platform.platform(),
        "settings": {"MIN_SCORE": similar.MIN_SCORE, "ID_BONUS": similar.ID_BONUS, "TOP_K": similar.TOP_K},
        "results": [
            run(items, groups, embed, "lexical", LEXICAL_MIN, 0.0, cache),
            run(items, groups, embed, "embedding", EMBEDDING_MIN, 0.0, cache),
            run(items, groups, embed, "hybrid", similar.MIN_SCORE, similar.ID_BONUS, cache),
        ],
    }
    for r in report["results"]:
        print(f"{r['method']:9} precision {r['precision']['ok']}/{r['precision']['n']}  recall "
              f"{r['recall']['ok']}/{r['recall']['n']}  quiet {r['quiet_on_unrelated']['ok']}/"
              f"{r['quiet_on_unrelated']['n']}")
    if args.out:
        out = DATA.parents[0] / args.out
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(report, indent=2), encoding="utf-8")
        print("wrote", out)


if __name__ == "__main__":
    main()
