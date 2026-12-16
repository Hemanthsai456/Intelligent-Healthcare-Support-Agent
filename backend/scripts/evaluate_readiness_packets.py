"""Evaluates IHSA 2.0 Phase 4 evidence-linked readiness on synthetic multi-document packets with planted
gaps and conflicts (data/evaluation/readiness_packets_v1.json).
Run: python -m scripts.evaluate_readiness_packets

Uses the real code end to end without a database: text PDFs are built from the templates below, then
text extraction, the classifier, field extraction, the readiness rules, evidence links, the packet
consistency check and the next-step text run exactly as they do for a checklist. Reports item accuracy,
missing-item recall and precision, contradiction precision and recall, evidence-link correctness (the
quoted value is found at the stored offsets of the stated page, and document links point at documents of
the required type), next-step coverage and overall-status accuracy.

The packets and the rules were written by the same team, so these numbers show the rules behave as
designed on this wording; they are not a measure of accuracy on real prior-authorization packets."""

from __future__ import annotations

import json
import sys
import time
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from app.core.config import get_settings
from app.documents import classifier, packet
from app.documents import fields as field_rules
from app.documents import readiness_rules as rules
from app.documents.extraction import extract_pages
from scripts.build_sample_documents import LABELS, MRI_FORM, _lines, _text_pdf
from scripts.evaluate_document_ai import _BlankOcr, pct
from scripts.seed_data import PA_REQUIREMENT_SETS

SET = Path("data/evaluation/readiness_packets_v1.json")
RESULTS = Path("data/evaluation/results")
PA_TITLE = "Prior Authorization Request (synthetic form)"
REFERRAL_TITLE = "Referral Letter (synthetic)"
NOTE_TITLE = "Clinical Note Summary (synthetic)"
CABG_FORM = dict(MRI_FORM, member_number="SYN-M-000005", procedure_code="SYN-PROC-CARDIAC-CABG",
                 procedure_description="Coronary artery bypass graft (fictional)",
                 conservative_therapy_duration="6 months of medical therapy",
                 facility_name="Maplestone Heart Center (fictional)")
TEMPLATES: dict[str, tuple[str, dict[str, str]]] = {
    "mri_form": (PA_TITLE, MRI_FORM),
    "mri_referral": (REFERRAL_TITLE, {"member_number": "SYN-M-000001",
                                      "referring_provider_name": "Dr. Robin Example (fictional)",
                                      "referral_date": "2026-10-10", "referred_service": "Lumbar spine MRI"}),
    "pt_form": (PA_TITLE, {"member_number": "SYN-M-000003", "procedure_code": "SYN-PROC-PT-EXTENDED",
                           "procedure_description": "Extended outpatient physical therapy",
                           "request_date": "2026-10-20"}),
    "pt_referral": (REFERRAL_TITLE, {"member_number": "SYN-M-000003",
                                     "referring_provider_name": "Dr. Robin Example (fictional)",
                                     "referral_date": "2026-10-01", "referred_service": "Physical therapy extension"}),
    "pt_note": (NOTE_TITLE, {"member_number": "SYN-M-000003", "note_date": "2026-10-15",
                             "author_name": "Sam Therapist (fictional)"}),
    "cabg_form": (PA_TITLE, CABG_FORM),
    "cabg_referral": (REFERRAL_TITLE, {"member_number": "SYN-M-000005",
                                       "referring_provider_name": "Dr. Avery Cardio (fictional)",
                                       "referral_date": "2026-10-10", "referred_service": "Heart bypass surgery"}),
    "cabg_note": (NOTE_TITLE, {"member_number": "SYN-M-000005", "note_date": "2026-10-12",
                               "author_name": "Dr. Avery Cardio (fictional)"}),
    "letter": ("General correspondence (synthetic)", {}),
}
SETS = {s["procedure_code"]: s for s in PA_REQUIREMENT_SETS}


def _build(spec: dict, n: int) -> tuple[str, bytes]:
    title, values = TEMPLATES[spec["template"]]
    values = {k: v for k, v in {**values, **spec.get("set", {})}.items() if k not in spec.get("drop", [])}
    lines = _lines(title, values) if values else _lines(title, {}) + [
        "Thank you for contacting the synthetic support center."]
    unknown = [k for k in values if k not in LABELS]
    if unknown:
        raise ValueError(f"unknown template fields {unknown}")
    return f"{n}-{spec['template']}.pdf", _text_pdf([lines])


def run() -> int:
    data = json.loads(SET.read_text(encoding="utf-8"))
    settings = get_settings()
    active: set[str] = {str(code) for code in SETS}
    totals = {"items": 0, "items_ok": 0, "missing_expected": 0, "missing_found": 0, "missing_predicted": 0,
              "missing_correct": 0, "contra_expected": 0, "contra_predicted": 0, "contra_tp": 0, "links": 0,
              "links_ok": 0, "steps_needed": 0, "steps_ok": 0, "satisfied_without_step": 0, "satisfied": 0,
              "status_ok": 0}
    rows, failures = [], []
    for pk in data["packets"]:
        docs, page_text = [], {}
        for n, spec in enumerate(pk["documents"], 1):
            name, pdf = _build(spec, n)
            pages = extract_pages(pdf, "application/pdf", settings, _BlankOcr(), time.monotonic() + 60)
            doc_type = classifier.classify(pages).document_type
            doc_id = uuid4()
            page_text[doc_id] = {p.page_number: p.text for p in pages}
            results = field_rules.extract_fields(doc_type, pages, active, 0.7)
            docs.append(rules.DocumentEvidence(doc_id, name, doc_type, {
                r.field_name: rules.FieldEvidence(uuid4(), doc_id, name, r.field_name, r.validation_status,
                                                  r.normalized_value, r.raw_value, r.source_page, r.span_start,
                                                  r.span_end, r.field_confidence)
                for r in results}))
        types = {d.document_id: d.detected_type for d in docs}
        req_set = SETS[pk["procedure_code"]]
        statuses, got = [], {}
        for q in req_set["requirements"]:
            req = rules.Requirement(q["requirement_code"], q["rule_type"], q["rule_params"])
            result = rules.evaluate(req, docs)
            links = packet.links(req, result, docs)
            step = packet.next_step(req, q["source_phrase"], result, links)
            statuses.append(result.item_status)
            got[q["requirement_code"]] = result.item_status
            want = pk["expected"][q["requirement_code"]]
            totals["items"] += 1
            totals["items_ok"] += want == result.item_status
            if want != result.item_status:
                failures.append(f"{pk['name']} {q['requirement_code']}: expected {want}, got {result.item_status}")
            totals["missing_expected"] += want == rules.MISSING
            totals["missing_found"] += want == rules.MISSING and result.item_status == rules.MISSING
            totals["missing_predicted"] += result.item_status == rules.MISSING
            totals["missing_correct"] += result.item_status == rules.MISSING and want == rules.MISSING
            if result.item_status == rules.SATISFIED:
                totals["satisfied"] += 1
                totals["satisfied_without_step"] += step is None
            else:
                totals["steps_needed"] += 1
                totals["steps_ok"] += bool(step)
            for lk in links:
                totals["links"] += 1
                if lk.quote is not None:
                    text = page_text[lk.document_id].get(lk.page or 0, "")
                    ok = lk.span_start is not None and text[lk.span_start:lk.span_end] == lk.quote
                elif lk.role == packet.DOCUMENT:
                    ok = types[lk.document_id] == q["rule_params"].get("document_type")
                else:
                    ok = lk.role == packet.UNCLASSIFIED and types[lk.document_id] == "UNRECOGNIZED"
                totals["links_ok"] += ok
                if not ok:
                    failures.append(f"{pk['name']} {q['requirement_code']}: wrong evidence link {lk}")
        found = {(c.kind, c.field_name) for c in packet.consistency(docs, pk["procedure_code"])}
        expected = {tuple(c) for c in pk["contradictions"]}
        totals["contra_expected"] += len(expected)
        totals["contra_predicted"] += len(found)
        totals["contra_tp"] += len(found & expected)
        if found != expected:
            failures.append(f"{pk['name']}: contradictions expected {sorted(expected)}, got {sorted(found)}")
        overall = rules.overall(statuses, len(found))
        totals["status_ok"] += overall == pk["readiness_status"]
        if overall != pk["readiness_status"]:
            failures.append(f"{pk['name']}: overall expected {pk['readiness_status']}, got {overall}")
        rows.append({"packet": pk["name"], "documents": len(docs), "overall": overall,
                     "expected_overall": pk["readiness_status"], "contradictions": sorted(found),
                     "items_correct": sum(got[c] == s for c, s in pk["expected"].items()),
                     "items": len(pk["expected"])})

    t = totals
    metrics = {
        "item_accuracy": pct(t["items_ok"], t["items"]),
        "missing_item_recall": pct(t["missing_found"], t["missing_expected"]),
        "missing_item_precision": pct(t["missing_correct"], t["missing_predicted"]),
        "contradiction_precision": pct(t["contra_tp"], t["contra_predicted"]),
        "contradiction_recall": pct(t["contra_tp"], t["contra_expected"]),
        "evidence_link_correctness": pct(t["links_ok"], t["links"]),
        "next_step_coverage": pct(t["steps_ok"], t["steps_needed"]),
        "satisfied_items_without_step": pct(t["satisfied_without_step"], t["satisfied"]),
        "overall_status_accuracy": pct(t["status_ok"], len(data["packets"])),
    }
    out = {"set": str(SET), "set_version": data["version"], "rules_version": rules.RULES_VERSION,
           "run_at": datetime.now(UTC).isoformat(timespec="seconds"), "packets": len(data["packets"]),
           "metrics": metrics, "counts": totals, "per_packet": rows, "failures": failures}
    RESULTS.mkdir(parents=True, exist_ok=True)
    (RESULTS / "readiness_packets_eval_v1.json").write_text(json.dumps(out, indent=2, default=str) + "\n",
                                                            encoding="utf-8")
    md = [
        "# Readiness packet evaluation v1 (IHSA 2.0 Phase 4)", "",
        f"Run {out['run_at']} · {out['packets']} synthetic packets · rules v{rules.RULES_VERSION}", "",
        "Synthetic, self-authored packets: the numbers show the rules behave as designed on this wording, "
        "not accuracy on real packets.", "",
        "| Metric | Result |", "|---|---|", *[f"| {k.replace('_', ' ')} | {v} |" for k, v in metrics.items()], "",
        "| Packet | Docs | Items correct | Contradictions found | Overall (expected) |", "|---|---|---|---|---|",
        *[f"| {r['packet']} | {r['documents']} | {r['items_correct']}/{r['items']} | "
          f"{', '.join(f'{k} {f}' for k, f in r['contradictions']) or 'none'} | {r['overall']}"
          + ("" if r["overall"] == r["expected_overall"] else f" ({r['expected_overall']})") + " |" for r in rows],
        "", "Failures: " + ("none" if not failures else ""), *[f"- {f}" for f in failures], "",
    ]
    (RESULTS / "readiness_packets_eval_v1.md").write_text("\n".join(md), encoding="utf-8")
    print("\n".join(md))
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(run())
