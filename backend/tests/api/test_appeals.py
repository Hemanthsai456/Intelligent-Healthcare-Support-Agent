"""Appeals: member or clinic → a claims processor who did not deny the claim → payment or a final denial."""

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError

from app.models import Claim, ClaimAppeal, ClaimAppealEvent, UploadedDocument
from app.services import retention_service
from tests.api.test_claim_operations import (  # noqa: F401  # shared fixtures
    PROCESSOR,
    QUEUE,
    SUBMIT,
    _decide,
    _started,
    payload,
    people,
    submitted,
)
from tests.api.test_prior_authorizations import _download, upload  # noqa: F401
from tests.conftest import ADMIN_A, AGENT_A, MEMBER_A, PROVIDER_A, PROVIDER_B
from tests.helpers import assert_error, latest_audit

pytestmark = pytest.mark.postgres

APPEALS, REVIEWS = "/api/v1/appeals", "/api/v1/appeal-reviews"
REVIEWER = "riley.processor@example.test"
PAYMENT = {"message": "The therapy notes support it.", "allowed_amount": "120.00", "member_responsibility": "20.00"}
REASON = "The visit was covered; see my letter."


@pytest.fixture
def denied(client, auth, submitted):  # noqa: F811
    response = _decide(client, auth, _started(client, auth, submitted), "DENY", reason_code="DN-03",
                       message="The itemized bill never arrived.")
    assert response.status_code == 200, response.text
    return response.json()


def _file(client, auth, email, claim, documents=()):
    return client.post(APPEALS, headers=auth(email), json={
        "claim_number": claim["claim_number"], "reason": REASON, "document_ids": list(documents)})


@pytest.fixture
def appeal(client, auth, people, denied):  # noqa: F811
    response = _file(client, auth, people["member"], denied)
    assert response.status_code == 201, response.text
    return response.json()


def _review(client, auth, row, action, email=REVIEWER, **extra):
    return client.post(f"{REVIEWS}/{row['appeal_number']}/decision", headers=auth(email),
                       json={"version": row["version"], "action": action, **extra})


def _in_review(client, auth, row):
    response = _review(client, auth, row, "START")
    assert response.status_code == 200, response.text
    return response.json()


def _mine(client, auth, email, claim):
    return client.get(APPEALS, params={"claim_number": claim["claim_number"]}, headers=auth(email)).json()["items"]


def test_member_appeal_with_a_question_ends_in_payment(client, auth, people, denied, upload):  # noqa: F811
    member, number = people["member"], denied["claim_number"]
    letter = upload(member)
    filed = _file(client, auth, member, denied, [letter]).json()
    assert filed["status"] == "SUBMITTED" and filed["filed_by"] == "MEMBER" and filed["claim"] is None
    assert filed["denial_description"] == "Requested information was not received."
    assert latest_audit("APPEAL_FILED", filed["appeal_number"]).event_metadata["document_count"] == 1

    row = _in_review(client, auth, filed)
    assert row["claim"]["claim_number"] == number and row["claim"]["checks"]
    assert _download(client, auth, REVIEWER, letter).status_code == 200
    row = _review(client, auth, row, "REQUEST_INFORMATION", message="Please attach the itemized bill.").json()
    row = client.post(f"{APPEALS}/{row['appeal_number']}/information", headers=auth(member), json={
        "version": row["version"], "message": "Here is the bill.", "document_ids": [upload(member)]}).json()
    assert row["status"] == "IN_REVIEW" and len(row["documents"]) == 2
    done = _review(client, auth, row, "OVERTURN", **PAYMENT).json()
    assert done["status"] == "OVERTURNED" and done["allowed_actions"] == []

    history = client.get(f"/api/v1/claims/{number}/history", headers=auth(member)).json()
    assert history["status"] == "PROCESSED_PAID" and history["amounts"]["plan_paid"] == "100.00"
    assert [e["event_type"] for e in history["events"]] == ["SUBMITTED", "STARTED", "DENIED", "APPEAL_OVERTURNED"]
    [mine] = _mine(client, auth, member, denied)
    assert [e["event_type"] for e in mine["events"]] == [
        "SUBMITTED", "STARTED", "INFORMATION_REQUESTED", "INFORMATION_PROVIDED", "OVERTURNED"]


def test_the_person_who_denied_the_claim_cannot_decide_the_appeal(client, auth, denied, appeal):
    seen = client.get(f"{REVIEWS}/{appeal['appeal_number']}", headers=auth(PROCESSOR)).json()
    assert seen["allowed_actions"] == [] and "another claims processor" in seen["notice"]
    assert_error(_review(client, auth, appeal, "START", email=PROCESSOR), 403, "SAME_REVIEWER")
    row = _in_review(client, auth, appeal)
    assert_error(_review(client, auth, row, "OVERTURN", email=PROCESSOR, **PAYMENT), 403, "SAME_REVIEWER")
    assert latest_audit("APPEAL_DECISION_REFUSED", appeal["appeal_number"]).reason_code == "SAME_REVIEWER"
    claim = client.get(f"{QUEUE}/{denied['claim_number']}", headers=auth(PROCESSOR)).json()
    assert claim["status"] == "PROCESSED_DENIED"


def test_upheld_is_final_and_the_claim_stays_denied(client, auth, people, denied, appeal):  # noqa: F811
    row = _in_review(client, auth, appeal)
    done = _review(client, auth, row, "UPHOLD", message="The bill is still missing.").json()
    assert done["status"] == "UPHELD" and done["claim"]["status"] == "PROCESSED_DENIED"
    for email in (people["member"], PROVIDER_A):
        assert_error(_file(client, auth, email, denied), 409, "ALREADY_APPEALED")


def test_member_and_clinic_do_not_see_each_others_words_or_files(client, auth, people, denied, upload):  # noqa: F811
    document = upload(people["member"])
    row = _file(client, auth, people["member"], denied, [document]).json()
    row = _in_review(client, auth, row)
    row = _review(client, auth, row, "REQUEST_INFORMATION", message="Please explain the visit.").json()
    client.post(f"{APPEALS}/{row['appeal_number']}/information", headers=auth(people["member"]),
                json={"version": row["version"], "message": "A private explanation."})
    [seen] = _mine(client, auth, PROVIDER_A, denied)
    assert seen["status"] == "IN_REVIEW" and seen["reason"] is None and seen["documents"] == []
    assert seen["allowed_actions"] == [] and "private" not in str(seen)
    assert_error(_download(client, auth, PROVIDER_A, document), 404, "RESOURCE_NOT_FOUND")
    assert_error(client.post(f"{APPEALS}/{row['appeal_number']}/withdraw", headers=auth(PROVIDER_A),
                             json={"version": 4}), 404, "RESOURCE_NOT_FOUND")


def test_the_clinic_can_appeal_and_a_colleague_can_continue(client, auth, people, denied, upload):  # noqa: F811
    document = upload()
    row = _file(client, auth, PROVIDER_A, denied, [document]).json()
    assert row["filed_by"] == "PROVIDER"
    assert _download(client, auth, PROVIDER_B, document).status_code == 200
    [member_view] = _mine(client, auth, people["member"], denied)
    assert member_view["reason"] is None and member_view["allowed_actions"] == []
    gone = client.post(f"{APPEALS}/{row['appeal_number']}/withdraw", headers=auth(PROVIDER_B), json={"version": 1})
    assert gone.json()["status"] == "WITHDRAWN"
    assert _file(client, auth, people["member"], denied).status_code == 201  # a withdrawn appeal doesn't count


def test_only_the_right_people_file_and_decide(client, auth, people, denied, submitted, appeal):  # noqa: F811
    for email in (AGENT_A, ADMIN_A, PROCESSOR):
        assert_error(_file(client, auth, email, denied), 403, "FORBIDDEN")
    for email in (MEMBER_A, people["other_provider"]):
        assert_error(_file(client, auth, email, denied), 404, "RESOURCE_NOT_FOUND")
        assert _mine(client, auth, email, denied) == []
    for email in (people["member"], PROVIDER_A, AGENT_A, ADMIN_A):
        assert_error(client.get(REVIEWS, headers=auth(email)), 403, "FORBIDDEN")
        assert_error(_review(client, auth, appeal, "START", email=email), 403, "FORBIDDEN")


def test_only_a_denied_claim_can_be_appealed_and_only_once(client, auth, people, submitted):  # noqa: F811
    member = people["member"]
    assert_error(_file(client, auth, member, submitted), 409, "APPEAL_CONFLICT")
    denied = _decide(client, auth, _started(client, auth, submitted), "DENY", reason_code="DN-01",
                     message="Not covered then.").json()
    assert _file(client, auth, member, denied).status_code == 201
    assert_error(_file(client, auth, PROVIDER_A, denied), 409, "ALREADY_APPEALED")


def test_one_visit_is_never_paid_twice(client, auth, people, denied, payload):  # noqa: F811
    first = _file(client, auth, people["member"], denied).json()
    assert_error(client.post(SUBMIT, headers=auth(PROVIDER_A), json=payload), 409, "DUPLICATE_CLAIM")
    client.post(f"{APPEALS}/{first['appeal_number']}/withdraw", headers=auth(people["member"]), json={"version": 1})
    assert client.post(SUBMIT, headers=auth(PROVIDER_A), json=payload).status_code == 201
    assert_error(_file(client, auth, people["member"], denied), 409, "APPEAL_CONFLICT")


@pytest.mark.parametrize("body", [
    {"action": "UPHOLD"},
    {"action": "REQUEST_INFORMATION"},
    {"action": "OVERTURN", "message": "No amounts."},
    {"action": "OVERTURN", "message": "Share too high.", "allowed_amount": "10", "member_responsibility": "11"},
    {"action": "UPHOLD", "message": "With amounts.", "allowed_amount": "10", "member_responsibility": "1"},
])
def test_incomplete_decisions_are_refused(client, auth, appeal, body):
    assert_error(client.post(f"{REVIEWS}/{appeal['appeal_number']}/decision", headers=auth(REVIEWER),
                             json={"version": 1, **body}), 422, "VALIDATION_ERROR")


def test_order_version_and_amount_are_enforced(client, auth, appeal):
    assert_error(_review(client, auth, appeal, "OVERTURN", **PAYMENT), 409, "APPEAL_CONFLICT")
    row = _in_review(client, auth, appeal)
    assert_error(_review(client, auth, appeal, "UPHOLD", message="Old version."), 409, "APPEAL_CONFLICT")
    refused = _review(client, auth, row, "OVERTURN", **{**PAYMENT, "allowed_amount": "999.00"})
    assert_error(refused, 422, "CLAIM_NOT_ACCEPTED")
    after = client.get(f"{REVIEWS}/{appeal['appeal_number']}", headers=auth(REVIEWER)).json()
    assert after["status"] == "IN_REVIEW" and after["claim"]["status"] == "PROCESSED_DENIED"  # nothing half-saved


def test_attached_files_are_kept_while_the_appeal_is_open(client, auth, db_session, people, denied, upload):  # noqa: F811
    document = upload(people["member"])
    row = _file(client, auth, people["member"], denied, [document]).json()
    kept = select(UploadedDocument.id).where(UploadedDocument.id == document)
    now = datetime.now(UTC)
    assert db_session.scalar(kept.where(retention_service.protected(now + timedelta(400))))
    client.post(f"{APPEALS}/{row['appeal_number']}/withdraw", headers=auth(people["member"]), json={"version": 1})
    db_session.rollback()
    assert not db_session.scalar(kept.where(retention_service.protected(now + timedelta(40))))


def test_history_cannot_be_rewritten(db_session, appeal):
    event = db_session.scalars(select(ClaimAppealEvent).join(ClaimAppeal).join(Claim).where(
        ClaimAppeal.appeal_number == appeal["appeal_number"])).one()
    with pytest.raises(DBAPIError, match="append-only"):
        db_session.execute(text("UPDATE claim_appeal_events SET note = 'x' WHERE id = :id"), {"id": event.id})
    db_session.rollback()
