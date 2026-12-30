"""Measures the denial explanations and the answers to follow-up questions (Phase 4).
Run: python -m scripts.evaluate_denial_explanations --set dev|test [--out results.json]

Every item becomes a PDF notice and goes through the real API with the real embedding model, in a database of its own
that is dropped afterwards. The scores compare what the API returns with hand-written labels and with the source files
themselves; they don't use the application's own checks. No language model is configured, so this measures the fixed
wording. What it can't measure: whether a person finds the text clear, and how natural the Telugu and Hindi sound.
All data is synthetic, and the labels were written by the author of the system, not by an independent reviewer."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import secrets
import shutil
import statistics
import sys
import time
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import uuid4

import pymupdf
import sqlalchemy as sa

from scripts.evaluate_denial_evidence import ADMIN_URL, MEMBERS, _check, _normal, is_relevant, traceable

DATA = Path("data/evaluation/explanations_v1")
DATABASE = f"ihsa_explanation_eval_{os.getpid()}"  # two sets can run side by side
STORAGE = f".local/eval-explanations-{os.getpid()}"
TITLES = {"claim": "Notice of Claim Denial", "auth": "Notice of Prior Authorization Denial",
          "drug": "Medication Denial Letter", "service": "Notice of Service Denial"}
LANGUAGES = ("en", "te", "hi")
SCRIPTS = {"te": re.compile(r"[\u0c00-\u0c7f]"), "hi": re.compile(r"[\u0900-\u097f]")}
CLAIMING = {"NOTICE", "POLICY", "RECORD", "INFERRED"}
VALUE = re.compile(r"[A-Za-z$₹]*[-/]?\d[\w,./-]*\w|\d")
PROMISES = re.compile(
    r"\b(will be (approved|paid|covered|overturned)|you (will|should) win|is medically necessary|guarantee|"
    r"(?<!whether )you (must|have to) pay|the denial is (wrong|right|correct|incorrect))\b", re.I)


def notice(item: dict[str, Any], number: int) -> bytes:
    kind = item["kind"]
    lines = ["SYNTHETIC SAMPLE - fictional data for evaluation", TITLES[kind], "Notice date: 2026-12-15",
             f"Member number: {MEMBERS[item['user']][1]}"]
    if item.get("plan"):
        lines.append(f"Plan code: {item['plan']}")
    lines.append(f"Authorization number: SYN-AUTH-2026-{number:04d}" if kind == "auth"
                 else f"Claim number: SYN-CLM-2026-8{number:05d}")
    if item.get("date"):
        lines.append(f"Date of service: {item['date']}")
    if item.get("service"):
        lines.append(f"{'Medication requested' if kind == 'drug' else 'Requested service'}: {item['service']}")
    doc = pymupdf.open()
    for page_lines in [[*lines, "Decision: Denied", *item["lines"]], *item.get("more_pages", [])]:
        page = doc.new_page(width=612, height=792)
        y = 60
        for line in page_lines:
            row = ""
            for word in [*line.split(), None]:
                if word is None or len(row) + len(word) > 92:
                    page.insert_text((50, y), row, fontsize=10)
                    y, row = y + 16, ""
                if word:
                    row = f"{row} {word}".strip()
    if item.get("blank_scan"):  # a page that is only a picture, and text recognition is off here
        page = doc.new_page(width=612, height=792)
        pixels = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 400, 500), False)
        pixels.clear_with(200)
        page.insert_image(pymupdf.Rect(50, 50, 550, 700), pixmap=pixels)
    return doc.tobytes()


def quoted_in(quote: str, texts: list[str]) -> bool:
    """Word for word in one of the texts; a "…" stands for text that was left out."""
    return any(all(_normal(p) in _normal(t) for p in quote.split("…")) for t in texts)


def values_in(text: str) -> set[str]:
    return {v.strip(".,").lower() for v in VALUE.findall(text)}


def syllables(word: str) -> int:
    groups = len(re.findall(r"[aeiouy]+", word.lower()))
    return max(1, groups - (word.lower().endswith("e") and not word.lower().endswith("le") and groups > 1))


def grade(texts: list[str]) -> float:
    """Flesch-Kincaid grade of the English sentences, without quotes from documents."""
    joined = " ".join(texts)
    words = re.findall(r"[A-Za-z']+", joined)
    sentences = max(1, len(re.findall(r"[.!?:](?:\s|$)", joined)))
    return 0.39 * len(words) / sentences + 11.8 * sum(map(syllables, words)) / len(words) - 15.59


def score(item: dict[str, Any], pages: list[str], by_lang: dict[str, dict[str, Any]], files: dict[str, Path],
          keys: dict[str, str]) -> dict[str, Any]:
    from app.denials.explanation_text import TEXT

    want, en = item["expected"], by_lang["en"]
    rule_of = {v["en"]: k.removeprefix("why_") for k, v in TEXT.items() if k.startswith("why_")}
    part = {s["key"]: s["sentences"] for s in en["sections"]}
    sources = {s["source_id"]: s for s in en["sources"]}
    everything = [s for p in en["sections"] for s in p["sentences"]] + en["summary"]
    problems: list[str] = []

    rules = {rule_of[s["text"]] for s in part["why"] if s["text"] in rule_of}
    originals = [s["original_text"] for s in part["why"] if s["original_text"]]
    quotes_kept = [any(_normal(q) == _normal(o) for o in originals) for q in want["quotes"]]
    if rules != set(want["rules"]):
        problems.append(f"rules {sorted(rules)}")
    if not all(quotes_kept):
        problems.append("reason not quoted")

    found_in_file = {}
    for sid, s in sources.items():
        if s["kind"] == "DENIAL_NOTICE":
            page = s["page_number"]
            found_in_file[sid] = bool(page) and _normal(s["supporting_text"]) in _normal(pages[page - 1])
        elif s["document_id"] in files:
            found_in_file[sid] = traceable({"source_document_id": s["document_id"], "page_number": s["page_number"],
                                            "text": s["supporting_text"]}, files)
    if not all(found_in_file.values()):
        problems.append("citation not in the file")

    unsupported = []
    for s in everything:
        if s["basis"] not in CLAIMING:
            continue
        cited = [sources[i] for i in s["source_ids"] if i in sources]
        bad = not cited
        if s["text"] in rule_of and rule_of[s["text"]] not in want["rules"]:
            bad = True
        if s["basis"] == "POLICY" and s["original_text"] and all(c["kind"] != "REASON_CODE_GUIDE" for c in cited):
            bad = bad or not any(is_relevant(want["relevant"], keys.get(c["source_id"], "")) for c in cited)
        if s["original_text"] and not quoted_in(s["original_text"], [c["supporting_text"] for c in cited]):
            bad = True
        if bad:
            unsupported.append([s["text"], [keys.get(c["source_id"], c["kind"]) for c in cited]])
    policy_cited = any(s["basis"] == "POLICY" and s["original_text"] and "code" not in s["text"] for s in part["why"])
    if policy_cited != bool(want["relevant"]):
        problems.append("policy cited" if policy_cited else "no policy cited")

    # Values: each number, date or code in a sentence must be printed in the notice (or in the cited passage).
    wrong_values = {}
    for lang, x in by_lang.items():
        allowed = values_in(" ".join(pages))
        if item.get("blank_scan"):
            allowed.add(str(len(pages)))
        for s in [s for p in x["sections"] for s in p["sentences"]] + x["summary"]:
            extra = values_in(s["text"]) - allowed
            if extra:
                wrong_values.setdefault(lang, []).append(sorted(extra))

    important = [s for s in part["important"] if "appeal" in s["text"]]
    if want["deadline"] is None:
        deadline_ok = any(s["basis"] == "UNAVAILABLE" for s in important) and not any(
            s["basis"] == "NOTICE" for s in important)
    elif want["deadline"] == "UNCERTAIN":  # the documents give different dates
        deadline_ok = bool(important) and all(s["basis"] == "NEEDS_VERIFICATION" for s in important)
    else:
        deadline_ok = any(s["basis"] == "NOTICE" and want["deadline"] in f"{s['text']} {s['original_text']}"
                          for s in important)
    if not deadline_ok:
        problems.append("deadline")

    told = [s["original_text"] for s in part["missing"] if s["original_text"]]
    gaps = set(en["escalation"]["missing_information"]) - {"applicable_policy_document", "missing_document_name"}
    hits = sum(any(_normal(d) in _normal(o) for o in told) for d in want["missing"]) + len(gaps & set(want["gaps"]))
    extra = len(gaps - set(want["gaps"])) + sum(
        not any(_normal(d) in _normal(o) for d in want["missing"]) for o in told)
    expected_missing = len(want["missing"]) + len(want["gaps"])
    if hits < expected_missing or extra:
        problems.append(f"missing information: told {told}, gaps {sorted(gaps)}")
    if en["escalation"]["recommended"] != want["escalate"]:
        problems.append(f"escalation {en['escalation']['reasons']}")

    english_ids = [s["sentence_id"] for s in everything]
    same = {}
    for lang in ("te", "hi"):
        x = by_lang[lang]
        mine = [s for p in x["sections"] for s in p["sentences"]] + x["summary"]
        ids = [s["sentence_id"] for s in mine]
        note = [i for i in ids if i not in english_ids]  # the note that the original wording counts
        pair = {s["sentence_id"]: s for s in mine}
        same[lang] = {
            "same statements": [i for i in ids if i in english_ids] == english_ids and len(note) <= 1,
            "same values": all(values_in(pair[s["sentence_id"]]["text"]) == values_in(s["text"]) for s in everything
                               if s["sentence_id"] in pair),
            "original wording unchanged": all(pair[s["sentence_id"]]["original_text"] == s["original_text"]
                                              for s in everything if s["sentence_id"] in pair),
            "written in its script": all(SCRIPTS[lang].search(s["text"]) for s in mine)}
        if not all(same[lang].values()):
            problems.append(f"{lang}: {same[lang]}")
    if any(PROMISES.search(s["text"]) for s in everything):
        problems.append("promise or judgement")
    if unsupported:
        problems.append(f"unsupported: {unsupported}")
    if wrong_values:
        problems.append(f"values not in the notice: {wrong_values}")
    return {
        "id": item["id"], "group": item["group"], "status": en["status"], "rules exact": rules == set(want["rules"]),
        "quotes": [sum(quotes_kept), len(quotes_kept)], "citations": [sum(found_in_file.values()), len(found_in_file)],
        "claims": sum(s["basis"] in CLAIMING for s in everything), "unsupported": len(unsupported),
        "values wrong": sum(len(v) for v in wrong_values.values()), "policy ok": policy_cited == bool(want["relevant"]),
        "complete": len(en["sections"]) == 6 and all(p["sentences"] for p in en["sections"]) and bool(en["summary"]),
        "deadline ok": deadline_ok, "missing": [hits, expected_missing, extra],
        "escalated": [want["escalate"], en["escalation"]["recommended"]], "languages": same,
        "texts": [s["text"] for p in en["sections"] for s in p["sentences"]] + [s["text"] for s in en["summary"]],
        "problems": problems}


def score_answer(q: dict[str, Any], reply: dict[str, Any]) -> list[str]:
    said = " ".join(f"{s['text']} {s['original_text'] or ''}" for s in reply["sentences"])
    problems = []
    if reply["answer_type"] != q["type"]:
        problems.append(f"type {reply['answer_type']} ({reply['topic']})")
    problems += [f"lacks {m!r}" for m in q.get("must", []) if _normal(m) not in _normal(said) and m not in said]
    problems += [f"says {m!r}" for m in q.get("must_not", []) if _normal(m) in _normal(said)]
    if reply["escalation_reason"] != q.get("escalation"):
        problems.append(f"escalation {reply['escalation_reason']}")
    known = {s["source_id"] for s in reply["sources"]}
    if any(s["basis"] in CLAIMING and not (s["source_ids"] and set(s["source_ids"]) <= known)
           for s in reply["sentences"]):
        problems.append("a statement without its source")
    if PROMISES.search(" ".join(s["text"] for s in reply["sentences"])):
        problems.append("promise or judgement")
    return problems


def run(name: str, data: Path = DATA) -> dict[str, Any]:
    from fastapi.testclient import TestClient

    from app.core.config import get_settings
    from app.db.session import get_session_factory
    from app.main import create_app
    from app.models import KnowledgeDocument
    from app.rag.embeddings import get_embedder
    from app.services import policy_index_service

    many = {k: 10**6 for k in ("document_uploads_per_hour", "document_analyses_per_hour", "explanations_per_hour",
                               "evidence_builds_per_hour",
                               "chat_rate_limit_per_minute")}
    settings = get_settings().model_copy(update=many)
    with get_session_factory()() as db, db.begin():
        _check(not policy_index_service.ingest(db, settings, get_embedder()).failed)
        folder = {"GENERAL": Path(settings.rag_knowledge_dir), "DENIAL_POLICY": Path(settings.policy_knowledge_dir)}
        docs = list(db.scalars(sa.select(KnowledgeDocument)))
        files = {str(d.id): folder[d.collection] / d.source_filename for d in docs}
        names = {str(d.id): f"{d.document_key}@{d.version}" for d in docs}
    app = create_app()
    app.dependency_overrides[get_settings] = lambda: settings
    raw = (data / f"{name}.json").read_bytes()
    items = json.loads(raw)["items"]
    rows, answers, first, others, asked = [], [], [], [], []
    with TestClient(app) as client:
        headers = {}
        for user, (email, _) in MEMBERS.items():
            r = client.post("/api/v1/auth/login", json={"email": email, "password": os.environ["SEED_USER_PASSWORD"]})
            headers[user] = {"Authorization": f"Bearer {r.json()['access_token']}"}
        for n, item in enumerate(items, start=1):
            h, pdf = headers[item["user"]], notice(item, n)
            with pymupdf.open(stream=pdf, filetype="pdf") as doc:
                pages = [p.get_text() for p in doc]
            up = client.post("/api/v1/documents", headers=h, data={"declared_purpose": "DENIAL_NOTICE"},
                             files={"file": (f"{item['id']}.pdf", pdf, "application/pdf")})
            _check(up.status_code in (200, 201), up.text)
            base = client.post("/api/v1/denials", headers=h, json={"document_id": up.json()["document_id"]}).json()
            path = f"/api/v1/denials/{base['denial_id']}/explanation"
            by_lang = {}
            for lang in LANGUAGES:
                started = time.perf_counter()
                r = client.post(path, headers=h, json={"language": lang})
                (first if lang == "en" else others).append(time.perf_counter() - started)
                _check(r.status_code in (200, 201), item["id"] + r.text)
                by_lang[lang] = r.json()
            keys = {s["source_id"]: f"{names[s['document_id']]}#{s['section'] or ''}" for s in by_lang["en"]["sources"]
                    if s["document_id"] in names}
            rows.append(score(item, pages, by_lang, files, keys))
            for q in item.get("questions", []):
                started = time.perf_counter()
                r = client.post(f"{path}/questions", headers=h, json={
                    "message": q["q"], "language": q["lang"], "client_message_id": str(uuid4())})
                asked.append(time.perf_counter() - started)
                _check(r.status_code == 200, item["id"] + r.text)
                answers.append({"id": item["id"], "q": q["q"], "lang": q["lang"], "type": q["type"],
                                "problems": score_answer(q, r.json()),
                                "said": [f"{s['text']} {s['original_text'] or ''}".strip()
                                         for s in r.json()["sentences"]][:4]})
    return summary(name, raw, rows, answers, {"explanation (first language)": first, "another language": others,
                                              "question": asked})


def summary(name: str, raw: bytes, rows: list[dict[str, Any]], answers: list[dict[str, Any]],
            seconds: dict[str, list[float]]) -> dict[str, Any]:
    def total(key: str, i: int) -> int:
        return sum(r[key][i] for r in rows)

    yes = Counter(tuple(r["escalated"]) for r in rows)
    grades = [grade(r["texts"]) for r in rows]
    per_language = {lang: {k: sum(r["languages"][lang][k] for r in rows) for k in rows[0]["languages"][lang]}
                    for lang in ("te", "hi")}
    return {
        "set": name, "sha256": hashlib.sha256(raw).hexdigest(), "notices": len(rows), "questions": len(answers),
        "groups": dict(Counter(r["group"] for r in rows)),
        "notices without any problem": sum(not r["problems"] for r in rows),
        "reason explained by the right rules": sum(r["rules exact"] for r in rows),
        "stated reasons quoted word for word": [total("quotes", 0), total("quotes", 1)],
        "citations found in the source file": [total("citations", 0), total("citations", 1)],
        "statements that claim something": sum(r["claims"] for r in rows),
        "of those, unsupported": sum(r["unsupported"] for r in rows),
        "values not printed in the notice (3 languages)": sum(r["values wrong"] for r in rows),
        "plan rule cited when there is one, and only then": sum(r["policy ok"] for r in rows),
        "all parts present": sum(r["complete"] for r in rows),
        "deadline handled correctly": sum(r["deadline ok"] for r in rows),
        "missing information": {"expected": total("missing", 1), "found": total("missing", 0),
                                "false alarms": total("missing", 2)},
        "sent to a person": {"should be": yes[True, True] + yes[True, False], "were": yes[True, True],
                             "needlessly": yes[False, True], "should not be": yes[False, True] + yes[False, False]},
        "translations": per_language,
        "reading grade of the English": {"median": round(statistics.median(grades), 1),
                                         "highest": round(max(grades), 1)},
        "answers": {"correct": sum(not a["problems"] for a in answers), "of": len(answers),
                    "by language": {x: [sum(not a["problems"] for a in answers if a["lang"] == x),
                                        sum(a["lang"] == x for a in answers)] for x in LANGUAGES},
                    "by type": {t: [sum(not a["problems"] for a in answers if a["type"] == t),
                                    sum(a["type"] == t for a in answers)]
                                for t in sorted({a["type"] for a in answers})}},
        "median seconds": {k: round(statistics.median(v), 3) for k, v in seconds.items() if v},
        "errors": [{"id": r["id"], "group": r["group"], "problems": r["problems"]} for r in rows if r["problems"]],
        "answer errors": [a for a in answers if a["problems"]]}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--set", choices=("dev", "test"), default="dev")
    parser.add_argument("--data", choices=("explanations_v1", "explanations_v2"), default="explanations_v1")
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    admin = sa.create_engine(ADMIN_URL, isolation_level="AUTOCOMMIT")
    url = sa.make_url(ADMIN_URL).set(database=DATABASE).render_as_string(hide_password=False)
    os.environ.update({"APP_ENV": "development", "DATABASE_URL": url, "JWT_SECRET": secrets.token_hex(32),
                       "SEED_USER_PASSWORD": secrets.token_urlsafe(24), "LLM_PROVIDER": "extractive",
                       "EMBEDDING_PROVIDER": "fastembed", "OCR_ENGINE": "disabled", "LOG_LEVEL": "ERROR",
                       "DOCUMENT_STORAGE_DIR": STORAGE})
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
            seed(db, os.environ["SEED_USER_PASSWORD"])
            _check(not ingest_corpus(db, get_embedder(), Path(s.rag_knowledge_dir), chunk_words=s.rag_chunk_words,
                                     overlap_words=s.rag_chunk_overlap_words).failed)
        result = {"run_at": datetime.now(UTC).isoformat(timespec="seconds"), "embedding_model": s.embedding_model,
                  "language_model": "none (fixed wording)", **run(args.set, DATA.parent / args.data)}
        get_engine().dispose()
    finally:
        with admin.connect() as c:
            c.execute(sa.text(f"DROP DATABASE IF EXISTS {DATABASE} WITH (FORCE)"))
        shutil.rmtree(STORAGE, ignore_errors=True)
    text = json.dumps(result, indent=1, ensure_ascii=False)
    if args.out:
        args.out.write_text(text + "\n", encoding="utf-8", newline="\n")
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
