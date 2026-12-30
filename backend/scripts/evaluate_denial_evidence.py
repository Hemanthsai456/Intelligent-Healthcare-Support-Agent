"""Measures denial reason classification, hybrid retrieval and the evidence assessment (Phase 3).
Run: python -m scripts.evaluate_denial_evidence --set dev|test [--data denials_v2] [--chunks] [--out results.json]

It builds its own database (ihsa_denial_eval, dropped afterwards) with the seeded synthetic members and plans, both
document collections and the real embedding model. Every item becomes a PDF notice that goes through the real API:
upload, reading, extraction, then the evidence step. So a reason that extraction misses counts as an error here too.

Classification is scored on the set of categories of the notice, retrieval on the ranked passages of every search
(and again with each ranked list alone), the assessment on the notice's status. A citation is checked against the
source file itself. All data is synthetic and written by the author of the rules: the numbers show how this system
behaves on this set, not how it would do on real notices."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import re
import secrets
import statistics
import subprocess
import sys
import tempfile
import time
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pymupdf
import sqlalchemy as sa

DATA = Path("data/evaluation/denials_v1")
DATABASE = "ihsa_denial_eval"  # one per chunk setting when several are compared
ADMIN_URL = os.environ.get("EVAL_ADMIN_URL", "postgresql+psycopg://postgres@127.0.0.1:55432/postgres")
VARIANTS = {"dense only": ("dense",), "full text only": ("keyword",), "dense + full text": ("dense", "keyword"),
            "dense + full text + exact (used)": ("dense", "keyword", "exact")}
CHUNKS = ((60, 0), (60, 15), (100, 20), (160, 30), (240, 40))
TITLES = {"claim": "Notice of Claim Denial", "auth": "Notice of Prior Authorization Denial",
          "drug": "Medication "
                                                                                                     "Denial Letter"}
MEMBERS = {"member": ("priya.member@example.test", "SYN-M-000001"),
           "provider": ("jordan.provider@example.test", "SYN-M-000002")}


def notice(item: dict[str, Any], number: int) -> bytes:
    lines = ["SYNTHETIC SAMPLE - fictional data for evaluation", TITLES[item["kind"]], "Notice date: 2026-12-15",
             f"Member number: {MEMBERS[item['user']][1]}"]
    if item["plan"]:
        lines.append(f"Plan code: {item['plan']}")
    lines.append(f"Authorization number: SYN-AUTH-2026-{number:04d}" if item["kind"] == "auth" else
                 f"Claim number: {item['extra'].get('claim', f'SYN-CLM-2026-9{number:05d}')}")
    if item["date"]:
        lines.append(f"Date of service: {item['date']}")
    if item["service"]:
        lines.append(f"Requested service: {item['service']}")
    if item["extra"].get("drug"):
        lines.append(f"Medication requested: {item['extra']['drug']}")
    lines.append("Decision: Denied")
    many = len(item["reasons"]) > 1
    lines += ["Reasons for denial:" if many else f"Reason for denial: {item['reasons'][0]}"]
    if many:
        lines += [f"{i}. {r}" for i, r in enumerate(item["reasons"], start=1)]
    lines += ["How to appeal:", "You may ask for a review of this decision in writing."]
    doc = pymupdf.open()
    page = doc.new_page(width=612, height=792)
    y = 60
    for line in lines:
        words, row = line.split(), ""
        for word in [*words, None]:
            if word is None or len(row) + len(word) > 92:
                page.insert_text((50, y), row, fontsize=10)
                y, row = y + 16, ""
            if word:
                row = f"{row} {word}".strip()
    return doc.tobytes()


CATEGORIES = ("DOCUMENTATION", "AUTHORIZATION", "ELIGIBILITY", "COVERAGE_OR_BENEFIT", "SUBMISSION", "DUPLICATE",
              "CODING_OR_PROCESSING", "POLICY_SPECIFIC", "OTHER", "UNCLEAR")


def _check(ok: bool, message: str = "indexing failed") -> None:
    if not ok:
        raise RuntimeError(message)


def key(p: Any) -> str:
    return f"{p.document_key}@{p.version}#{p.heading or ''}"


def is_relevant(label_keys: list[str], passage_key: str) -> str | None:
    return next((label for label in label_keys if passage_key.startswith(label)), None)


def ranking(searches: list[dict[str, Any]], use: tuple[str, ...], db: Any, embedder: Any) -> dict[str, Any]:
    from app.denials.policy_search import OUT_OF_PERIOD, search

    recall: dict[int, list[float]] = {1: [], 3: [], 5: []}
    precision, reciprocal, ndcg, hit = [], [], [], []
    for s in searches:
        passages = search(db, embedder, **{**s["args"], "use": use}).passages
        # Versions out of period are never offered as applicable, so they are ranked apart, as the service does.
        ranked = [key(p) for p in passages if s["old"] or p.applicability not in OUT_OF_PERIOD]
        gains = [1 if is_relevant(s["relevant"], k) else 0 for k in ranked]
        total = len(s["relevant"])
        for k in recall:
            recall[k].append(len({is_relevant(s["relevant"], x) for x in ranked[:k]} - {None}) / total)
        precision.append(sum(gains[:3]) / 3)
        hit.append(any(gains[:5]))
        reciprocal.append(next((1 / i for i, g in enumerate(gains, start=1) if g), 0.0))
        ideal = sum(1 / math.log2(i + 1) for i in range(1, min(total, 5) + 1))
        ndcg.append(min(1.0, sum(g / math.log2(i + 1) for i, g in enumerate(gains[:5], start=1)) / ideal))
    mean = statistics.mean
    return {"searches": len(searches), "recall@1": mean(recall[1]), "recall@3": mean(recall[3]),
            "recall@5": mean(recall[5]), "precision@3": mean(precision), "mrr": mean(reciprocal),
            "ndcg@5": mean(ndcg), "relevant source in top 5": mean(hit)}


def classification(rows: list[dict[str, Any]]) -> dict[str, Any]:
    counts: dict[str, Counter] = defaultdict(Counter)
    for r in rows:
        want, got = set(r["expected"]["categories"]), set(r["categories"])
        for c in want | got:
            counts[c]["tp" if c in want and c in got else "fn" if c in want else "fp"] += 1
    per = {}
    for c, n in sorted(counts.items()):
        p = n["tp"] / (n["tp"] + n["fp"]) if n["tp"] + n["fp"] else 0.0
        q = n["tp"] / (n["tp"] + n["fn"]) if n["tp"] + n["fn"] else 0.0
        per[c] = {"items": n["tp"] + n["fn"], "precision": p, "recall": q, "f1": 2 * p * q / (p + q) if p + q else 0.0}
    # Only notices with one expected and one given category have a single cell in a confusion matrix.
    single = [r for r in rows if len(r["expected"]["categories"]) == 1 and len(set(r["categories"])) == 1]
    confusion: dict[str, Counter] = defaultdict(Counter)
    for r in single:
        confusion[r["expected"]["categories"][0]][r["categories"][0]] += 1
    tp, fp, fn = (sum(n[k] for n in counts.values()) for k in ("tp", "fp", "fn"))
    several = [r for r in rows if len(r["expected"]["categories"]) > 1]
    exact = [set(r["expected"]["categories"]) == set(r["categories"]) for r in rows]
    return {"items": len(rows), "exact set of categories": sum(exact),
            "primary category": sum(r["expected"]["categories"][0] == r["primary"] for r in rows),
            "micro precision": tp / (tp + fp), "micro recall": tp / (tp + fn), "micro f1": 2 * tp / (2 * tp + fp + fn),
            "macro f1": statistics.mean(v["f1"] for v in per.values()),
            "weighted f1": sum(v["f1"] * v["items"] for v in per.values()) / (tp + fn),
            "hamming loss": (fp + fn) / (len(rows) * len(CATEGORIES)),
            "mean jaccard": statistics.mean(
                len(set(r["expected"]["categories"]) & set(r["categories"])) /
                len(set(r["expected"]["categories"]) | set(r["categories"])) for r in rows),
            "per category": per, "confusion (expected: given)": {k: dict(v) for k, v in sorted(confusion.items())},
            "left out of the confusion matrix (several categories)": len(rows) - len(single),
            "several reasons": {"items": len(several),
                                "exact": sum(set(r["expected"]["categories"]) == set(r["categories"])
                                             for r in several)}}


def _normal(text: str) -> str:
    return re.sub(r"[^a-z0-9$%]+", " ", text.lower()).strip()


def traceable(evidence: dict[str, Any], files: dict[str, Path]) -> bool:
    """The quoted text is really on the named page (or in the file, when the source has no pages)."""
    path = files[evidence["source_document_id"]]
    if path.suffix == ".pdf":
        with pymupdf.open(path) as doc:
            source = _normal(doc[evidence["page_number"] - 1].get_text())
    else:
        if evidence["page_number"] is not None:
            return False
        source = _normal(path.read_text(encoding="utf-8"))
    pieces = [c.split(": ", 1)[-1] if " | " in line else c for line in evidence["text"].split("\n")
              for c in (line.split(" | ") if " | " in line else [line])]
    return all(_normal(p) in source for p in pieces if _normal(p))


def evidence_scores(rows: list[dict[str, Any]]) -> dict[str, Any]:
    def flagged(name: str, want: Any, got: Any) -> dict[str, int]:
        c = Counter((bool(want(r)), bool(got(r))) for r in rows)
        return {"expected": c[True, True] + c[True, False], "found": c[True, True], "false alarms": c[False, True]}

    rules = [(r, e) for r in rows for e in r["evidence"] if e["relation"] == "STATES_MATCHING_RULE"]
    versioned = [(r, e) for r, e in rules if r["group"] in ("old_version", "expired_policy") or r["date"]]
    labels = {(r["id"], x.split("#")[0]) for r in rows for x in r["expected"]["relevant"]}
    retrieved = [e for r in rows for e in r["evidence"] if e["source_document_id"] in r["files"]]
    return {
        "status": {"items": len(rows), "correct": sum(r["status"] == r["expected"]["status"] for r in rows)},
        "sufficient": flagged("s", lambda r: r["expected"]["status"] == "SUFFICIENT_EVIDENCE",
                              lambda r: r["status"] == "SUFFICIENT_EVIDENCE"),
        "conflict": flagged("c", lambda r: r["expected"]["conflicts"],
                            lambda r: set(r["conflicts"]) & set(r["expected"]["conflicts"]) or (
                                not r["expected"]["conflicts"] and r["conflicts"])),
        "outdated policy": flagged("o", lambda r: r["expected"]["status"] == "OUTDATED_EVIDENCE",
                                   lambda r: r["status"] == "OUTDATED_EVIDENCE"),
        "rule statements cited": len(rules),
        "cited but not labelled as relevant": sum(is_relevant(r["expected"]["relevant"], e["key"]) is None
                                                  for r, e in rules),
        "policy version": {"cited": len(versioned),
                           "labelled version": sum((r["id"], e["key"].split("#")[0]) in labels for r, e in versioned)},
        "citations found in the source file": {
            "checked": len(retrieved), "found": sum(e["traceable"] for e in retrieved)},
    }


def run(name: str, chunks: tuple[int, int] | None, variants: dict[str, tuple[str, ...]],
        data: Path = DATA) -> dict[str, Any]:
    from fastapi.testclient import TestClient

    from app.core.config import get_settings
    from app.db.session import get_session_factory
    from app.denials import policy_search
    from app.main import create_app
    from app.models import KnowledgeDocument
    from app.rag.embeddings import get_embedder
    from app.services import denial_evidence_service, policy_index_service

    settings = get_settings().model_copy(
        update=dict.fromkeys(("document_uploads_per_hour", "document_analyses_per_hour",
                              "evidence_builds_per_hour"), 10**6))
    if chunks:
        settings = settings.model_copy(
            update={"policy_chunk_words": chunks[0], "policy_chunk_overlap_words": chunks[1]})
    with get_session_factory()() as db, db.begin():
        _check(not policy_index_service.ingest(db, settings, get_embedder()).failed)
    app = create_app()
    app.dependency_overrides[get_settings] = lambda: settings
    calls: list[dict[str, Any]] = []
    real = policy_search.search

    def recording(db: Any, embedder: Any, **args: Any) -> Any:
        calls.append(args)
        return real(db, embedder, **args)

    raw = (data / f"{name}.json").read_bytes()
    items = json.loads(raw)["items"]
    rows, searches, seconds = [], [], []
    denial_evidence_service.policy_search.search = recording  # type: ignore[assignment]
    try:
        with TestClient(app) as client, get_session_factory()() as db:
            headers = {}
            for user, (email, _) in MEMBERS.items():
                r = client.post("/api/v1/auth/login", json={
                    "email": email, "password": os.environ["SEED_USER_PASSWORD"]})
                headers[user] = {"Authorization": f"Bearer {r.json()['access_token']}"}
            docs = {str(d.id): d for d in db.scalars(sa.select(KnowledgeDocument))}
            folder = {"GENERAL": Path(settings.rag_knowledge_dir), "DENIAL_POLICY": Path(settings.policy_knowledge_dir)}
            files = {i: folder[d.collection] / d.source_filename for i, d in docs.items()}
            for n, item in enumerate(items, start=1):
                h = headers[item["user"]]
                doc = client.post("/api/v1/documents", headers=h, files={
                    "file": (f"{item['id']}.pdf", notice(item, n), "application/pdf")},
                    data={"declared_purpose": "DENIAL_NOTICE"})
                _check(doc.status_code in (200, 201), doc.text)
                denial = client.post("/api/v1/denials", headers=h,
                                     json={"document_id": doc.json()["document_id"]}).json()
                calls.clear()
                started = time.perf_counter()
                r = client.post(f"/api/v1/denials/{denial['denial_id']}/evidence", headers=h)
                seconds.append(time.perf_counter() - started)
                _check(r.status_code == 201, item["id"] + r.text)
                pack = r.json()
                c = pack["classification"]
                evidence = pack["evidence"]
                for e in evidence:
                    if e["source_document_id"] in docs:
                        d = docs[e["source_document_id"]]
                        e["key"] = f"{d.document_key}@{d.version}#{e['section'] or ''}"
                        # the code guide's entry is one line of a passage; the others are whole passages
                        e["traceable"] = traceable(e, files)
                rows.append({**{k: item[k] for k in ("id", "group", "date", "expected", "reasons")}, "files": set(docs),
                             "primary": c["primary_category"],
                             "categories": [c["primary_category"], *c["secondary_categories"]],
                             "status": pack["evidence_assessment"]["status"],
                             "conflicts": [x["type"] for x in pack["evidence_assessment"]["conflicts"]],
                             "evidence": evidence, "review": pack["requires_human_review"]})
                if item["expected"]["relevant"]:
                    for args in list(calls):
                        # each search is scored on the labels its document types can hold
                        kinds = {f"{d.document_key}@{d.version}" for d in docs.values()
                                 if d.document_type in args["document_types"]}
                        relevant = [x for x in item["expected"]["relevant"] if x.split("#")[0] in kinds]
                        if len(calls) > 1:  # several reasons: keep the labels of this reason's own category
                            relevant = [x for x in relevant if _belongs(x, args["query"])]
                        if relevant:
                            searches.append({"args": args, "relevant": relevant,
                                             "old": item["expected"]["status"] == "OUTDATED_EVIDENCE"})
            table = {label: ranking(searches, use, db, get_embedder()) for label, use in variants.items()}
            words = [n for (n,) in db.execute(sa.text(
                "SELECT c.token_count FROM document_chunks c JOIN knowledge_documents d ON d.id = c.document_id "
                "WHERE d.collection = 'DENIAL_POLICY'"))]
    finally:
        denial_evidence_service.policy_search.search = real
    return {
        "set": name, "sha256": hashlib.sha256(raw).hexdigest(), "items": len(items),
        "groups": dict(Counter(i["group"] for i in items)),
        "categories": dict(Counter(c for i in items for c in i["expected"]["categories"])),
        "chunks": {"words": settings.policy_chunk_words, "overlap": settings.policy_chunk_overlap_words,
                   "count": len(words), "median words": statistics.median(words), "longest": max(words)},
        "classification": classification(rows), "retrieval": table, "evidence": evidence_scores(rows),
        "seconds per notice (median)": round(statistics.median(seconds), 3),
        "errors": [{"id": r["id"], "group": r["group"], "reasons": r["reasons"],
                    "expected": [r["expected"]["categories"], r["expected"]["status"], r["expected"]["conflicts"]],
                    "got": [r["categories"], r["status"], r["conflicts"]],
                    "cited": [[e["key"], e["applicability_status"], e["relation"]]
                              for e in r["evidence"] if "key" in e]}
                   for r in rows if set(r["categories"]) != set(r["expected"]["categories"])
                   or r["status"] != r["expected"]["status"] or bool(r["conflicts"]) != bool(r["expected"]["conflicts"])
                   or any(e["relation"] == "STATES_MATCHING_RULE" and
                          is_relevant(r["expected"]["relevant"], e["key"]) is None for e in r["evidence"])],
    }


_TOPIC = {"claims-processing-policy@1.0#1": "filing", "claims-processing-policy@1.0#2": "form",
          "claims-processing-policy@1.0#3": "documentation", "claims-processing-policy@1.0#5": "code",
          "prior-authorization-policy": "authorization", "gold-plan-benefit-guide@1.0#Imaging": "authorization",
          "imaging-coverage-policy@2.0#3": "documentation", "gold-coverage-exclusions": "excluded"}


def _belongs(label: str, query: str) -> bool:
    topic = next((t for prefix, t in _TOPIC.items() if label.startswith(prefix)), None)
    return topic is None or {"form": "form required information", "documentation": "supporting documentation records",
                             "filing": "submission deadline", "authorization": "authorization required before",
                             "code": "billing requirements", "excluded": "excluded services"}[topic] in query


def compare_chunks(out: Path | None) -> int:
    """Every setting in its own process and database, three at a time."""
    def one(setting: tuple[int, int]) -> dict[str, Any]:
        with tempfile.TemporaryDirectory() as folder:
            result = Path(folder) / "result.json"
            subprocess.run([sys.executable, "-m", "scripts.evaluate_denial_evidence",  # noqa: S603 - fixed arguments
                            "--words", "{},{}".format(*setting), "--out", str(result)], check=True, capture_output=True)
            return json.loads(result.read_text(encoding="utf-8"))["results"][0]

    with ThreadPoolExecutor(3) as pool:
        results = list(pool.map(one, CHUNKS))
    if out:
        out.write_text(json.dumps({"results": results}, indent=1) + "\n", encoding="utf-8", newline="\n")
    for r in results:
        found, right = r["retrieval"]["dense + full text + exact (used)"], r["evidence"]["status"]["correct"]
        print(r["chunks"], {k: round(v, 3) for k, v in found.items()}, f"status {right}/{r['items']}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--set", choices=("dev", "test"), default="dev")
    parser.add_argument("--data", choices=("denials_v1", "denials_v2", "denials_v3"), default="denials_v1")
    parser.add_argument("--chunks", action="store_true", help="compare chunk sizes (dev set only)")
    parser.add_argument("--words", help="one chunk setting, for example 100,20 (dev set only)")
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    if (args.chunks or args.words) and args.set != "dev":
        parser.error("settings are chosen on the dev set only")
    if args.chunks:
        return compare_chunks(args.out)
    chunks = tuple(int(n) for n in args.words.split(",")) if args.words else None
    database = DATABASE + args.data.removeprefix("denials") + ("_{}_{}".format(*chunks) if chunks else "")
    storage = f".local/eval-denials-{database}"
    admin = sa.create_engine(ADMIN_URL, isolation_level="AUTOCOMMIT")
    url = sa.make_url(ADMIN_URL).set(database=database).render_as_string(hide_password=False)
    os.environ.update({"APP_ENV": "development", "DATABASE_URL": url, "JWT_SECRET": secrets.token_hex(32),
                       "SEED_USER_PASSWORD": secrets.token_urlsafe(24), "LLM_PROVIDER": "extractive",
                       "EMBEDDING_PROVIDER": "fastembed", "OCR_ENGINE": "disabled", "LOG_LEVEL": "ERROR",
                       "DOCUMENT_STORAGE_DIR": storage})
    with admin.connect() as c:
        c.execute(sa.text(f"DROP DATABASE IF EXISTS {database} WITH (FORCE)"))
        c.execute(sa.text(f"CREATE DATABASE {database}"))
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
            seed(db, os.environ["SEED_USER_PASSWORD"])
            _check(not ingest_corpus(db, get_embedder(), Path(s.rag_knowledge_dir), chunk_words=s.rag_chunk_words,
                                     overlap_words=s.rag_chunk_overlap_words).failed)
        results = [run(args.set, chunks, VARIANTS, DATA.parent / args.data)]
        get_engine().dispose()
    finally:
        with admin.connect() as c:
            c.execute(sa.text(f"DROP DATABASE IF EXISTS {database} WITH (FORCE)"))
        import shutil

        shutil.rmtree(storage, ignore_errors=True)
    report = {"run_at": datetime.now(UTC).isoformat(timespec="seconds"), "embedding_model": s.embedding_model,
              "results": results}
    if args.out:
        args.out.write_text(json.dumps(report, indent=1) + "\n", encoding="utf-8", newline="\n")
    for r in results:
        print(json.dumps({k: v for k, v in r.items() if k != "errors"}, indent=1))
        for e in r["errors"]:
            print(json.dumps(e))
    return 0


if __name__ == "__main__":
    sys.exit(main())
