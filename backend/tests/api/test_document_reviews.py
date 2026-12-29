"""IHSA 2.0 Phase 3 (PostgreSQL): analysis stores classification confidence, quality checks and field
provenance; uncertain values go to the review queue of the agent assigned to a case linking the document;
the decision is stored next to the AI value, never over it; everything else gets 404 or 403."""

from uuid import uuid4

import pytest
from sqlalchemy import select

from app.core.config import get_settings
from app.db.session import get_session_factory
from app.models import ExtractedField
from tests.conftest import AGENT_A, MEMBER_A, PROVIDER_A
from tests.doc_helpers import BANNER, PA_LINES, text_pdf
from tests.helpers import assert_error, latest_audit

pytestmark = pytest.mark.postgres
AGENT_B = "taylor.agent@example.test"
BAD_CODE = [line if not line.startswith("Procedure code") else "Procedure code: SYN-PROC-UNKNOWN-9"
            for line in PA_LINES]


@pytest.fixture
def api(client, app, auth):
    # Other test files upload as the same accounts; the hourly limits have their own test.
    overrides = {"document_uploads_per_hour": 1000, "document_analyses_per_hour": 1000}
    app.dependency_overrides[get_settings] = lambda: get_settings().model_copy(update=overrides)

    class Api:
        def analyzed(self, email, lines, name="form.pdf"):
            pdf = text_pdf(lines + [f"Reference: {uuid4()}"])  # unique content: no duplicate
            doc = client.post("/api/v1/documents", files={"file": (name, pdf, "application/pdf")},
                              headers=auth(email)).json()
            assert client.post(f"/api/v1/documents/{doc['document_id']}/analyze",
                               headers=auth(email)).status_code == 202
            return self.detail(email, doc["document_id"]).json()

        def detail(self, email, document_id):
            return client.get(f"/api/v1/documents/{document_id}", headers=auth(email))

        def link_to_case(self, owner, document_id, agent=AGENT_A):
            body = {"category": "PA_READINESS_REVIEW", "summary": "Please check the uploaded form (synthetic).",
                    "document_ids": [document_id]}
            case = client.post("/api/v1/support-cases", json=body,
                               headers={**auth(owner), "Idempotency-Key": str(uuid4())}).json()
            preview = client.get(f"/api/v1/support-cases/{case['case_id']}", headers=auth(agent)).json()
            r = client.patch(f"/api/v1/support-cases/{case['case_id']}",
                             json={"version": preview["version"], "assign_to_me": True}, headers=auth(agent))
            assert r.status_code == 200, r.text
            return r.json()

        def queue(self, email, status="OPEN"):
            return client.get("/api/v1/document-reviews", params={"status": status}, headers=auth(email))

        def decide(self, email, item_id, **body):
            return client.post(f"/api/v1/document-reviews/{item_id}/decision", json=body, headers=auth(email))

    return Api()


def test_analysis_stores_type_confidence_quality_and_provenance(api):
    detail = api.analyzed(PROVIDER_A, PA_LINES)
    job = detail["latest_job"]
    assert job["detected_document_type"] == "PA_REQUEST_FORM" and job["classification_confidence"] == 0.95
    assert "title: prior authorization request form" in job["classification_signals"]
    assert job["quality_status"] == "GOOD" and {c["code"] for c in job["quality_checks"]} >= {
        "FILE_READABLE", "BLANK_PAGES", "UNREADABLE_PAGES", "HANDWRITING", "DUPLICATE_CONTENT"}
    member = next(f for f in job["fields"] if f["field_name"] == "member_number")
    assert member["engine"] == "LABEL_RULE" and member["field_confidence"] == 0.95
    assert member["span_end"] - member["span_start"] == len(member["raw_value"])
    assert job["review_items"] == [] and job["open_review_items"] == 0
    assert job["pipeline_version"] == "10.0.0" and job["extraction_schema_version"] == "2.0"
    assert latest_audit("DOCUMENT_ANALYSIS_COMPLETED", detail["document_id"]).event_metadata["quality_status"] == "GOOD"


def test_same_text_in_another_file_is_flagged_as_duplicate(api, client, auth):
    lines = [*PA_LINES, f"Batch {uuid4()}"]
    # Same words, different files: the second splits them over two pages.
    for name, pdf in (("first.pdf", text_pdf(lines)), ("second.pdf", text_pdf(lines[:6], lines[6:]))):
        doc = client.post("/api/v1/documents", files={"file": (name, pdf, "application/pdf")},
                          headers=auth(PROVIDER_A)).json()
        client.post(f"/api/v1/documents/{doc['document_id']}/analyze", headers=auth(PROVIDER_A))
    second = api.detail(PROVIDER_A, doc["document_id"]).json()["latest_job"]
    duplicate = next(c for c in second["quality_checks"] if c["code"] == "DUPLICATE_CONTENT")
    assert duplicate["status"] == "WARN" and "first.pdf" in duplicate["detail"]
    assert second["quality_status"] == "NEEDS_ATTENTION" and "QUALITY_DUPLICATE_CONTENT" in second["warnings"]


def test_new_document_types_are_stored(api):
    lines = [BANNER, "Itemized Bill (synthetic)", "Member number: SYN-M-000001", "Service date: 2026-11-02",
             "Amount due: $240.00"]
    job = api.analyzed(MEMBER_A, lines, name="bill.pdf")["latest_job"]
    assert job["detected_document_type"] == "ITEMIZED_BILL"
    assert {f["field_name"]: f["normalized_value"] for f in job["fields"]}["total_amount"] == "240.00"


def test_review_queue_flow_keeps_the_ai_value_and_is_audited(api):
    detail = api.analyzed(PROVIDER_A, BAD_CODE)
    doc_id = detail["document_id"]
    job = detail["latest_job"]
    item = next(i for i in job["review_items"] if i["field_name"] == "procedure_code")
    assert item["status"] == "OPEN" and item["reason"] == "INVALID_FORMAT"
    assert item["ai_value"] == "SYN-PROC-UNKNOWN-9" and job["open_review_items"] >= 1

    # Not linked to any case yet: no one can see or decide it.
    assert item["item_id"] not in {i["item_id"] for i in api.queue(AGENT_A).json()["items"]}
    assert_error(api.decide(AGENT_A, item["item_id"], decision="CONFIRMED"), 404, "RESOURCE_NOT_FOUND")
    assert latest_audit("ACCESS_DENIED", item["item_id"]).reason_code == "NOT_CASE_LINKED"

    case = api.link_to_case(PROVIDER_A, doc_id)
    queued = next(i for i in api.queue(AGENT_A).json()["items"] if i["item_id"] == item["item_id"])
    assert queued["filename"] == "form.pdf" and queued["case_numbers"] == [case["case_number"]]
    assert item["item_id"] not in {i["item_id"] for i in api.queue(AGENT_B).json()["items"]}
    assert_error(api.decide(AGENT_B, item["item_id"], decision="CONFIRMED"), 404, "RESOURCE_NOT_FOUND")

    assert api.decide(AGENT_A, item["item_id"], decision="CORRECTED").status_code == 422  # value required
    r = api.decide(AGENT_A, item["item_id"], decision="CORRECTED", reviewer_value=" SYN-PROC-MRI-LUMBAR ",
                   note="Handwritten code on the page (synthetic).")
    assert r.status_code == 200, r.text
    decided = r.json()
    assert decided["status"] == "RESOLVED" and decided["decision"] == "CORRECTED"
    assert decided["reviewer_value"] == "SYN-PROC-MRI-LUMBAR" and decided["ai_value"] == "SYN-PROC-UNKNOWN-9"
    assert_error(api.decide(AGENT_A, item["item_id"], decision="CONFIRMED"), 409, "REVIEW_ALREADY_RESOLVED")

    # The owner sees the decision next to the AI value; the extracted field itself is unchanged.
    owner_view = api.detail(PROVIDER_A, doc_id).json()["latest_job"]
    shown = next(i for i in owner_view["review_items"] if i["item_id"] == item["item_id"])
    assert shown["decision"] == "CORRECTED" and shown["ai_value"] == "SYN-PROC-UNKNOWN-9"
    field = next(f for f in owner_view["fields"] if f["field_name"] == "procedure_code")
    assert field["raw_value"] == "SYN-PROC-UNKNOWN-9" and field["validation_status"] == "INVALID_FORMAT"
    with get_session_factory()() as s:
        stored = s.scalar(select(ExtractedField.raw_value).where(ExtractedField.id == field["field_id"]))
    assert stored == "SYN-PROC-UNKNOWN-9"

    resolved = {i["item_id"] for i in api.queue(AGENT_A, "RESOLVED").json()["items"]}
    assert item["item_id"] in resolved
    event = latest_audit("DOCUMENT_REVIEW_DECIDED", item["item_id"])
    assert event.actor_role == "SUPPORT_AGENT" and event.event_metadata["decision"] == "CORRECTED"
    assert "SYN-PROC" not in str(event.event_metadata)  # no values in the audit log


def test_reanalysis_supersedes_old_items(api, client, auth):
    detail = api.analyzed(PROVIDER_A, BAD_CODE)
    doc_id = detail["document_id"]
    old = next(i for i in detail["latest_job"]["review_items"] if i["field_name"] == "procedure_code")
    api.link_to_case(PROVIDER_A, doc_id)
    assert client.post(f"/api/v1/documents/{doc_id}/analyze", headers=auth(PROVIDER_A)).status_code == 202
    new = next(i for i in api.detail(PROVIDER_A, doc_id).json()["latest_job"]["review_items"]
               if i["field_name"] == "procedure_code")
    assert new["item_id"] != old["item_id"]
    queue_ids = {i["item_id"] for i in api.queue(AGENT_A).json()["items"]}
    assert new["item_id"] in queue_ids and old["item_id"] not in queue_ids
    assert_error(api.decide(AGENT_A, old["item_id"], decision="CONFIRMED"), 409, "REVIEW_SUPERSEDED")


@pytest.mark.parametrize("email", [MEMBER_A, PROVIDER_A, "alex.admin@example.test"])
def test_only_support_agents_have_a_review_queue(api, email):
    assert api.queue(email).status_code == 403
    assert api.decide(email, str(uuid4()), decision="CONFIRMED").status_code == 403
