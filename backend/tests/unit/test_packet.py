"""IHSA 2.0 Phase 4: evidence links, packet consistency and next steps (pure functions)."""

from uuid import uuid4

from app.documents import packet
from app.documents import readiness_rules as rules


def _doc(name, doc_type="PA_REQUEST_FORM", **values):
    doc_id = uuid4()
    fields = {}
    for field_name, value in values.items():
        status, normalized = (value if isinstance(value, tuple) else ("VALID", value))
        fields[field_name] = rules.FieldEvidence(uuid4(), doc_id, name, field_name, status, normalized,
                                                 normalized, 1, 10, 10 + len(normalized or ""))
    return rules.DocumentEvidence(doc_id, name, doc_type, fields)


def _run(rule_type, params, docs, phrase="The thing.", verified=True):
    req = rules.Requirement("REQ-X-01", rule_type, params, source_verified=verified)
    result = rules.evaluate(req, docs)
    links = packet.links(req, result, docs)
    return result, links, packet.next_step(req, phrase, result, links)


def test_satisfied_field_links_every_supporting_value_with_its_span():
    docs = [_doc("a.pdf", member_number="SYN-M-000001"),
            _doc("b.pdf", "REFERRAL_LETTER", member_number="SYN-M-000001")]
    result, links, step = _run("FIELD_PATTERN", {"field": "member_number", "regex": r"^SYN-M-\d{6}$"}, docs)
    assert result.item_status == rules.SATISFIED and step is None
    assert [(lk.filename, lk.role, lk.quote, lk.span_start, lk.span_end) for lk in links] == [
        ("a.pdf", "SUPPORTS", "SYN-M-000001", 10, 22), ("b.pdf", "SUPPORTS", "SYN-M-000001", 10, 22)]


def test_disagreeing_values_are_conflicts_and_the_step_names_both():
    docs = [_doc("a.pdf", member_number="SYN-M-000001"), _doc("b.pdf", member_number="SYN-M-000002")]
    result, links, step = _run("FIELD_PRESENT", {"field": "member_number"}, docs)
    assert result.item_status == rules.MANUAL
    assert {lk.role for lk in links} == {packet.CONFLICTS}
    assert "'SYN-M-000001' in a.pdf p.1" in step and "'SYN-M-000002' in b.pdf p.1" in step


def test_unreadable_and_invalid_values_get_their_own_roles_and_steps():
    docs = [_doc("a.pdf", member_number=("ILLEGIBLE", None))]
    result, links, step = _run("FIELD_PRESENT", {"field": "member_number"}, docs)
    assert result.item_status == rules.UNREADABLE and links[0].role == packet.UNREADABLE
    assert step == "Upload a clearer copy of a.pdf (page 1) so the member number can be read."
    docs = [_doc("a.pdf", requested_service_date=("INVALID_FORMAT", "2026-13-45"))]
    result, links, step = _run("FIELD_PRESENT", {"field": "requested_service_date"}, docs)
    assert links[0].role == packet.CONFLICTS
    assert step.startswith("The requested service date '2026-13-45' in a.pdf p.1 isn't in a valid format")


def test_pattern_mismatch_is_not_matching():
    docs = [_doc("a.pdf", ordering_provider_npi="12345")]
    result, links, step = _run("FIELD_PATTERN", {"field": "ordering_provider_npi", "regex": r"^\d{10}$"}, docs)
    assert result.item_status == rules.MANUAL and links[0].role == packet.NOT_MATCHING
    assert "doesn't match the required format" in step and "ordering provider NPI '12345'" in step


def test_document_type_links_and_steps():
    phrase = "A referral letter from the referring provider"
    params = {"document_type": "REFERRAL_LETTER"}
    result, links, step = _run("DOCUMENT_TYPE_PRESENT", params, [_doc("r.pdf", "REFERRAL_LETTER")], phrase)
    assert result.item_status == rules.SATISFIED
    assert [(lk.filename, lk.role, lk.basis) for lk in links] == [
        ("r.pdf", "DOCUMENT", "Classified as referral letter")]
    result, links, step = _run("DOCUMENT_TYPE_PRESENT", params, [_doc("a.pdf")], phrase)
    assert result.item_status == rules.MISSING and links == []
    assert step == "Upload a referral letter from the referring provider."
    result, links, step = _run("DOCUMENT_TYPE_PRESENT", params, [_doc("a.pdf"), _doc("x.pdf", "UNRECOGNIZED")], phrase)
    assert result.item_status == rules.MANUAL and [lk.role for lk in links] == [packet.UNCLASSIFIED]
    assert 'such as "Referral letter"' in step and "x.pdf" in step


def test_missing_steps_name_only_the_absent_fields_and_where_they_belong():
    params = {"field": "referral_date", "reference_field": "request_date", "max_days_before": 30}
    result, _, step = _run("DATE_WITHIN_DAYS", params, [_doc("a.pdf", request_date="2026-10-20")])
    assert result.item_status == rules.MISSING
    assert step == "Add the referral date to the referral letter and upload it again."
    result, _, step = _run("FIELD_PRESENT", {"field": "requested_service_date"}, [_doc("a.pdf")])
    assert step == "Add the requested service date to the prior authorization request form and upload it again."


def test_manual_and_unverified_items_always_go_to_a_person():
    _, _, step = _run("MANUAL_ONLY", {}, [_doc("a.pdf")], "The visit history for the current plan year.")
    assert step == "A support reviewer checks this item by hand: the visit history for the current plan year."
    _, _, step = _run("FIELD_PRESENT", {"field": "member_number"}, [_doc("a.pdf", member_number="SYN-M-1")],
                      verified=False)
    assert "requirement source couldn't be shown" in step


def test_consistency_flags_values_procedure_and_date_order():
    a = _doc("a.pdf", member_number="SYN-M-000001", procedure_code="SYN-PROC-PT-EXTENDED",
             request_date="2026-10-20", requested_service_date="2026-10-01")
    b = _doc("b.pdf", "REFERRAL_LETTER", member_number="SYN-M-000002", referral_date="2026-10-25")
    found = packet.consistency([a, b], "SYN-PROC-MRI-LUMBAR")
    kinds = sorted((c.kind, c.field_name) for c in found)
    assert kinds == [("DATE_ORDER", "referral_date"), ("DATE_ORDER", "request_date"),
                     ("PROCEDURE_MISMATCH", "procedure_code"), ("VALUES_DIFFER", "member_number")]
    differ = next(c for c in found if c.kind == "VALUES_DIFFER")
    assert differ.detail == "member number differs: 'SYN-M-000001' in a.pdf p.1; 'SYN-M-000002' in b.pdf p.1"
    assert differ.as_dict()["statements"][0]["document_id"] == str(a.document_id)


def test_consistency_ignores_agreement_invalid_values_and_reports_inner_conflicts():
    a = _doc("a.pdf", member_number="SYN-M-000001", requested_service_date=("INVALID_FORMAT", "2026-13-45"))
    b = _doc("b.pdf", member_number="SYN-M-000001", requested_service_date="2026-11-04")
    assert packet.consistency([a, b], None) == []
    c = _doc("c.pdf", member_number=("INCONSISTENT", None))
    found = packet.consistency([c], None)
    assert [(f.kind, f.detail) for f in found] == [("VALUES_DIFFER", "member number has different values within c.pdf")]


def test_overall_needs_a_person_when_the_packet_contradicts_itself():
    assert rules.overall([rules.SATISFIED]) == "DOCUMENTATION_APPEARS_COMPLETE"
    assert rules.overall([rules.SATISFIED], contradictions=1) == "MANUAL_REVIEW_REQUIRED"
    assert rules.overall([rules.MISSING], contradictions=1) == "DOCUMENTATION_INCOMPLETE"
