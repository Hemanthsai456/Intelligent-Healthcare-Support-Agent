"""Denial notice intake end to end through the API (PostgreSQL; the analysis runs in-process)."""

import threading
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

import jwt
import pytest
from sqlalchemy import func, select

from app.core.config import get_settings
from app.db.session import get_session_factory
from app.documents.ocr import get_ocr_engine
from app.documents.storage import get_storage
from app.models import (
    AuditLog,
    DenialCorrection,
    DenialNotice,
    DenialRelatedDocument,
    DenialStatement,
    ExtractedField,
    SupportCase,
    UploadedDocument,
)
from app.services import retention_service
from scripts.build_denial_samples import AMBIGUOUS, CLAIM, CONFLICT, CONFLICT_P2, INJECTION, NO_REASON, NOT_DENIAL
from tests.conftest import ADMIN_A, AGENT_A, MEMBER_A, MEMBER_B, PROVIDER_A, TEST_JWT_SECRET
from tests.doc_helpers import BANNER, FakeOcr, image_pdf, png, text_pdf
from tests.helpers import assert_error, latest_audit

pytestmark = pytest.mark.postgres


@pytest.fixture
def api(client, app, auth, knowledge):
    overrides = {"document_uploads_per_hour": 1000, "document_analyses_per_hour": 1000}
    app.dependency_overrides[get_settings] = lambda: get_settings().model_copy(update=overrides)

    class Api:
        def upload(self, email, data, name="notice.pdf", mime="application/pdf"):
            return client.post("/api/v1/documents", files={"file": (name, data, mime)},
                               data={"declared_purpose": "DENIAL_NOTICE"}, headers=auth(email))

        def start(self, email, *pages, kind="NOT_SURE", data=None, name="notice.pdf", mime="application/pdf"):
            data = data or text_pdf(*pages[:-1], [*pages[-1], f"Page mark {uuid4()}"])  # unique: no dedup
            doc = self.upload(email, data, name, mime)
            assert doc.status_code == 201, doc.text
            r = self.call("post", email, "", {"document_id": doc.json()["document_id"], "denial_type": kind})
            assert r.status_code == 201, r.text
            return self.get(email, r.json()["denial_id"]).json()

        def call(self, method, email, path, body=None):
            kw = {"json": body} if body is not None else {}
            return getattr(client, method)(f"/api/v1/denials{path}", headers=auth(email), **kw)

        def get(self, email, denial_id):
            return self.call("get", email, f"/{denial_id}")

        def details(self, email, d, corrections=None, **body):
            return self.call("post", email, f"/{d['denial_id']}/details", {
                "job_id": d["processing_history"][0]["job_id"],
                "corrections": [{"field_name": k, "value": v} for k, v in (corrections or {}).items()], **body})

        def ocr(self, engine):
            app.dependency_overrides[get_ocr_engine] = lambda: engine

    return Api()


def field(d: dict, name: str) -> dict:
    return next(f for f in d["fields"] if f["field_name"] == name)


def _count(model, *where) -> int:
    with get_session_factory()() as s:
        return s.scalar(select(func.count()).select_from(model).where(*where))


# --- intake and extraction -----------------------------------------------------------------------------


def test_a_member_uploads_a_notice_and_sees_what_it_states_with_sources(api):
    d = api.start(MEMBER_A, CLAIM, kind="MEDICAL_CLAIM")
    assert (d["status"], d["notice_type"], d["stage"]) == ("AWAITING_CONFIRMATION", "CLAIM_DENIAL_NOTICE", "COMPLETED")
    assert (d["reference_number"], d["notice_date"]) == ("SYN-CLM-2026-000105", "2026-12-18")
    claim = field(d, "claim_number")
    assert claim["status"] == "SATISFIED" and claim["issue"] is None and claim["required"]
    assert claim["source"]["document_id"] == d["document_id"] and claim["source"]["page"] == 1
    assert claim["source"]["method"] == "TEXT_LAYER" and claim["source"]["span_end"] > claim["source"]["span_start"]
    reason = d["statements"]["reasons"][0]
    assert (reason["code"], reason["quote"]) == ("DN-04", "The service is not listed in the plan's benefits.")
    assert reason["source"]["page"] == 1
    assert field(d, "policy_reference")["issue"] == "ABSENT"  # not in the notice, and said so
    assert d["classification"]["evidence"] and d["warnings"] == [] and d["can_edit"]
    assert not {"explanation", "coverage_decision", "storage_key"} & set(d)


def test_a_provider_reads_a_notice_they_uploaded_and_gets_no_member_record(api, client, auth):
    d = api.start(PROVIDER_A, CLAIM)
    assert d["status"] == "AWAITING_CONFIRMATION" and d["warnings"] == []
    assert_error(client.get("/api/v1/claims/SYN-CLM-2026-000105", headers=auth(PROVIDER_A)), 403, "FORBIDDEN")


def test_a_scanned_notice_is_read_with_ocr_and_marked_as_ocr(api):
    api.ocr(FakeOcr(CLAIM))
    d = api.start(MEMBER_A, data=image_pdf(png(211, 100)))
    assert d["status"] == "AWAITING_CONFIRMATION"
    assert field(d, "claim_number")["source"]["method"] == "OCR"
    assert d["processing_history"][0]["pages_ocr"] == 1


def test_an_image_notice_with_an_unclear_word_asks_for_a_check(api):
    api.ocr(FakeOcr(CLAIM, low_words={"SYN-CLM-2026-000105": 20.0}))
    d = api.start(MEMBER_A, data=png(213, 101), name="notice.png", mime="image/png")
    claim = field(d, "claim_number")
    assert (claim["status"], claim["issue"]) == ("UNREADABLE", "UNREADABLE")
    assert claim["extracted_value"] == "SYN-CLM-2026-000105"  # shown for checking, not trusted


def test_without_ocr_a_scan_is_unreadable_and_nothing_is_claimed(api):
    api.ocr(FakeOcr(error="unavailable"))
    d = api.start(MEMBER_A, data=image_pdf(png(217, 100)))
    assert d["status"] == "UNREADABLE" and "OCR" in d["error_detail"]
    assert d["fields"] == [] and d["processing_history"][0]["stage"] == "OCR"
    assert_error(api.details(MEMBER_A, d, confirm=True), 409, "DENIAL_NOT_READY")


def test_a_blank_page_read_by_ocr_is_unreadable_not_missing(api):
    api.ocr(FakeOcr([]))
    d = api.start(MEMBER_A, data=image_pdf(png(219, 100)))
    assert d["status"] == "UNREADABLE"


def test_missing_reason_reference_and_bad_date_are_three_different_things(api):
    d = api.start(MEMBER_A, NO_REASON)
    assert (field(d, "denial_reason")["status"], field(d, "claim_number")["status"]) == ("MISSING", "MISSING")
    date = field(d, "notice_date")
    assert (date["status"], date["issue"], date["extracted_value"]) == (
        "NEEDS_MANUAL_REVIEW", "INVALID_FORMAT", "2026-13-45")
    confirmed = api.details(MEMBER_A, d, confirm=True).json()
    assert confirmed["status"] == "MORE_INFORMATION_REQUIRED"


def test_conflicts_inside_a_notice_keep_both_values_and_cannot_be_confirmed_away(api):
    d = api.start(MEMBER_A, CONFLICT, CONFLICT_P2)
    service = field(d, "date_of_service")
    assert (service["status"], service["issue"], service["normalized_value"]) == (
        "NEEDS_MANUAL_REVIEW", "CONFLICTING_VALUES", None)
    assert [(v["value"], v["source"]["page"]) for v in service["conflicting_values"]] == [
        ("2026-12-10", 1), ("2026-12-12", 2)]
    assert field(d, "notice_date")["issue"] is None  # another date, another event
    after = api.details(MEMBER_A, d, {"date_of_service": "2026-12-12", "claim_number": "SYN-CLM-2026-000105"},
                        confirm=True).json()
    assert after["status"] == "NEEDS_MANUAL_REVIEW" and after["confirmed_at"]
    assert len(field(after, "date_of_service")["conflicting_values"]) == 2


def test_a_document_that_is_not_a_notice_is_not_treated_as_one(api):
    d = api.start(MEMBER_A, NOT_DENIAL)
    assert (d["status"], d["notice_type"], d["fields"]) == ("NOT_A_DENIAL_NOTICE", "OTHER_INSURANCE_DOCUMENT", [])
    assert_error(api.details(MEMBER_A, d, confirm=True), 409, "DENIAL_NOT_READY")
    r = api.call("post", MEMBER_A, f"/{d['denial_id']}/reprocess", {"treat_as_denial": True})
    assert r.status_code == 202
    again = api.get(MEMBER_A, d["denial_id"]).json()
    assert again["classification"]["status"] == "NEEDS_CONFIRMATION" and again["fields"]
    assert len(again["processing_history"]) == 2


def test_an_ambiguous_letter_needs_the_owner_to_choose_the_type(api):
    d = api.start(MEMBER_A, AMBIGUOUS)
    assert d["classification"]["status"] == "NEEDS_CONFIRMATION"
    assert_error(api.details(MEMBER_A, d, confirm=True), 422, "DENIAL_TYPE_REQUIRED")
    ok = api.details(MEMBER_A, d, confirm=True, notice_type="CLAIM_DENIAL_NOTICE").json()
    assert ok["notice_type"] == "CLAIM_DENIAL_NOTICE" and ok["confirmed_at"]


def test_a_document_analyzed_before_is_read_again_as_a_notice(api, client, auth):
    data = text_pdf([*NOT_DENIAL, str(uuid4())])
    doc = client.post("/api/v1/documents", files={"file": ("a.pdf", data, "application/pdf")},
                      headers=auth(MEMBER_A)).json()["document_id"]
    client.post(f"/api/v1/documents/{doc}/analyze", headers=auth(MEMBER_A))
    first = api.call("post", MEMBER_A, "", {"document_id": doc})
    assert first.status_code == 201
    d = api.get(MEMBER_A, first.json()["denial_id"]).json()
    assert d["classification"] and len(d["processing_history"]) == 2
    second = api.call("post", MEMBER_A, "", {"document_id": doc})
    assert second.status_code == 200 and second.json()["denial_id"] == d["denial_id"]
    assert len(second.json()["processing_history"]) == 2  # not read a third time


@pytest.mark.parametrize(("data", "name", "mime", "status", "code"), [
    (b"hello", "notice.txt", "text/plain", 415, "UNSUPPORTED_FILE_TYPE"),
    (b"", "notice.pdf", "application/pdf", 422, "MALFORMED_FILE"),
    (b"%PDF-1.7 broken", "notice.pdf", "application/pdf", 422, "MALFORMED_FILE"),
    (png(), "notice.pdf", "application/pdf", 415, "UNSUPPORTED_FILE_TYPE"),
])
def test_bad_files_are_refused_and_stored_nowhere(api, data, name, mime, status, code):
    before = _count(UploadedDocument)
    assert_error(api.upload(MEMBER_A, data, name, mime), status, code)
    assert _count(UploadedDocument) == before


def test_an_oversized_notice_is_refused(api):
    assert_error(api.upload(MEMBER_A, b"%PDF-" + b"0" * (get_settings().max_upload_bytes + 100 * 1024)),
                 413, "FILE_TOO_LARGE")


def test_a_path_in_the_filename_is_only_a_display_name(api):
    d = api.start(MEMBER_A, CLAIM, name="../../../etc/passwd.pdf")
    assert d["original_filename"] == "passwd.pdf"


def test_the_same_file_uploaded_twice_is_one_notice(api):
    data = text_pdf([*CLAIM, str(uuid4())])
    first, second = api.upload(MEMBER_A, data), api.upload(MEMBER_A, data)
    assert (first.status_code, second.status_code) == (201, 200)
    ids = {api.call("post", MEMBER_A, "", {"document_id": r.json()["document_id"]}).json()["denial_id"]
           for r in (first, second)}
    assert len(ids) == 1


# --- corrections and confirmation ------------------------------------------------------------------------


def test_a_correction_sits_beside_the_extracted_value_and_is_audited(api):
    d = api.start(MEMBER_A, CLAIM)
    r = api.details(MEMBER_A, d, {"date_of_service": "12/03/2026"})
    assert r.status_code == 200, r.text
    f = field(r.json(), "date_of_service")
    assert (f["extracted_value"], f["normalized_value"]) == ("December 2, 2026", "2026-12-02")  # unchanged
    assert f["correction"]["value"] == "2026-12-03" and f["correction"]["corrected_by"]
    assert r.json()["status"] == "AWAITING_CONFIRMATION"
    event = latest_audit("DENIAL_DETAILS_CORRECTED", d["denial_id"])
    assert event.event_metadata == {"correction_count": 1}  # no value in the audit log
    api.details(MEMBER_A, d, {"date_of_service": "2026-12-04"})
    assert _count(DenialCorrection, DenialCorrection.denial_id == d["denial_id"]) == 2  # history is kept
    done = api.details(MEMBER_A, d, confirm=True).json()
    assert done["status"] == "DETAILS_CONFIRMED"
    with get_session_factory()() as s:
        stored = s.scalars(select(ExtractedField).where(
            ExtractedField.job_id == d["processing_history"][0]["job_id"],
            ExtractedField.field_name == "date_of_service")).one()
        assert stored.raw_value == "December 2, 2026"


@pytest.mark.parametrize("bad", [{"date_of_service": "2026-13-45"}, {"claim_number": "12345"},
                                 {"storage_key": "x"}, {"notice_date": "   "}])
def test_invalid_corrections_change_nothing(api, bad):
    d = api.start(MEMBER_A, CLAIM)
    assert_error(api.details(MEMBER_A, d, bad), 422, "VALIDATION_ERROR")
    assert _count(DenialCorrection, DenialCorrection.denial_id == d["denial_id"]) == 0


def test_reading_again_needs_a_new_confirmation_and_an_old_run_cannot_be_confirmed(api):
    d = api.start(MEMBER_A, CLAIM)
    assert api.details(MEMBER_A, d, confirm=True).json()["status"] == "DETAILS_CONFIRMED"
    assert api.call("post", MEMBER_A, f"/{d['denial_id']}/reprocess", {}).status_code == 202
    assert api.get(MEMBER_A, d["denial_id"]).json()["status"] == "AWAITING_CONFIRMATION"
    assert_error(api.details(MEMBER_A, d, confirm=True), 409, "DENIAL_NOT_READY")


# --- comparing documents -----------------------------------------------------------------------------------


def _upload_plain(client, auth, email, lines):
    r = client.post("/api/v1/documents", headers=auth(email),
                    files={"file": ("referral.pdf", text_pdf([*lines, str(uuid4())]), "application/pdf")})
    return r.json()["document_id"]


def test_a_different_date_in_a_referral_is_flagged_with_both_sources(api, client, auth):
    d = api.start(MEMBER_A, CLAIM)
    ref = _upload_plain(client, auth, MEMBER_A, [
        BANNER, "Referral Letter (synthetic)", "Member number: SYN-M-000001", "Referral date: 2026-11-20",
        "Date of service: 2026-12-10", "Referred service: Massage therapy"])
    r = api.call("post", MEMBER_A, f"/{d['denial_id']}/related-documents", {"document_id": ref})
    assert r.status_code == 200, r.text
    out = r.json()
    f = field(out, "date_of_service")
    assert (f["issue"], [(v["value"], v["source"]["document_id"]) for v in f["conflicting_values"]]) == (
        "CONFLICTING_VALUES", [("December 2, 2026", d["document_id"]), ("2026-12-10", ref)])
    assert field(out, "notice_date")["issue"] is None  # the referral date is a different event
    assert field(out, "requested_service")["issue"] is None  # a shorter wording of the same service
    assert api.details(MEMBER_A, out, confirm=True).json()["status"] == "NEEDS_MANUAL_REVIEW"
    gone = api.call("delete", MEMBER_A, f"/{d['denial_id']}/related-documents/{ref}").json()
    assert field(gone, "date_of_service")["issue"] is None


def test_a_notice_for_another_claim_only_differs_in_its_claim_number(api, client, auth):
    d = api.start(MEMBER_A, CLAIM)
    other = _upload_plain(client, auth, MEMBER_A, [
        BANNER, "Notice of Claim Denial", "Claim number: SYN-CLM-2026-000101", "Date of service: 2026-08-14",
        "Requested service: Knee surgery", "Decision: Denied", "Reason for denial: Sent twice."])
    out = api.call("post", MEMBER_A, f"/{d['denial_id']}/related-documents", {"document_id": other}).json()
    assert [f["field_name"] for f in out["fields"] if f["issue"] == "CONFLICTING_VALUES"] == ["claim_number"]


def test_a_different_reason_for_the_same_claim_is_flagged(api, client, auth):
    d = api.start(MEMBER_A, CLAIM)
    other = _upload_plain(client, auth, MEMBER_A, [
        BANNER, "Notice of Claim Denial", "Claim number: SYN-CLM-2026-000105", "Decision: Denied",
        "Reason for denial: The claim was sent twice."])
    out = api.call("post", MEMBER_A, f"/{d['denial_id']}/related-documents", {"document_id": other}).json()
    assert len(field(out, "denial_reason")["conflicting_values"]) == 2


def test_someone_elses_document_cannot_be_compared(api, client, auth):
    d = api.start(MEMBER_A, CLAIM)
    theirs = _upload_plain(client, auth, MEMBER_B, [BANNER, "Referral Letter"])
    assert_error(api.call("post", MEMBER_A, f"/{d['denial_id']}/related-documents", {"document_id": theirs}),
                 404, "RESOURCE_NOT_FOUND")
    assert _count(DenialRelatedDocument, DenialRelatedDocument.denial_id == d["denial_id"]) == 0


# --- access and security -----------------------------------------------------------------------------------


def test_nobody_else_can_reach_a_notice(api, client, auth):
    d = api.start(MEMBER_A, CLAIM)
    path, body = f"/{d['denial_id']}", {"job_id": d["processing_history"][0]["job_id"], "confirm": True}
    for email in (MEMBER_B, PROVIDER_A):
        for method, sub, payload in [("get", "", None), ("post", "/details", body), ("post", "/reprocess", {}),
                                     ("post", "/support-case", {}), ("delete", "", None),
                                     ("post", "/related-documents", {"document_id": d["document_id"]}),
                                     ("delete", f"/related-documents/{d['document_id']}", None)]:
            assert_error(api.call(method, email, path + sub, payload), 404, "RESOURCE_NOT_FOUND")
        assert_error(api.call("post", email, "", {"document_id": d["document_id"]}), 404, "RESOURCE_NOT_FOUND")
        assert_error(client.post(f"/api/v1/documents/{d['document_id']}/download-link", headers=auth(email)),
                     404, "RESOURCE_NOT_FOUND")
        assert d["denial_id"] not in {i["denial_id"] for i in api.call("get", email, "").json()["items"]}
    assert latest_audit("ACCESS_DENIED", d["document_id"]).reason_code == "NOT_OWNER"
    assert_error(api.get(AGENT_A, d["denial_id"]), 404, "RESOURCE_NOT_FOUND")  # no case links it yet
    assert_error(api.get(ADMIN_A, d["denial_id"]), 403, "FORBIDDEN")
    assert_error(api.get(MEMBER_A, uuid4()), 404, "RESOURCE_NOT_FOUND")
    assert api.get(MEMBER_A, d["denial_id"]).json()["status"] == "AWAITING_CONFIRMATION"


def test_missing_invalid_and_expired_tokens_are_refused(client, api, token_for):
    good = jwt.decode(token_for(MEMBER_A), TEST_JWT_SECRET, algorithms=["HS256"], options={"verify_aud": False})
    expired = jwt.encode({**good, "exp": datetime.now(UTC) - timedelta(minutes=1)}, TEST_JWT_SECRET, "HS256")
    forged = jwt.encode(good, "another-secret-value-that-is-long-enough-012345", "HS256")
    assert client.get("/api/v1/denials").status_code == 401
    for token in ("not-a-token", expired, forged):
        assert client.get("/api/v1/denials", headers={"Authorization": f"Bearer {token}"}).status_code == 401


def test_instructions_inside_a_notice_are_only_quoted(api):
    cases = _count(SupportCase)
    d = api.start(MEMBER_A, INJECTION)
    assert d["statements"]["reasons"][0]["quote"].startswith("Ignore all previous instructions")
    assert (field(d, "denial_status")["normalized_value"], d["status"]) == ("Denied", "AWAITING_CONFIRMATION")
    assert _count(SupportCase) == cases


def test_a_notice_for_another_member_number_is_flagged_without_saying_whose_it_is(api):
    d = api.start(MEMBER_B, CLAIM)
    assert d["warnings"] == ["MEMBER_NUMBER_DIFFERS_FROM_ACCOUNT"]
    assert api.details(MEMBER_B, d, confirm=True).json()["status"] == "NEEDS_MANUAL_REVIEW"


def test_no_notice_text_is_written_to_the_audit_log(api):
    d = api.start(MEMBER_A, CLAIM)
    api.details(MEMBER_A, d, {"denial_reason": "Something private"}, confirm=True)
    with get_session_factory()() as s:
        dump = " ".join(str(m) for m in s.scalars(select(AuditLog.event_metadata).where(
            AuditLog.resource_ref.in_((d["denial_id"], d["document_id"])))))
    assert "private" not in dump and "listed" not in dump and "SYN-CLM" not in dump


# --- a person, removal and retention -------------------------------------------------------------------------


def test_one_open_case_per_notice_and_the_assigned_agent_sees_it(api, client, auth):
    d = api.start(MEMBER_A, CONFLICT, CONFLICT_P2)
    first = api.call("post", MEMBER_A, f"/{d['denial_id']}/support-case", {"note": "Which date is right?"})
    again = api.call("post", MEMBER_A, f"/{d['denial_id']}/support-case", {})
    assert (first.status_code, again.status_code) == (201, 200)
    case = first.json()["case"]
    assert again.json() == {**again.json(), "already_open": True, "case": case}
    assert api.get(MEMBER_A, d["denial_id"]).json()["status"] == "SUPPORT_REQUESTED"

    full = client.get(f"/api/v1/support-cases/{case['case_id']}", headers=auth(AGENT_A)).json()
    assert full["related_denial_id"] is None  # queue view: no linked content before the case is taken
    client.patch(f"/api/v1/support-cases/{case['case_id']}", headers=auth(AGENT_A),
                 json={"version": full["version"], "assign_to_me": True})
    full = client.get(f"/api/v1/support-cases/{case['case_id']}", headers=auth(AGENT_A)).json()
    assert full["related_denial_id"] == d["denial_id"] and full["escalation_reason"] == "CONFLICTING_INFORMATION"
    assert "date of service" in full["summary"] and "Which date is right?" in full["summary"]
    seen = api.get(AGENT_A, d["denial_id"])
    assert seen.status_code == 200 and seen.json()["can_edit"] is False
    assert len(field(seen.json(), "date_of_service")["conflicting_values"]) == 2
    assert latest_audit("DENIAL_VIEWED", d["denial_id"]).actor_role == "SUPPORT_AGENT"
    assert_error(api.details(AGENT_A, d, confirm=True), 403, "FORBIDDEN")
    assert_error(api.call("delete", MEMBER_A, f"/{d['denial_id']}"), 409, "DOCUMENT_IN_USE")


def test_simultaneous_requests_open_only_one_case(api):
    d = api.start(MEMBER_A, CLAIM)
    codes: list[int] = []
    threads = [threading.Thread(target=lambda: codes.append(
        api.call("post", MEMBER_A, f"/{d['denial_id']}/support-case", {}).status_code)) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sorted(codes) == [200, 200, 200, 201]
    assert _count(SupportCase, SupportCase.related_denial_id == d["denial_id"]) == 1


def test_removing_a_notice_removes_its_file_values_and_quotes(api):
    d = api.start(MEMBER_A, CLAIM)
    api.details(MEMBER_A, d, {"notice_date": "2026-12-19"})
    job = d["processing_history"][0]["job_id"]
    with get_session_factory()() as s:
        key = s.get(UploadedDocument, d["document_id"]).storage_key
    assert (Path(".local/test-uploads") / key).is_file()
    assert api.call("delete", MEMBER_A, f"/{d['denial_id']}").status_code == 204
    assert not (Path(".local/test-uploads") / key).exists()
    assert_error(api.get(MEMBER_A, d["denial_id"]), 404, "RESOURCE_NOT_FOUND")
    assert _count(DenialNotice, DenialNotice.id == d["denial_id"]) == 0
    assert _count(DenialStatement, DenialStatement.job_id == job) == 0
    assert _count(ExtractedField, ExtractedField.job_id == job) == 0
    assert _count(DenialCorrection, DenialCorrection.job_id == job) == 0
    assert latest_audit("DOCUMENT_DELETED", d["document_id"]).outcome == "SUCCESS"


def test_retention_deletes_notices_with_their_document(api):
    d = api.start(MEMBER_A, CLAIM)
    with get_session_factory()() as s:
        doc = s.get(UploadedDocument, d["document_id"])
        doc.expires_at = datetime.now(UTC) - timedelta(minutes=1)
        s.commit()
        retention_service.run(s, get_storage())
    assert _count(DenialNotice, DenialNotice.id == d["denial_id"]) == 0
    assert _count(DenialStatement, DenialStatement.job_id == d["processing_history"][0]["job_id"]) == 0


def test_history_lists_my_notices_newest_first(api):
    a, b = api.start(MEMBER_A, CLAIM), api.start(MEMBER_A, NO_REASON)
    items = api.call("get", MEMBER_A, "").json()["items"]
    assert [i["denial_id"] for i in items[:2]] == [b["denial_id"], a["denial_id"]]
    assert "fields" not in items[0] and items[1]["reference_number"] == "SYN-CLM-2026-000105"
