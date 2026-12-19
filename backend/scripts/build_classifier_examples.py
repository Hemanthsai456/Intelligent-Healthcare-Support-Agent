"""Collect labelled example documents for the similarity classifier (IHSA 2.0 Phase 13).

Sources are development data only: final_v1 to final_v5 documents and the sample PDFs (Phase 15 added final_v4
and final_v5 once they were spent). The held-out set final_v6 is never read. Each example keeps its first page of
text and its type; documents that are not health documents are stored as OTHER (the "not a health document"
group).

    python -m scripts.build_classifier_examples
"""

from __future__ import annotations

import json
from pathlib import Path

import pymupdf

ROOT = Path(__file__).resolve().parents[1]
EVAL = ROOT / "data" / "evaluation"
SAMPLES = ROOT / "data" / "samples" / "documents"
OUT = ROOT / "data" / "documents" / "classifier_examples.json"
DEV_SETS = ("final_v1", "final_v2", "final_v3", "final_v4", "final_v5")
HEART = {"clinical_note_heart_surgery.pdf": "CLINICAL_NOTE_SUMMARY", "pa_request_heart_surgery.pdf": "PA_REQUEST_FORM",
         "referral_letter_heart_surgery.pdf": "REFERRAL_LETTER"}


def main() -> None:
    examples, seen = [], set()

    def add(source: str, doc_type: str, text: str) -> None:
        text = text.strip()
        if not text or text in seen:  # alternate renders share text
            return
        seen.add(text)
        examples.append({"id": source, "type": "OTHER" if doc_type == "UNRECOGNIZED" else doc_type, "text": text})

    for name in DEV_SETS:
        spec = json.loads((EVAL / name / "documents.json").read_text(encoding="utf-8"))
        for doc in spec["documents"] + spec["packet_documents"]:
            if doc.get("pages") and doc.get("render", "text") != "noise":
                add(f"{name}:{doc['id']}", doc["type"], "\n".join(doc["pages"][0]))
    expected = json.loads((SAMPLES / "expected.json").read_text(encoding="utf-8"))["documents"]
    pdfs = {name: e["detected_document_type"] for name, e in expected.items() if name.endswith(".pdf")}
    pdfs.update({f"heart_surgery/{n}": t for n, t in HEART.items()})
    for name, doc_type in sorted(pdfs.items()):
        with pymupdf.open(SAMPLES / name) as pdf:
            add(f"sample:{name}", doc_type, pdf[0].get_text())  # scanned samples have no text layer and are skipped
    OUT.write_text(json.dumps({"note": "Development examples for app/documents/similarity.py; never from a held-out "
                                       "set. Rebuild with python -m scripts.build_classifier_examples.",
                               "sources": list(DEV_SETS) + ["data/samples/documents"], "examples": examples},
                              indent=1, ensure_ascii=False), encoding="utf-8")
    print(f"{len(examples)} examples -> {OUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
