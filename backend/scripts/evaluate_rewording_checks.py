"""Measures the checks on sentences a language model rewords (Phase 7). No model is called: the sentences are written by
hand, faithful ones and ones with a planted fault, and every one goes through the check the application uses.
Run: python -m scripts.evaluate_rewording_checks [--set rewordings-2] [--out results.json]

A fault that isn't caught would reach a customer, so the misses are listed one by one."""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from collections import Counter
from pathlib import Path

from app.denials.explanation import GUIDANCE, NOTICE, Sentence
from app.denials.explanation_checks import reworded_problem
from app.denials.explanation_text import TEXT

DATA = Path("data/evaluation/explanations_v2")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--set", choices=("rewordings", "rewordings-2"), default="rewordings")
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    raw = (DATA / f"{args.set}.json").read_bytes()
    rows = []
    for item in json.loads(raw)["items"]:
        basis = NOTICE if item["key"].startswith("why_") else GUIDANCE
        text = TEXT[item["key"]][item["language"]]
        original = Sentence("F1", "why", item["key"], basis, text, (), item["quote"], None)
        rows.append({**item, "refused": reworded_problem(item["text"], original, item["language"], item["quote"])})
    good, bad = [r for r in rows if r["faithful"]], [r for r in rows if not r["faithful"]]
    by_kind = Counter(r["kind"] for r in bad)
    result = {
        "sha256": hashlib.sha256(raw).hexdigest(), "faithful sentences": len(good),
        "faithful but refused": [[r["language"], r["text"], r["refused"]] for r in good if r["refused"]],
        "sentences with a fault": len(bad), "faults caught": sum(bool(r["refused"]) for r in bad),
        "caught by kind": {k: [sum(bool(r["refused"]) for r in bad if r["kind"] == k), n] for k, n in by_kind.items()},
        "faults missed": [[r["language"], r["kind"], r["text"]] for r in bad if not r["refused"]]}
    text = json.dumps(result, indent=1, ensure_ascii=False)
    if args.out:
        args.out.write_text(text + "\n", encoding="utf-8", newline="\n")
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
