"""Prior authorization: provider → insurer → member, the attached documents, and the link to a later claim."""

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select, text, update
from sqlalchemy.exc import DBAPIError

from app.core.config import get_settings
from app.db.session import get_session_factory
from app.models import PriorAuthorization, PriorAuthorizationEvent, UploadedDocument
from app.services import retention_service
from tests.api.test_claim_operations import PROCESSOR, QUEUE, SUBMIT, people  # noqa: F401  # shared fixture
from tests.conftest import ADMIN_A, AGENT_A, MEMBER_A, PROVIDER_A, PROVIDER_B
from tests.doc_helpers import text_pdf
from tests.helpers import assert_error, latest_audit

pytestmark = pytest.mark.postgres

REQUEST, REVIEW, MINE = "/api/v1/provider/authorizations", "/api/v1/authorization-reviews", "/api/v1/my-authorizations"
TODAY = datetime.now(UTC).date()
_days = iter(range(1, 200))


@pytest.fixture
def upload(app, client, auth):
    settings = get_settings().model_copy(update={"document_uploads_per_hour": 1000})
    app.dependency_overrides[get_settings] = lambda: settings

    def _upload(email=PROVIDER_A):
        pdf = text_pdf([f"Synthetic referral letter {uuid.uuid4()}"])
        response = client.post("/api/v1/documents", headers=auth(email),
                               files={"file": ("referral.pdf", pdf, "application/pdf")})
        assert response.status_code == 201, response.text
        return response.json()["document_id"]
    return _upload


@pytest.fixture
def payload(people, upload):  # noqa: F811
    return {"member_number": people["number"], "service_date": (TODAY + timedelta(next(_days))).isoformat(),
            "service_name": "MRI (outpatient)", "justification": "Six weeks of therapy without improvement.",
            "document_ids": [upload()]}


@pytest.fixture
def requested(client, auth, payload):
    response = client.post(REQUEST, headers=auth(PROVIDER_A), json=payload)
    assert response.status_code == 201, response.text
    return response.json()


def _decide(client, auth, row, action, **extra):
    return client.post(f"{REVIEW}/{row['auth_number']}/decision", headers=auth(PROCESSOR),
                       json={"version": row["version"], "action": action, **extra})


def _approved(client, auth, row, start=TODAY, days=300):
    row = _decide(client, auth, row, "START").json()
    response = _decide(client, auth, row, "APPROVE", valid_from=start.isoformat(),
                       valid_to=(start + timedelta(days)).isoformat())
    assert response.status_code == 200, response.text
    return response.json()


def _download(client, auth, email, document_id):
    link = client.post(f"/api/v1/documents/{document_id}/download-link", headers=auth(email), json={})
    return client.get(link.json()["url"]) if link.status_code == 200 else link


def test_request_question_reply_and_approval(client, auth, people, requested, upload):  # noqa: F811
    number = requested["auth_number"]
    assert requested["status"] == "SUBMITTED" and requested["checks"] == []
    assert latest_audit("AUTHORIZATION_REQUESTED", number).event_metadata["document_count"] == 1
    row = _decide(client, auth, requested, "START").json()
    row = _decide(client, auth, row, "REQUEST_INFORMATION", message="Please attach the therapy notes.").json()
    extra = upload()
    row = client.post(f"{REQUEST}/{number}/information", headers=auth(PROVIDER_A), json={
        "version": row["version"], "message": "Private: notes attached.", "document_ids": [extra]}).json()
    assert row["status"] == "IN_REVIEW" and len(row["documents"]) == 2
    done = _decide(client, auth, row, "APPROVE", valid_from=TODAY.isoformat(),
                   valid_to=(TODAY + timedelta(300)).isoformat()).json()
    assert done["status"] == "APPROVED" and done["allowed_actions"] == []

    mine = client.get(MINE, headers=auth(people["member"]))
    item = next(i for i in mine.json()["items"] if i["auth_number"] == number)
    assert item["status"] == "APPROVED" and item["valid_to"] == (TODAY + timedelta(300)).isoformat()
    assert [e["event_type"] for e in item["events"]] == [
        "SUBMITTED", "STARTED", "INFORMATION_REQUESTED", "INFORMATION_PROVIDED", "APPROVED"]
    assert "therapy notes" in mine.text
    assert "Private" not in mine.text and "Six weeks" not in mine.text and "referral.pdf" not in mine.text


def test_attached_documents_open_for_the_insurer_and_the_clinic_only(
        client, auth, people, requested, payload, upload):  # noqa: F811
    attached = payload["document_ids"][0]
    response = _download(client, auth, PROCESSOR, attached)
    assert response.status_code == 200 and response.content.startswith(b"%PDF")
    assert latest_audit("DOCUMENT_DOWNLOADED", attached).actor_role == "CLAIMS_PROCESSOR"
    colleague = _download(client, auth, PROVIDER_B, attached)  # same clinic as the person who attached it
    assert colleague.status_code == 200
    assert client.get(f"/api/v1/documents/{attached}", headers=auth(PROVIDER_B)).status_code == 404  # the file only
    assert_error(_download(client, auth, people["other_provider"], attached), 404, "RESOURCE_NOT_FOUND")
    private = upload()
    assert_error(_download(client, auth, PROVIDER_B, private), 404, "RESOURCE_NOT_FOUND")
    assert_error(_download(client, auth, PROCESSOR, private), 404, "RESOURCE_NOT_FOUND")
    for path in (attached, f"{attached}/text", ""):  # only the original file, only through a link
        assert client.get(f"/api/v1/documents/{path}".rstrip("/"), headers=auth(PROCESSOR)).status_code == 403
    assert_error(_download(client, auth, MEMBER_A, attached), 404, "RESOURCE_NOT_FOUND")


def test_someone_elses_or_missing_document_cannot_be_attached(client, auth, people, payload, upload):  # noqa: F811
    for bad in (upload(people["member"]), str(uuid.uuid4())):
        refused = client.post(REQUEST, headers=auth(PROVIDER_A), json={**payload, "document_ids": [bad]})
        assert_error(refused, 422, "ATTACHMENT_NOT_USABLE")
        claim = {"member_number": people["number"], "service_date": "2026-01-05", "service_name": "X-ray",
                 "billed_amount": "10", "document_ids": [bad]}
        assert_error(client.post(SUBMIT, headers=auth(PROVIDER_A), json=claim), 422, "ATTACHMENT_NOT_USABLE")
    numbers = client.get(REQUEST, headers=auth(PROVIDER_A)).json()["items"]
    assert all(i["service_date"] != payload["service_date"] for i in numbers)  # nothing half-saved
    claims = client.get(SUBMIT, headers=auth(PROVIDER_A)).json()["items"]
    assert all(c["service_date"] != "2026-01-05" for c in claims)


def test_only_the_right_people_see_and_decide(client, auth, people, requested, payload):  # noqa: F811
    number, other = requested["auth_number"], auth(people["other_provider"])
    for email in (MEMBER_A, AGENT_A, ADMIN_A, PROCESSOR):
        assert_error(client.post(REQUEST, headers=auth(email), json=payload), 403, "FORBIDDEN")
    for email in (MEMBER_A, AGENT_A, ADMIN_A, PROVIDER_A):
        assert_error(client.get(REVIEW, headers=auth(email)), 403, "FORBIDDEN")
        assert_error(client.post(f"{REVIEW}/{number}/decision", headers=auth(email),
                                 json={"version": 1, "action": "START"}), 403, "FORBIDDEN")
    assert_error(client.get(f"{REQUEST}/{number}", headers=other), 404, "RESOURCE_NOT_FOUND")
    assert_error(client.post(f"{REQUEST}/{number}/cancel", headers=other, json={"version": 1}),
                 404, "RESOURCE_NOT_FOUND")
    assert number not in client.get(MINE, headers=auth(MEMBER_A)).text


@pytest.mark.parametrize("body", [
    {"action": "APPROVE"},
    {"action": "APPROVE", "valid_from": "2027-05-02", "valid_to": "2027-05-01"},
    {"action": "APPROVE", "valid_from": "2027-01-01", "valid_to": "2028-06-01"},
    {"action": "DENY", "message": "No reason code."},
    {"action": "DENY", "reason_code": "AD-02"},
    {"action": "REQUEST_INFORMATION"},
    {"action": "START", "reason_code": "AD-01"},
])
def test_incomplete_decisions_are_refused(client, auth, requested, body):
    assert_error(client.post(f"{REVIEW}/{requested['auth_number']}/decision", headers=auth(PROCESSOR),
                             json={"version": 1, **body}), 422, "VALIDATION_ERROR")


def test_order_version_and_period_are_enforced(client, auth, requested):
    period = {"valid_from": TODAY.isoformat(), "valid_to": TODAY.isoformat()}
    assert_error(_decide(client, auth, requested, "APPROVE", **period), 409, "AUTHORIZATION_CONFLICT")
    row = _decide(client, auth, requested, "START").json()
    assert_error(_decide(client, auth, requested, "DENY", reason_code="AD-01", message="Old version."),
                 409, "AUTHORIZATION_CONFLICT")
    assert_error(_decide(client, auth, row, "APPROVE", **period), 422, "AUTHORIZATION_NOT_ACCEPTED")
    denied = _decide(client, auth, row, "DENY", reason_code="AD-02", message="No therapy notes.").json()
    assert denied["status"] == "DENIED" and denied["valid_from"] is None
    assert_error(client.post(f"{REQUEST}/{row['auth_number']}/cancel", headers=auth(PROVIDER_A),
                             json={"version": denied["version"]}), 409, "AUTHORIZATION_CONFLICT")


def test_submission_rules_and_cancelling(client, auth, payload):
    headers = auth(PROVIDER_A)
    past = {**payload, "service_date": (TODAY - timedelta(1)).isoformat()}
    assert_error(client.post(REQUEST, headers=headers, json=past), 422, "AUTHORIZATION_NOT_ACCEPTED")
    assert_error(client.post(REQUEST, headers=headers, json={**payload, "document_ids": []}), 422, "VALIDATION_ERROR")
    first = client.post(REQUEST, headers=headers, json=payload).json()
    assert_error(client.post(REQUEST, headers=headers, json=payload), 409, "DUPLICATE_AUTHORIZATION")
    cancelled = client.post(f"{REQUEST}/{first['auth_number']}/cancel", headers=headers, json={"version": 1})
    assert cancelled.json()["status"] == "CANCELLED"
    assert client.post(REQUEST, headers=headers, json=payload).status_code == 201


def test_urgent_requests_come_first(client, auth, payload):
    client.post(REQUEST, headers=auth(PROVIDER_A), json={**payload, "urgency": "URGENT"})
    urgency = [i["urgency"] for i in client.get(f"{REVIEW}?status=SUBMITTED", headers=auth(PROCESSOR)).json()["items"]]
    assert urgency[0] == "URGENT" and urgency == sorted(urgency, reverse=True)


def test_a_claim_is_checked_against_the_approval(client, auth, people, requested, upload):  # noqa: F811
    """The visit has to be in the past for a claim, so the approval's dates are moved back after it is made."""
    row = _approved(client, auth, requested)
    number = row["auth_number"]
    day = TODAY - timedelta(20)
    with get_session_factory()() as s, s.begin():
        s.execute(update(PriorAuthorization).where(PriorAuthorization.auth_number == number)
                  .values(valid_from=day - timedelta(5), valid_to=day + timedelta(5)))
    eligible = client.post("/api/v1/provider/eligibility", headers=auth(PROVIDER_A),
                           json={"member_number": people["number"], "service_date": day.isoformat()}).json()
    assert {"auth_number": number, "service_name": "MRI (outpatient)"} in eligible["authorizations"]
    document = upload()

    def check(auth_number, service="MRI (outpatient)", on=day):
        claim = client.post(SUBMIT, headers=auth(PROVIDER_A), json={
            "member_number": people["number"], "service_date": on.isoformat(), "service_name": service,
            "billed_amount": "900", "prior_auth_number": auth_number, "document_ids": [document]})
        assert claim.status_code == 201, claim.text
        seen = client.get(f"{QUEUE}/{claim.json()['claim_number']}", headers=auth(PROCESSOR)).json()
        assert [d["document_id"] for d in seen["documents"]] == [document]
        return next(c for c in seen["checks"] if c["label"] == "Prior authorization")

    assert check(number)["passed"] is True
    assert "another service" in check(number, service="X-ray")["detail"]
    late = check(number, on=day + timedelta(8))
    assert late["passed"] is False and "not on the service date" in late["detail"]
    unknown = check("SYN-AUTH-2026-0118", on=day + timedelta(9))
    assert unknown["passed"] is False and "not on file" in unknown["detail"]
    assert _download(client, auth, PROCESSOR, document).status_code == 200


def test_attached_documents_are_kept_until_the_decision_is_old(client, auth, db_session, requested, payload):
    document = payload["document_ids"][0]
    protected = select(UploadedDocument.id).where(UploadedDocument.id == uuid.UUID(document))
    now = datetime.now(UTC)
    assert db_session.scalar(protected.where(retention_service.protected(now + timedelta(400))))  # still open
    row = _decide(client, auth, requested, "START").json()
    _decide(client, auth, row, "DENY", reason_code="AD-02", message="No therapy notes.")
    db_session.rollback()
    assert db_session.scalar(protected.where(retention_service.protected(now + timedelta(20))))
    assert not db_session.scalar(protected.where(retention_service.protected(now + timedelta(40))))


def test_history_cannot_be_rewritten(db_session, requested):
    event = db_session.scalars(select(PriorAuthorizationEvent).join(PriorAuthorization).where(
        PriorAuthorization.auth_number == requested["auth_number"])).one()
    with pytest.raises(DBAPIError, match="append-only"):
        db_session.execute(text("UPDATE prior_authorization_events SET note = 'x' WHERE id = :id"), {"id": event.id})
    db_session.rollback()
