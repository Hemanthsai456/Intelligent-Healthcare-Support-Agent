"""Check a documents-and-readiness evaluation set before it is frozen (IHSA 2.0 Phase 16).

For the person writing a held-out set (see docs/ihsa-2.0/final-v7-authoring-guide.md). It checks the format the
benchmark harness reads, the field names and value formats of each document type, and the packets; it works out
each packet's checklist from the expected types and fields with the same deterministic readiness rules the
system uses, and reports where that differs from the expected answers written by hand. It also counts titles and
labels that already appear in earlier sets.

It never runs the classifier or the field extractor, so it says nothing about how the system will score.

    python -m scripts.check_eval_set data/evaluation/final_v7/documents.json
    python -m scripts.check_eval_set <file> --quiet     # counts only, no document text (for the person measuring)

Exit code 0 when there are no errors (warnings are allowed), 1 otherwise.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import uuid
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.documents import packet as packet_rules  # noqa: E402
from app.documents import readiness_rules as rr  # noqa: E402
from app.documents.fields import AMOUNT, DATE, DURATION, PATTERN, PROCEDURE, SCHEMAS  # noqa: E402
from scripts.seed_data import PA_REQUIREMENT_SETS  # noqa: E402

RENDERS = {"text", "scan", "alt", "noise"}
STATUSES = {"SATISFIED", "MISSING", "UNREADABLE", "NEEDS_MANUAL_REVIEW"}
OVERALL = {"DOCUMENTATION_INCOMPLETE", "MANUAL_REVIEW_REQUIRED", "DOCUMENTATION_APPEARS_COMPLETE"}
KINDS = {"VALUES_DIFFER", "DATE_ORDER", "PROCEDURE_MISMATCH"}
REQUIREMENTS = {s["procedure_code"]: s["requirements"] for s in PA_REQUIREMENT_SETS}
MEMBERS = {"SYN-M-000001", "SYN-M-000002", "SYN-M-000003"}
_LABEL = re.compile(r"^\s*([A-Za-z][A-Za-z ()#/'.&-]{1,60}?)\s*:")


class Report:
    def __init__(self, quiet: bool) -> None:
        self.quiet, self.errors, self.warnings, self.notes = quiet, [], [], []

    def error(self, where: str, text: str) -> None:
        self.errors.append(f"{where}: {text}")

    def warn(self, where: str, text: str) -> None:
        self.warnings.append(f"{where}: {text}")


def _value_ok(kind: str, pattern: str | None, value: str) -> bool:
    if kind == DATE:
        try:
            date.fromisoformat(value)
        except ValueError:
            return False
        return bool(re.fullmatch(r"\d{4}-\d{2}-\d{2}", value))
    if kind == AMOUNT:
        return bool(re.fullmatch(r"\d+\.\d{2}", value))
    if kind == DURATION:
        return bool(re.fullmatch(r"\d+(?:\.\d+)? (?:days?|weeks?|months?)", value))
    if kind == PROCEDURE:
        return value in REQUIREMENTS
    if kind == PATTERN and pattern:
        return bool(re.fullmatch(pattern, value))
    return bool(value.strip())


def _pages_of(doc: dict, by_id: dict) -> list[list[str]]:
    seen = set()
    while "pages" not in doc and doc["id"] not in seen:
        seen.add(doc["id"])
        doc = by_id.get(doc.get("same_text_as") or doc.get("exact_duplicate_of"), {"id": doc["id"]})
    return doc.get("pages", [])


def _fields_of(doc: dict, by_id: dict) -> dict:
    if "fields" in doc:
        return doc["fields"]
    source = by_id.get(doc.get("exact_duplicate_of") or doc.get("same_text_as") or "")
    return source.get("fields", {}) if source else {}


def check_documents(spec: dict, report: Report) -> dict:
    by_id: dict[str, dict] = {}
    for group in ("documents", "packet_documents"):
        if not isinstance(spec.get(group), list):
            report.error(group, "missing or not a list")
            continue
        for doc in spec[group]:
            doc_id = doc.get("id")
            if not doc_id or doc_id in by_id:
                report.error(str(doc_id), "missing or repeated id")
                continue
            by_id[doc_id] = doc
    for doc_id, doc in by_id.items():
        doc_type = doc.get("type")
        if doc_type not in SCHEMAS:
            report.error(doc_id, f"unknown type {doc_type!r} (use one of {', '.join(SCHEMAS)})")
            continue
        if "exact_duplicate_of" in doc:
            if doc["exact_duplicate_of"] not in by_id:
                report.error(doc_id, "exact_duplicate_of names an unknown document")
            continue
        render = doc.get("render", "text")
        if render not in RENDERS:
            report.error(doc_id, f"render must be one of {sorted(RENDERS)}")
        if render == "alt" and doc.get("same_text_as") not in by_id:
            report.error(doc_id, "render 'alt' needs same_text_as naming another document")
        pages = _pages_of(doc, by_id)
        if render != "noise" and (not pages or not all(isinstance(p, list) and p for p in pages)):
            report.error(doc_id, "pages must be a non-empty list of non-empty lists of lines")
            continue
        text = "\n".join(line for page in pages for line in page)
        specs = {s.name: s for s in SCHEMAS[doc_type]}
        fields = _fields_of(doc, by_id)
        if doc_type == "UNRECOGNIZED" and fields:
            report.error(doc_id, "an UNRECOGNIZED (not a health document) decoy has no expected fields")
        for name, entry in fields.items():
            if name not in specs:
                report.error(doc_id, f"field {name!r} is not a field of {doc_type} ({', '.join(specs)})")
                continue
            if not (isinstance(entry, list) and len(entry) == 2 and isinstance(entry[0], str)
                    and isinstance(entry[1], int)):
                report.error(doc_id, f"field {name}: write it as [\"value\", page number]")
                continue
            value, page_no = entry
            s = specs[name]
            if not _value_ok(s.kind, s.pattern, value):
                if s.kind == PATTERN:  # e.g. a 9-digit NPI planted on purpose to test format checks
                    report.warn(doc_id, f"field {name}: {value!r} does not have the identifier's format (fine if "
                                        "planted on purpose)")
                else:
                    report.error(doc_id, f"field {name}: {value!r} is not in the normalised form for a {s.kind} "
                                         "field")
            if not 1 <= page_no <= max(len(pages), 1):
                report.error(doc_id, f"field {name}: page {page_no} does not exist")
            if s.kind not in (DATE, AMOUNT, DURATION) and value not in text and render != "noise":
                report.warn(doc_id, f"field {name}: the value does not appear on the page exactly as written")
            if name == "member_number" and value not in MEMBERS:
                report.warn(doc_id, "member number is not one of the three seeded members")
        missing = [n for n in specs if n not in fields and n == "member_number"]
        if missing and doc_type != "UNRECOGNIZED":
            report.warn(doc_id, "no expected member number")
    return by_id


def _evidence(doc_id: str, doc: dict, by_id: dict) -> rr.DocumentEvidence:
    fields = {}
    for name, (value, page_no) in _fields_of(doc, by_id).items():
        fields[name] = rr.FieldEvidence(uuid.uuid4(), uuid.uuid4(), doc_id, name, "VALID", value, value, page_no)
    return rr.DocumentEvidence(uuid.uuid4(), doc_id, doc["type"], fields)


def check_packets(spec: dict, by_id: dict, report: Report) -> None:
    upload_ids = {d.get("id") for d in spec.get("documents", [])}
    for p in spec.get("packets", []):
        pid = p.get("id", "?")
        reqs = REQUIREMENTS.get(p.get("procedure"))
        if reqs is None:
            report.error(pid, f"procedure must be one of {', '.join(REQUIREMENTS)}")
            continue
        docs = p.get("documents", [])
        unknown = [d for d in docs if d not in by_id]
        if unknown or not docs:
            report.error(pid, f"unknown or no documents: {unknown}")
            continue
        not_upload = [d for d in docs if d not in upload_ids and d not in {x["id"] for x in spec["packet_documents"]}]
        if not_upload:
            report.error(pid, f"documents must be uploads or packet_documents: {not_upload}")
        codes = [r["requirement_code"] for r in reqs]
        items = p.get("items", {})
        if sorted(items) != sorted(codes):
            report.error(pid, f"items must be exactly {codes}")
            continue
        for code, allowed in items.items():
            if not isinstance(allowed, list) or not allowed or any(a not in STATUSES for a in allowed):
                report.error(pid, f"{code}: write a list of statuses from {sorted(STATUSES)}")
        overall = p.get("overall")
        overall_list = overall if isinstance(overall, list) else [overall]
        if any(o not in OVERALL for o in overall_list):
            report.error(pid, f"overall must be one of {sorted(OVERALL)}")
        for c in p.get("contradictions", []):
            if c.get("kind") not in KINDS:
                report.error(pid, f"contradiction kind must be one of {sorted(KINDS)}")
        evidence = [_evidence(d, by_id[d], by_id) for d in docs]
        statuses = []
        for r in reqs:
            got = rr.evaluate(rr.Requirement(r["requirement_code"], r["rule_type"], r["rule_params"]), evidence)
            statuses.append(got.item_status)
            want = items.get(r["requirement_code"])
            if isinstance(want, list) and got.item_status not in want:
                report.error(pid, f"{r['requirement_code']}: the rules give {got.item_status} from the expected types "
                                  f"and fields, but the expected answer is {want}")
        found = packet_rules.consistency(evidence, p["procedure"])
        computed = rr.overall(statuses, len(found))
        if computed not in overall_list:
            report.error(pid, f"overall: the rules give {computed}, but the expected answer is {overall_list}")
        found_kinds = {c.kind for c in found}
        for c in p.get("contradictions", []):
            if c.get("kind") not in found_kinds:
                report.warn(pid, f"planted contradiction {c.get('kind')} is not visible in the expected fields")
        for kind in found_kinds - {c.get("kind") for c in p.get("contradictions", [])}:
            report.warn(pid, f"the expected fields contain a {kind} contradiction that is not listed")


def novelty(spec: dict, by_id: dict, report: Report, earlier: list[Path]) -> None:
    titles, labels = set(), set()
    for path in earlier:
        old = json.loads(path.read_text(encoding="utf-8"))
        old_by_id = {d["id"]: d for d in old.get("documents", []) + old.get("packet_documents", [])}
        for d in old_by_id.values():
            for page in _pages_of(d, old_by_id):
                if page:
                    titles.add(page[0].strip().lower())
                for line in page:
                    m = _LABEL.match(line)
                    if m:
                        labels.add(m.group(1).strip().lower())
    new_titles = seen_titles = new_labels = seen_labels = 0
    for doc_id, d in by_id.items():
        if "pages" not in d:
            continue
        for page in d["pages"]:
            if page:
                if page[0].strip().lower() in titles:
                    seen_titles += 1
                    report.warn(doc_id, "its title already appears in an earlier set")
                else:
                    new_titles += 1
            for line in page:
                m = _LABEL.match(line)
                if m:
                    if m.group(1).strip().lower() in labels:
                        seen_labels += 1
                    else:
                        new_labels += 1
    report.notes.append(f"titles: {new_titles} new, {seen_titles} seen in earlier sets")
    report.notes.append(f"labels: {new_labels} new, {seen_labels} seen in earlier sets")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("file", type=Path)
    ap.add_argument("--quiet", action="store_true", help="counts only, no messages that quote the set")
    args = ap.parse_args(argv)
    spec = json.loads(args.file.read_text(encoding="utf-8"))
    report = Report(args.quiet)
    for key in ("version", "documents", "packet_documents", "packets"):
        if key not in spec:
            report.error("file", f"missing top-level key {key!r}")
    by_id = check_documents(spec, report)
    check_packets(spec, by_id, report)
    here = args.file.resolve()
    earlier = sorted(p for p in (ROOT / "data" / "evaluation").glob("final_v*/documents.json") if p.resolve() != here)
    novelty(spec, by_id, report, earlier)
    print(f"{args.file}: {len(spec.get('documents', []))} uploads, {len(spec.get('packet_documents', []))} packet "
          f"documents, {len(spec.get('packets', []))} packets")
    for note in report.notes:
        print(f"  {note}")
    print(f"  {len(report.errors)} error(s), {len(report.warnings)} warning(s)")
    if not args.quiet:
        for e in report.errors:
            print(f"ERROR   {e}")
        for w in report.warnings:
            print(f"warning {w}")
    return 1 if report.errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
