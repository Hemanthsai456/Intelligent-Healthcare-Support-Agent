"""An experiment, not part of the application (Phase 7): would the embedding model that is already used for search
recognise denial reasons that the fixed rules don't know?
Run: python -m scripts.evaluate_reason_similarity [--out results.json]

A linear classifier on the embeddings of the labelled reasons of denials_v1 and denials_v2. Its strength and the margin
from which it may answer are chosen by leaving one of those reasons out at a time. denials_v3, written later, is only
used for the result. A reason is one sentence here, so the counts differ from the counts of notices."""

from __future__ import annotations

import argparse
import json
import os
import secrets
import sys
from pathlib import Path
from typing import Any

import numpy as np

DATA = Path("data/evaluation")
LEARN = ("denials_v1/dev", "denials_v1/test", "denials_v2/test")
MEASURE = ("denials_v3/test",)
WANTED_PRECISION = 0.95
UNCLEAR = "UNCLEAR"


def load(names: tuple[str, ...]) -> list[tuple[str, str]]:
    out = []
    for name in names:
        for item in json.loads((DATA / f"{name}.json").read_text(encoding="utf-8"))["items"]:
            reasons, categories = item["reasons"], item["expected"]["categories"]
            if len(reasons) == len(categories):  # one sentence with two categories has no single label
                out += list(zip(reasons, categories, strict=True))
    return out


def fit(x: Any, labels: list[str], names: list[str], strength: float) -> Any:
    mean = x.mean(0)
    z = np.hstack([x - mean, np.ones((len(x), 1))])
    target = np.array([[float(c == k) for k in names] for c in labels])
    w = np.linalg.solve(z.T @ z + strength * np.eye(z.shape[1]), z.T @ target)
    return lambda q: np.hstack([q - mean, np.ones((len(q), 1))]) @ w


def margins(scores: Any) -> Any:
    ordered = np.sort(scores, axis=1)
    return ordered[:, -1] - ordered[:, -2]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    os.environ.update({"EMBEDDING_PROVIDER": "fastembed", "JWT_SECRET": secrets.token_hex(32), "LOG_LEVEL": "ERROR"})
    from app.denials.reasons import match_rules
    from app.rag.embeddings import get_embedder

    embedder = get_embedder()

    def vectors(texts: list[str]) -> Any:
        x = np.asarray([embedder.embed_query(t) for t in texts], dtype=np.float32)
        return x / np.linalg.norm(x, axis=1, keepdims=True)

    learn, measure = load(LEARN), load(MEASURE)
    x, labels = vectors([t for t, _ in learn]), [c for _, c in learn]
    names = sorted(set(labels))
    tried = []
    for strength in (0.1, 0.3, 1.0, 3.0):
        left_out = np.vstack([fit(np.delete(x, i, 0), labels[:i] + labels[i + 1:], names, strength)(x[i:i + 1])
                              for i in range(len(x))])
        right = sum(names[k] == c for k, c in zip(left_out.argmax(1), labels, strict=True))
        tried.append((right / len(x), strength, left_out))
    accuracy, strength, left_out = max(tried, key=lambda t: t[0])
    limit = 1.0
    for candidate in np.arange(0, 0.8, 0.02):
        kept = [names[k] == c for k, c, m in zip(left_out.argmax(1), labels, margins(left_out), strict=True)
                if m >= candidate and names[k] != UNCLEAR]
        if kept and sum(kept) / len(kept) >= WANTED_PRECISION:
            limit = float(candidate)
            break

    scores = fit(x, labels, names, strength)(vectors([t for t, _ in measure]))
    rules_right = combined_right = suggested_right = 0
    wrong = []
    for (text, label), row, margin in zip(measure, scores, margins(scores), strict=True):
        rule = next((m.category for m in match_rules(text)), UNCLEAR)
        similar = names[int(row.argmax())] if margin >= limit else UNCLEAR
        given = rule if rule != UNCLEAR else similar
        rules_right += rule == label
        combined_right += given == label
        if rule == UNCLEAR and similar != UNCLEAR:
            suggested_right += similar == label
            if similar != label:
                wrong.append({"reason": text, "expected": label, "suggested": similar})
    result = {"learned from": len(learn), "measured on": len(measure), "strength": strength,
              "accuracy, one left out": round(accuracy, 3), "margin": round(limit, 2),
              "right with the rules": rules_right,
              "right with rules, then similarity": combined_right, "suggestions right": suggested_right,
              "suggestions wrong": wrong}
    text = json.dumps(result, indent=1, ensure_ascii=False)
    if args.out:
        args.out.write_text(text + "\n", encoding="utf-8", newline="\n")
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
