"""Evaluates IHSA 2.0 Phase 3 document AI on the labelled synthetic set (data/evaluation/document_ai_v2.json).
Run: python -m scripts.evaluate_document_ai

Uses the real code: text extraction, the classifier, field extraction/validation, quality checks and
the text fingerprint. No database and no OCR engine (the set is text PDFs and generated page images;
blank pages read as empty). Reports classification accuracy, field precision/recall/F1 with exact match
on the normalized value, page-reference accuracy, quality-check agreement and duplicate detection. The
set is synthetic and written by the same team as the rules, so these numbers show the rules behave as
designed on this wording; they are not a measure of accuracy on real documents."""

from __future__ import annotations

import io
import json
import sys
import time
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

from app.core.config import get_settings
from app.documents import classifier, quality
from app.documents import fields as field_rules
from app.documents.extraction import PageText, extract_pages
from app.documents.ocr import OcrResult
from scripts.seed_data import PA_REQUIREMENT_SETS
from tests.doc_helpers import BANNER, text_pdf

SET = Path("data/evaluation/document_ai_v2.json")
RESULTS = Path("data/evaluation/results")


class _BlankOcr:
    """Only blank pages reach OCR in this set (every other page has a text layer): it reads nothing."""

    name = "none"

    def available(self) -> bool:
        return True

    def recognize(self, image: bytes, timeout: float) -> OcrResult:
        return OcrResult([])


def pct(n: int, d: int) -> str:
    return f"{100 * n / d:.1f}% ({n}/{d})" if d else "n/a"


def _pages(lines_per_page: list[list[str]]) -> list[PageText]:
    settings = get_settings()
    data = text_pdf(*[[BANNER, *lines] if lines else [] for lines in lines_per_page])
    return extract_pages(data, "application/pdf", settings, _BlankOcr(), time.monotonic() + 60)  # type: ignore[arg-type]


def _image(width: int, height: int, blur: float, border: bool) -> bytes:
    img = Image.new("L", (width, height), 255)
    draw = ImageDraw.Draw(img)
    for y in range(60, height - 60, 26):
        draw.text((70, y), "SYNTHETIC SAMPLE - fictional text line 0123456789", fill=0)
    if border:
        draw.rectangle((0, 0, width - 1, height - 1), outline=0, width=int(min(width, height) * 0.04))
    if blur:
        img = img.filter(ImageFilter.GaussianBlur(blur))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def run() -> int:
    labelled = json.loads(SET.read_text(encoding="utf-8"))
    active = {s["procedure_code"] for s in PA_REQUIREMENT_SETS}
    low = get_settings().extraction_low_confidence

    type_rows, field_rows = [], []
    for doc in labelled["documents"]:
        pages = _pages(doc["pages"])
        result = classifier.classify(pages)
        type_rows.append({"id": doc["id"], "expected": doc["type"], "actual": result.document_type,
                          "confidence": result.confidence, "ok": result.document_type == doc["type"]})
        if not doc["fields"]:
            continue
        got = {r.field_name: r for r in field_rules.extract_fields(result.document_type, pages, active, low)}
        for name, (value, page) in doc["fields"].items():
            r = got.get(name)
            found = r is not None and r.validation_status == "VALID"
            field_rows.append({
                "id": doc["id"], "field": name, "expected": value, "expected_page": page,
                "actual": r.normalized_value if r else None, "status": r.validation_status if r else "NOT_EXTRACTED",
                "actual_page": r.source_page if r else None, "confidence": r.field_confidence if r else None,
                "found": found, "exact": found and r is not None and r.normalized_value == value,
                "page_ok": found and r is not None and r.source_page == page,
            })

    quality_rows = []
    for q in labelled["quality"]:
        if q["kind"] == "pdf":
            pages = _pages(q["pages"])
            _, checks = quality.run(pages, b"", "application/pdf", None)
        else:
            data = _image(q["width"], q["height"], q["blur"], q.get("border", False))
            _, checks = quality.run([PageText(1, "synthetic text", "OCR", "OK")], data, "image/png", None)
        by_code = {c.code: c for c in checks}
        for code, want in q["expected"].items():
            got = by_code.get(code)
            quality_rows.append({"id": q["id"], "check": code, "expected": want,
                                 "actual": got.status if got else "NOT_RUN", "detail": got.detail if got else "",
                                 "ok": bool(got and got.status == want)})

    dup_rows = []
    for d in labelled["duplicates"]:
        same = quality.text_fingerprint(_pages([d["a"]])) == quality.text_fingerprint(_pages([d["b"]]))
        dup_rows.append({"id": d["id"], "expected": d["duplicate"], "actual": same, "ok": same == d["duplicate"]})

    # Field metrics: a prediction is a VALID value; it is correct when it equals the label.
    tp = sum(r["exact"] for r in field_rows)
    predicted = sum(r["found"] for r in field_rows)
    precision = tp / predicted if predicted else 0.0
    recall = tp / len(field_rows) if field_rows else 0.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    per_type = Counter(r["expected"] for r in type_rows)
    per_type_ok = Counter(r["expected"] for r in type_rows if r["ok"])
    summary = {
        "run_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "set_version": labelled["version"], "documents": len(type_rows), "labelled_fields": len(field_rows),
        "classification_accuracy": [sum(r["ok"] for r in type_rows), len(type_rows)],
        "field_precision": round(precision, 3), "field_recall": round(recall, 3), "field_f1": round(f1, 3),
        "field_exact_match": [tp, len(field_rows)],
        "page_reference_accuracy": [sum(r["page_ok"] for r in field_rows if r["found"]), predicted],
        "quality_check_agreement": [sum(r["ok"] for r in quality_rows), len(quality_rows)],
        "duplicate_detection": [sum(r["ok"] for r in dup_rows), len(dup_rows)],
    }
    mismatches = ([f"| {r['id']} · type | {r['expected']} | {r['actual']} ({r['confidence']:.2f}) |"
                   for r in type_rows if not r["ok"]]
                  + [f"| {r['id']} · {r['field']} | {r['expected']} (p.{r['expected_page']}) | {r['status']} "
                     f"{r['actual'] or ''} (p.{r['actual_page']}) |"
                     for r in field_rows if not (r["exact"] and r["page_ok"])]
                  + [f"| {r['id']} · {r['check']} | {r['expected']} | {r['actual']} ({r['detail']}) |"
                     for r in quality_rows if not r["ok"]]
                  + [f"| {r['id']} · duplicate | {r['expected']} | {r['actual']} |" for r in dup_rows if not r["ok"]])
    md = [
        "# Document AI 2.0 evaluation (synthetic labelled set v2.0)", "",
        f"- Run: {summary['run_at']} · documents: {summary['documents']} · labelled fields: "
        f"{summary['labelled_fields']}",
        "- Synthetic documents written by the project team, rendered as text PDFs and generated images; no OCR. "
        "The wording differs from the unit tests, but the same team wrote the rules, so this shows the rules "
        "work as designed on this set. It is not a measure of accuracy on real documents.", "",
        "| Metric | Result |", "|---|---|",
        f"| Classification accuracy (11 classes incl. UNRECOGNIZED) | {pct(*summary['classification_accuracy'])} |",
        f"| Field exact match (normalized value) | {pct(*summary['field_exact_match'])} |",
        f"| Field precision / recall / F1 | {precision:.3f} / {recall:.3f} / {f1:.3f} |",
        f"| Page reference correct (of values found) | {pct(*summary['page_reference_accuracy'])} |",
        f"| Quality checks matching the label | {pct(*summary['quality_check_agreement'])} |",
        f"| Duplicate detection | {pct(*summary['duplicate_detection'])} |", "",
        "## Classification by type", "", "| Type | Correct |", "|---|---|",
        *[f"| {t} | {pct(per_type_ok[t], n)} |" for t, n in sorted(per_type.items())], "",
        "## Mismatches", "", "| Where | Expected | Actual |", "|---|---|---|",
        *(mismatches or ["| (none) | | |"]),
    ]
    RESULTS.mkdir(parents=True, exist_ok=True)
    (RESULTS / "document_ai_eval_v2.json").write_text(json.dumps(
        {"summary": summary, "types": type_rows, "fields": field_rows, "quality": quality_rows,
         "duplicates": dup_rows}, indent=2), encoding="utf-8")
    (RESULTS / "document_ai_eval_v2.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print("\n".join(md))
    return 0


if __name__ == "__main__":
    sys.exit(run())
