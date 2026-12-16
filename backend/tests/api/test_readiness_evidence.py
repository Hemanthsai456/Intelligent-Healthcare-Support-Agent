"""IHSA 2.0 Phase 4: evidence-linked readiness checklists, packet consistency, next steps and staff item
review (PostgreSQL)."""

import time
from uuid import uuid4

import pytest
from sqlalchemy import func, select

from app.core.config import get_settings
from app.db.session import get_session_factory
from app.documents.extraction import extract_pages
from app.models import ChecklistEvidenceLink, ChecklistItemReview
from tests.conftest import AGENT_A, MEMBER_A
from tests.doc_helpers import PA_LINES, REFERRAL_LINES, FakeOcr, text_pdf
from tests.helpers import assert_error, latest_audit

pytestmark = pytest.mark.postgres
PROVIDER = "casey.provider@example.test"  # own upload budget, apart from the other document tests
AGENT_B = "taylor.agent@example.test"
MRI = "SYN-PROC-MRI-LUMBAR"


def _swap(lines, prefix, value):
    return [f"{prefix}: {value}" if line.startswith(f"{prefix}:") else line for line in lines]


@pytest.fixture
def packet(client, auth, knowledge):
    def _make(*documents: tuple[str, list[str]], procedure=MRI):
        ids, pdfs = [], {}
        for name, lines in documents:
            pdf = text_pdf(lines + [f"Reference: {uuid4()}"])
            r = client.post("/api/v1/documents", files={"file": (name, pdf, "application/pdf")},
                            headers=auth(PROVIDER))
            assert r.status_code == 201, r.text
            doc_id = r.json()["document_id"]
            assert client.post(f"/api/v1/documents/{doc_id}/analyze", headers=auth(PROVIDER)).status_code in (200, 202)
            ids.append(doc_id)
            pdfs[doc_id] = pdf
        r = client.post("/api/v1/authorization/readiness", headers=auth(PROVIDER),
                        json={"procedure_code": procedure, "document_ids": ids})
        assert r.status_code == 201, r.text
        return r.json(), pdfs

    return _make


def _item(checklist, code):
    return next(i for i in checklist["items"] if i["requirement_code"] == code)


def test_items_link_to_document_page_and_the_exact_quoted_value(packet):
    checklist, pdfs = packet(("form.pdf", PA_LINES), ("referral.pdf", REFERRAL_LINES))
    assert checklist["consistency_findings"] == []
    member = _item(checklist, "REQ-MRI-04")
    assert member["item_status"] == "SATISFIED" and member["next_step"] is None
    assert {(lk["original_filename"], lk["role"], lk["quote"]) for lk in member["links"]} == {
        ("form.pdf", "SUPPORTS", "SYN-M-000001"), ("referral.pdf", "SUPPORTS", "SYN-M-000001")}
    # Evidence-link correctness: the offsets point at the quoted value in that page's text.
    settings = get_settings()
    for item in checklist["items"]:
        for lk in item["links"]:
            if lk["quote"] is None:
                continue
            pages = extract_pages(pdfs[lk["document_id"]], "application/pdf", settings, FakeOcr(),
                                  time.monotonic() + 30)
            text = pages[lk["page"] - 1].text
            assert text[lk["span_start"]:lk["span_end"]] == lk["quote"], lk
    referral = _item(checklist, "REQ-MRI-05")
    assert referral["links"] == [{
        "document_id": referral["links"][0]["document_id"], "original_filename": "referral.pdf", "role": "DOCUMENT",
        "page": 1, "field_name": None, "quote": None, "span_start": None, "span_end": None,
        "basis": "Classified as referral letter", "field_review": None}]
    manual = _item(checklist, "REQ-MRI-06")
    assert manual["next_step"].startswith("A support reviewer checks this item by hand")
    assert "Next steps:" in checklist["reviewer_summary"] and "REQ-MRI-06" in checklist["reviewer_summary"]


def test_missing_items_get_a_concrete_next_step(packet):
    lines = [line for line in PA_LINES if not line.startswith(("Ordering provider NPI", "Conservative"))]
    checklist, _ = packet(("form.pdf", lines))
    assert checklist["readiness_status"] == "DOCUMENTATION_INCOMPLETE"
    assert _item(checklist, "REQ-MRI-05")["next_step"] == "Upload a referral letter from the referring provider."
    assert _item(checklist, "REQ-MRI-02")["next_step"] == (
        "Add the ordering provider NPI to the prior authorization request form and upload it again.")
    assert _item(checklist, "REQ-MRI-05")["links"] == []


def test_contradictions_across_documents_are_flagged_not_resolved(packet):
    referral = _swap(REFERRAL_LINES, "Member number", "SYN-M-000099")
    checklist, _ = packet(("form.pdf", PA_LINES), ("referral.pdf", referral))
    findings = checklist["consistency_findings"]
    assert [(f["kind"], f["field_name"]) for f in findings] == [("VALUES_DIFFER", "member_number")]
    assert {(s["filename"], s["value"]) for s in findings[0]["statements"]} == {
        ("form.pdf", "SYN-M-000001"), ("referral.pdf", "SYN-M-000099")}
    item = _item(checklist, "REQ-MRI-04")
    # Neither value was picked: the item needs a person and both values are linked as conflicting.
    assert item["item_status"] == "NEEDS_MANUAL_REVIEW"
    assert {lk["role"] for lk in item["links"]} == {"CONFLICTS"}
    assert "SYN-M-000001" in item["next_step"] and "SYN-M-000099" in item["next_step"]
    assert checklist["readiness_status"] == "MANUAL_REVIEW_REQUIRED"
    assert "Contradictions across the documents" in checklist["reviewer_summary"]
    assert latest_audit("READINESS_CHECKLIST_CREATED", checklist["checklist_id"]).event_metadata[
        "contradiction_count"] == 1


def test_dates_in_an_impossible_order_are_flagged(packet):
    referral = _swap(REFERRAL_LINES, "Referral date", "2026-10-25")  # after the 2026-10-20 request date
    checklist, _ = packet(("form.pdf", PA_LINES), ("referral.pdf", referral))
    kinds = [(f["kind"], f["field_name"]) for f in checklist["consistency_findings"]]
    assert kinds == [("DATE_ORDER", "referral_date")]
    assert "2026-10-25" in checklist["consistency_findings"][0]["detail"]
    assert checklist["readiness_status"] == "MANUAL_REVIEW_REQUIRED"


@pytest.fixture
def linked(client, auth, packet):
    """A checklist sent for review and assigned to AGENT_A."""
    checklist, _ = packet(("form.pdf", PA_LINES), ("referral.pdf", REFERRAL_LINES))
    offer = checklist["escalation_offer"]
    r = client.post("/api/v1/support-cases", headers={**auth(PROVIDER), "Idempotency-Key": str(uuid4())},
                    json={k: offer[k] for k in ("category", "escalation_reason", "summary", "related_checklist_id",
                                                "document_ids")})
    assert r.status_code == 201, r.text
    case = client.get(f"/api/v1/support-cases/{r.json()['case_id']}", headers=auth(AGENT_A)).json()
    r = client.patch(f"/api/v1/support-cases/{case['case_id']}", headers=auth(AGENT_A),
                     json={"version": case["version"], "assign_to_me": True})
    assert r.status_code == 200, r.text
    return checklist, r.json()


def test_assigned_agent_reviews_an_item_without_changing_its_status(client, auth, linked):
    checklist, case = linked
    cid = checklist["checklist_id"]
    queue = client.get("/api/v1/authorization/review-queue", headers=auth(AGENT_A)).json()["items"]
    mine = [i for i in queue if i["checklist_id"] == cid]
    assert [i["requirement_code"] for i in mine] == ["REQ-MRI-06"]
    assert mine[0]["case_numbers"] == [case["case_number"]] and mine[0]["next_step"]

    url = f"/api/v1/authorization/checklists/{cid}/items/REQ-MRI-06/review"
    r = client.post(url, headers=auth(AGENT_A), json={"decision": "EVIDENCE_CONFIRMED", "note": "Rationale present."})
    assert r.status_code == 200, r.text
    item = _item(r.json(), "REQ-MRI-06")
    assert item["item_status"] == "NEEDS_MANUAL_REVIEW"  # the engine result is kept as computed
    assert item["review"]["decision"] == "EVIDENCE_CONFIRMED" and item["review"]["note"] == "Rationale present."
    assert r.json()["readiness_status"] == checklist["readiness_status"]
    audit = latest_audit("READINESS_ITEM_REVIEWED", cid)
    assert audit.actor_role == "SUPPORT_AGENT"
    assert audit.event_metadata == {"requirement_code": "REQ-MRI-06", "decision": "EVIDENCE_CONFIRMED"}
    # The owner sees the staff check too, and it leaves the queue.
    owner_view = client.get(f"/api/v1/authorization/checklists/{cid}", headers=auth(PROVIDER)).json()
    assert _item(owner_view, "REQ-MRI-06")["review"]["decision"] == "EVIDENCE_CONFIRMED"
    queue = client.get("/api/v1/authorization/review-queue", headers=auth(AGENT_A)).json()["items"]
    assert not [i for i in queue if i["checklist_id"] == cid]
    # Once per item.
    again = client.post(url, headers=auth(AGENT_A), json={"decision": "EVIDENCE_INSUFFICIENT"})
    assert_error(again, 409, "ITEM_ALREADY_REVIEWED")


def test_item_review_is_limited_to_the_assigned_agent(client, auth, linked):
    checklist, _ = linked
    cid = checklist["checklist_id"]
    url = f"/api/v1/authorization/checklists/{cid}/items/REQ-MRI-06/review"
    body = {"decision": "MORE_INFORMATION_NEEDED"}
    assert_error(client.post(url, headers=auth(AGENT_B), json=body), 404, "RESOURCE_NOT_FOUND")
    assert latest_audit("ACCESS_DENIED", cid).reason_code == "NOT_CASE_LINKED"
    for email in (PROVIDER, MEMBER_A):
        assert client.post(url, headers=auth(email), json=body).status_code == 403
        assert client.get("/api/v1/authorization/review-queue", headers=auth(email)).status_code == 403
    other = client.get("/api/v1/authorization/review-queue", headers=auth(AGENT_B)).json()["items"]
    assert all(i["checklist_id"] != cid for i in other)
    missing = f"/api/v1/authorization/checklists/{cid}/items/REQ-MRI-99/review"
    assert_error(client.post(missing, headers=auth(AGENT_A), json=body), 404, "RESOURCE_NOT_FOUND")
    bad = client.post(url, headers=auth(AGENT_A), json={"decision": "APPROVED"})
    assert bad.status_code == 422  # there is no approve or deny decision
    with get_session_factory()() as s:
        assert s.scalar(select(func.count()).select_from(ChecklistItemReview).where(
            ChecklistItemReview.checklist_id == cid)) == 0


def test_evidence_links_are_stored_without_document_text(packet):
    checklist, _ = packet(("form.pdf", PA_LINES))
    with get_session_factory()() as s:
        quotes = {lk.quote for lk in s.scalars(select(ChecklistEvidenceLink)) if lk.quote}
    # Only extracted values, never other lines of the page.
    assert "Supporting rationale: Persistent low back pain after conservative therapy (synthetic text)." not in quotes
    assert not any(q.startswith("Supporting rationale") for q in quotes)
    assert checklist["items"]
