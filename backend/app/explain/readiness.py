"""IHSA 2.0 Phase 10: "Why this status?" for one readiness checklist item.

States the configured rule in plain words, when that rule gives each status, what it found in every submitted
document, and the evidence links and review stored with the item. The status itself is never recomputed here:
it is the one recorded when the checklist was created (rules version shown)."""

from __future__ import annotations

from typing import Any

from app.models import ExtractedField, UploadedDocument
from app.schemas.explain import DocumentFinding, ItemExplanation
from app.schemas.readiness import ChecklistDetail, ChecklistItem

LIMITS = [
    "Readiness checks documentation completeness only. It is not an approval, a denial or a medical-necessity "
    "decision; an authorized person makes any decision.",
    "Values are read from your documents and checked for format, not verified as correct.",
    "The status was recorded when the checklist was created; later uploads need a new checklist.",
]

_FIELD_CONDITIONS = {
    "SATISFIED": "A valid value is found, and every document that has it agrees.",
    "MISSING": "No submitted document contains the value.",
    "UNREADABLE": "The value is there but couldn't be read reliably.",
    "NEEDS_MANUAL_REVIEW": "Documents disagree, or a value is contradictory, so a person must decide.",
}


def _field(name: str) -> str:
    return name.replace("_", " ")


def rule_text(rule_type: str, params: dict[str, Any]) -> str:
    if rule_type == "FIELD_PRESENT":
        return f"Needs a valid {_field(params['field'])} in at least one submitted document."
    if rule_type == "FIELD_PATTERN":
        return (f"Needs a valid {_field(params['field'])} in at least one submitted document, in the format the "
                "requirement set defines.")
    if rule_type == "DATE_WITHIN_DAYS":
        return (f"The {_field(params['field'])} must be on, or at most {params['max_days_before']} days before, the "
                f"{_field(params['reference_field'])}. Both dates must be found and valid.")
    if rule_type == "DOCUMENT_TYPE_PRESENT":
        return f"At least one submitted document must be recognized as a {_field(params['document_type']).lower()}."
    if rule_type == "MANUAL_ONLY":
        return "Always checked by a person; the rules do not decide this item."
    return f"Rule type {rule_type}: checked by a person."


def status_conditions(rule_type: str, params: dict[str, Any]) -> dict[str, str]:
    if rule_type == "DOCUMENT_TYPE_PRESENT":
        kind = _field(params["document_type"]).lower()
        return {"SATISFIED": f"A submitted document is recognized as a {kind}.",
                "MISSING": f"No submitted document is recognized as a {kind}.",
                "NEEDS_MANUAL_REVIEW": f"No {kind} was recognized, but some documents couldn't be classified."}
    if rule_type == "MANUAL_ONLY":
        return {"NEEDS_MANUAL_REVIEW": "Always: a person checks this item."}
    conditions = dict(_FIELD_CONDITIONS)
    if rule_type == "FIELD_PATTERN":
        conditions["NEEDS_MANUAL_REVIEW"] += " Also when the value doesn't match the required format."
    if rule_type == "DATE_WITHIN_DAYS":
        days = params['max_days_before']
        conditions["SATISFIED"] = f"Both dates are found and valid, and the gap is 0 to {days} days."
        conditions["NEEDS_MANUAL_REVIEW"] += " Also when the gap is outside the allowed window."
    return conditions


def _fields_of(rule_type: str, params: dict[str, Any]) -> list[str]:
    if rule_type in ("FIELD_PRESENT", "FIELD_PATTERN"):
        return [params["field"]]
    if rule_type == "DATE_WITHIN_DAYS":
        return [params["field"], params["reference_field"]]
    return []


def findings(db, detail: ChecklistDetail, rule_type: str, params: dict[str, Any]) -> list[DocumentFinding]:
    names = _fields_of(rule_type, params)
    out: list[DocumentFinding] = []
    for ref in detail.documents:
        doc = db.get(UploadedDocument, ref.document_id)
        filename = doc.original_filename if doc else ref.original_filename
        if rule_type == "DOCUMENT_TYPE_PRESENT":
            match = ref.detected_document_type == params["document_type"]
            out.append(DocumentFinding(
                document_id=ref.document_id, original_filename=filename,
                detected_document_type=ref.detected_document_type, field_name=None, found=match,
                validation_status=None, value=None, page=None,
                note="Recognized as the required type." if match else
                f"Recognized as {_field(ref.detected_document_type or 'unknown').lower()}."))
            continue
        rows = {f.field_name: f for f in db.query(ExtractedField).filter(
            ExtractedField.job_id == ref.job_id, ExtractedField.field_name.in_(names))} if names else {}
        for name in names:
            f = rows.get(name)
            found = f is not None and f.validation_status != "ABSENT"
            out.append(DocumentFinding(
                document_id=ref.document_id, original_filename=filename,
                detected_document_type=ref.detected_document_type, field_name=name, found=found,
                validation_status=f.validation_status if f else None,
                value=(f.normalized_value or f.raw_value) if f and found else None,
                page=f.source_page if f else None,
                note=(f.validation_message or f"{_field(name).capitalize()}: {f.validation_status.lower()}.")
                if f and found else f"No {_field(name)} found in this document."))
    return out


def build(db, detail: ChecklistDetail, item: ChecklistItem, rule_params: dict[str, Any]) -> ItemExplanation:
    rule_type = item.rule_type
    try:
        text, conditions = rule_text(rule_type, rule_params), status_conditions(rule_type, rule_params)
        found = findings(db, detail, rule_type, rule_params)
    except KeyError:  # parameters the evaluator would also reject: the item went to a person
        rule_type, rule_params = "MANUAL_ONLY", {}
        text, conditions, found = rule_text(rule_type, {}), status_conditions(rule_type, {}), []
    return ItemExplanation(
        checklist_id=detail.checklist_id,
        requirement_code=item.requirement_code,
        description=item.description,
        is_mandatory=item.is_mandatory,
        rule_type=item.rule_type,
        rule_text=text,
        item_status=item.item_status,
        decision_text=item.explanation,
        status_conditions=conditions,
        findings=found,
        links=item.links,
        requirement_source=item.requirement_source,
        next_step=item.next_step,
        review=item.review,
        rules_version=detail.rules_version,
        created_at=detail.created_at,
        limits=LIMITS,
    )
