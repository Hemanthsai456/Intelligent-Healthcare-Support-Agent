"""IHSA 2.0 Phase 10: measure the rule-based PII helper (app/privacy/pii.py) on the labelled synthetic sets.

    python -m scripts.evaluate_pii --set dev
    python -m scripts.evaluate_pii --set test --out data/evaluation/results/pii_eval_v1.json

A prediction counts as correct when its kind matches a labelled span and the two overlap. The corpus scan runs
the detector over the synthetic plan documents (data/knowledge), which contain no real personal details, and
counts what it flags there: every hit is a false positive or a fictional contact detail. Synthetic, small and
written by the project team: these numbers do not describe real member text."""

from __future__ import annotations

import argparse
import json
import platform
import sys
from collections import defaultdict
from datetime import UTC, datetime
from pathlib import Path

from app.privacy import pii

ROOT = Path(__file__).resolve().parents[1]


def _gold(item: dict) -> list[tuple[str, int, int]]:
    spans, used = [], set()
    for sp in item["spans"]:
        start = item["text"].find(sp["text"])
        while start in used:
            start = item["text"].find(sp["text"], start + 1)
        used.add(start)
        spans.append((sp["kind"], start, start + len(sp["text"])))
    return spans


def score(items: list[dict]) -> dict:
    counts: dict[str, dict[str, int]] = defaultdict(lambda: {"tp": 0, "fp": 0, "fn": 0})
    errors = []
    for item in items:
        gold = _gold(item)
        predicted = pii.detect(item["text"])
        matched: set[int] = set()
        for f in predicted:
            hit = next((i for i, (k, s, e) in enumerate(gold)
                        if i not in matched and k == f.kind and f.start < e and s < f.end), None)
            if hit is None:
                counts[f.kind]["fp"] += 1
                errors.append({"id": item["id"], "type": "false_positive", "kind": f.kind, "text": f.text})
            else:
                matched.add(hit)
                counts[f.kind]["tp"] += 1
        for i, (k, s, e) in enumerate(gold):
            if i not in matched:
                counts[k]["fn"] += 1
                errors.append({"id": item["id"], "type": "missed", "kind": k, "text": item["text"][s:e]})

    def pr(c):
        p = c["tp"] / (c["tp"] + c["fp"]) if c["tp"] + c["fp"] else None
        r = c["tp"] / (c["tp"] + c["fn"]) if c["tp"] + c["fn"] else None
        return {**c, "precision": None if p is None else round(p, 3), "recall": None if r is None else round(r, 3)}

    total = {k: sum(c[k] for c in counts.values()) for k in ("tp", "fp", "fn")}
    negatives = [it for it in items if not it["spans"]]
    clean = sum(1 for it in negatives if not pii.detect(it["text"]))
    return {"items": len(items), "labelled_spans": sum(len(it["spans"]) for it in items), "overall": pr(total),
            "by_kind": {k: pr(c) for k, c in sorted(counts.items())},
            "texts_without_pii": len(negatives), "texts_without_pii_left_untouched": clean, "errors": errors}


def corpus_scan() -> dict:
    found: dict[str, int] = defaultdict(int)
    examples = []
    files = sorted((ROOT / "data" / "knowledge").glob("*.md"))
    for path in files:
        for f in pii.detect(path.read_text(encoding="utf-8")):
            found[f.kind] += 1
            if len(examples) < 20:
                examples.append({"file": path.name, "kind": f.kind, "text": f.text})
    return {"documents": len(files), "findings": dict(sorted(found.items())), "examples": examples}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--set", choices=["dev", "test"], required=True)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    data = json.loads((ROOT / "data" / "evaluation" / "pii" / f"{args.set}.json").read_text(encoding="utf-8"))
    result = {
        "evaluation": f"pii_{args.set}", "dataset_version": data["version"], "run_at": datetime.now(UTC).isoformat(),
        "environment": {"python": platform.python_version(), "os": platform.platform(terse=True),
                        "detector": "app.privacy.pii (rule-based)"},
        "matching": "same kind and overlapping span",
        **score(data["items"]),
        "corpus_scan": corpus_scan(),
    }
    text = json.dumps(result, indent=1, ensure_ascii=False)
    if args.out:
        args.out.write_text(text + "\n", encoding="utf-8")
    print(json.dumps({k: result[k] for k in ("items", "overall", "by_kind", "texts_without_pii",
                                             "texts_without_pii_left_untouched")}, indent=1))
    print(json.dumps(result["errors"], ensure_ascii=False))
    print(json.dumps(result["corpus_scan"]["findings"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
