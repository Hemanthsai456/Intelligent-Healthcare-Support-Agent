"""Claims from submission to decision: provider → claims processor → member."""

import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta

import pytest
from sqlalchemy import delete, select, text
from sqlalchemy.exc import DBAPIError

from app.core.security import hash_password
from app.db.session import get_session_factory
from app.models import Claim, ClaimEvent, Member, Organization, Plan, User
from tests.conftest import ADMIN_A, AGENT_A, MEMBER_A, PROVIDER_A, TEST_PASSWORD
from tests.helpers import assert_error, latest_audit

pytestmark = pytest.mark.postgres

PROCESSOR = "morgan.processor@example.test"
SUBMIT, QUEUE = "/api/v1/provider/claims", "/api/v1/claim-processing"


@pytest.fixture(scope="module")
def people(database):
    """A member and a second clinic of this module's own, so the seeded accounts keep exactly their seeded claims."""
    tag = uuid.uuid4().hex[:8]
    with get_session_factory()() as s, s.begin():
        existing = set(s.scalars(select(Claim.id)))
        clinic = Organization(name=f"Other clinic {tag}", org_type="PROVIDER_PRACTICE")
        member_user = User(email=f"m-{tag}@example.test", display_name="Flow Member", role="MEMBER",
                           password_hash=hash_password(TEST_PASSWORD))
        s.add_all([clinic, member_user])
        s.flush()
        s.add(User(email=f"p-{tag}@example.test", display_name="Other Provider", role="PROVIDER",
                   organization_id=clinic.id, password_hash=hash_password(TEST_PASSWORD)))
        number = f"SYN-M-{800000 + int(tag, 16) % 99999:06d}"
        plan = s.scalars(select(Plan).where(Plan.plan_code == "SYN-PLAN-GOLD-01")).one()
        s.add(Member(member_number=number, user_id=member_user.id, plan_id=plan.id, coverage_start=date(2026, 1, 1)))
    yield {"member": f"m-{tag}@example.test", "other_provider": f"p-{tag}@example.test", "number": number}
    with get_session_factory()() as s, s.begin():
        s.execute(delete(Claim).where(Claim.id.not_in(existing)))


_days = iter(range(1, 300))


@pytest.fixture
def payload(people):
    return {"member_number": people["number"], "service_date": (date(2026, 2, 1) + timedelta(next(_days))).isoformat(),
            "service_name": "Office visit", "billed_amount": "150.00"}


@pytest.fixture
def submitted(client, auth, payload):
    response = client.post(SUBMIT, headers=auth(PROVIDER_A), json=payload)
    assert response.status_code == 201, response.text
    return response.json()


def _decide(client, auth, claim, action, **extra):
    return client.post(f"{QUEUE}/{claim['claim_number']}/decision", headers=auth(PROCESSOR),
                       json={"version": claim["version"], "action": action, **extra})


def _started(client, auth, claim):
    response = _decide(client, auth, claim, "START")
    assert response.status_code == 200, response.text
    return response.json()


def test_full_flow_with_an_information_request_ends_in_payment(client, auth, people, submitted):
    number = submitted["claim_number"]
    assert submitted["status"] == "RECEIVED" and submitted["provider_name"].startswith("Maplestone")
    assert latest_audit("CLAIM_SUBMITTED", number).actor_role == "PROVIDER"
    assert number in {c["claim_number"] for c in client.get(f"{QUEUE}?status=RECEIVED",
                                                            headers=auth(PROCESSOR)).json()["items"]}
    claim = _started(client, auth, submitted)
    claim = _decide(client, auth, claim, "REQUEST_INFORMATION", reason_code="PI-01",
                    message="Please send the itemized bill.").json()
    assert claim["status"] == "PENDING_INFORMATION"
    mine = client.get(f"/api/v1/claims/{number}", headers=auth(people["member"])).json()
    assert mine["status"] == "PENDING_INFORMATION" and mine["status_description"] == "Itemized bill requested."

    replied = client.post(f"{SUBMIT}/{number}/information", headers=auth(PROVIDER_A),
                          json={"version": claim["version"], "message": "Private note to the insurer."})
    assert replied.status_code == 200 and replied.json()["status"] == "UNDER_PROCESSING"
    paid = _decide(client, auth, replied.json(), "PAY", allowed_amount="120.00", member_responsibility="20.00")
    assert paid.status_code == 200, paid.text
    assert paid.json()["amounts"] == {"billed": "150.00", "allowed": "120.00", "plan_paid": "100.00",
                                      "member_responsibility": "20.00"}
    assert paid.json()["allowed_actions"] == []

    history = client.get(f"/api/v1/claims/{number}/history", headers=auth(people["member"])).json()
    assert [e["event_type"] for e in history["events"]] == [
        "SUBMITTED", "STARTED", "INFORMATION_REQUESTED", "INFORMATION_PROVIDED", "PAID"]
    assert history["amounts"]["plan_paid"] == "100.00"
    assert "Private note" not in str(history) and "itemized bill" in str(history)
    assert latest_audit("CLAIM_STATUS_CHANGED", number).event_metadata == {
        "from_status": "UNDER_PROCESSING", "to_status": "PROCESSED_PAID"}


def test_denial_reaches_the_member_with_its_reason(client, auth, people, submitted):
    denied = _decide(client, auth, _started(client, auth, submitted), "DENY", reason_code="DN-04",
                     message="This service is not in the plan.")
    assert denied.status_code == 200, denied.text
    mine = client.get(f"/api/v1/claims/{submitted['claim_number']}", headers=auth(people["member"])).json()
    assert (mine["status"], mine["status_reason_code"]) == ("PROCESSED_DENIED", "DN-04")


def test_actions_out_of_order_are_refused(client, auth, submitted):
    pay = {"allowed_amount": "10.00", "member_responsibility": "0"}
    assert_error(_decide(client, auth, submitted, "PAY", **pay), 409, "CLAIM_CONFLICT")
    assert_error(client.post(f"{SUBMIT}/{submitted['claim_number']}/information", headers=auth(PROVIDER_A),
                             json={"version": 1, "message": "Nobody asked for this."}), 409, "CLAIM_CONFLICT")
    done = _decide(client, auth, _started(client, auth, submitted), "PAY", **pay).json()
    assert_error(_decide(client, auth, done, "DENY", reason_code="DN-01", message="Too late now."),
                 409, "CLAIM_CONFLICT")


def test_old_version_is_refused(client, auth, submitted):
    _started(client, auth, submitted)
    assert_error(_decide(client, auth, submitted, "DENY", reason_code="DN-01", message="Not active."),
                 409, "CLAIM_CONFLICT")


@pytest.mark.parametrize("body", [
    {"action": "PAY"},
    {"action": "PAY", "allowed_amount": "10", "member_responsibility": "11"},
    {"action": "PAY", "allowed_amount": "-1", "member_responsibility": "0"},
    {"action": "DENY"},
    {"action": "DENY", "reason_code": "PI-01", "message": "Wrong kind of code."},
    {"action": "DENY", "reason_code": "DN-01"},
    {"action": "REQUEST_INFORMATION", "message": "No code given."},
    {"action": "START", "allowed_amount": "5"},
    {"action": "APPROVE"},
])
def test_incomplete_decisions_are_refused(client, auth, submitted, body):
    assert_error(client.post(f"{QUEUE}/{submitted['claim_number']}/decision", headers=auth(PROCESSOR),
                             json={"version": 1, **body}), 422, "VALIDATION_ERROR")


def test_payment_above_the_bill_is_refused(client, auth, submitted):
    claim = _started(client, auth, submitted)
    assert_error(_decide(client, auth, claim, "PAY", allowed_amount="150.01", member_responsibility="0"),
                 422, "CLAIM_NOT_ACCEPTED")


def test_only_the_right_roles_can_submit_and_decide(client, auth, people, payload, submitted):
    number = submitted["claim_number"]
    for email in (MEMBER_A, AGENT_A, ADMIN_A, PROCESSOR):
        assert_error(client.post(SUBMIT, headers=auth(email), json=payload), 403, "FORBIDDEN")
        assert_error(client.get(SUBMIT, headers=auth(email)), 403, "FORBIDDEN")
    for email in (MEMBER_A, AGENT_A, ADMIN_A, PROVIDER_A):
        assert_error(client.get(QUEUE, headers=auth(email)), 403, "FORBIDDEN")
        assert_error(client.post(f"{QUEUE}/{number}/decision", headers=auth(email),
                                 json={"version": 1, "action": "START"}), 403, "FORBIDDEN")
    for path in ("/api/v1/claims", "/api/v1/chat/sessions", "/api/v1/documents", "/api/v1/support-cases"):
        assert client.get(path, headers=auth(PROCESSOR)).status_code == 403, path
    assert client.get(SUBMIT).status_code == 401


def test_another_clinic_and_another_member_see_nothing(client, auth, people, submitted):
    number = submitted["claim_number"]
    other = auth(people["other_provider"])
    assert client.get(SUBMIT, headers=other).json()["items"] == []
    assert_error(client.get(f"{SUBMIT}/{number}", headers=other), 404, "RESOURCE_NOT_FOUND")
    assert_error(client.post(f"{SUBMIT}/{number}/information", headers=other,
                             json={"version": 1, "message": "Not my claim."}), 404, "RESOURCE_NOT_FOUND")
    assert_error(client.get(f"/api/v1/claims/{number}/history", headers=auth(MEMBER_A)), 404, "RESOURCE_NOT_FOUND")


def test_eligibility_reports_coverage_and_services(client, auth, people):
    def check(day, number=people["number"]):
        return client.post("/api/v1/provider/eligibility", headers=auth(PROVIDER_A),
                           json={"member_number": number, "service_date": day})

    body = check("2026-06-01").json()
    assert body["covered"] is True and body["plan_code"] == "SYN-PLAN-GOLD-01"
    assert next(s for s in body["services"] if s["service_name"].startswith("MRI"))["prior_auth_required"] is True
    assert "Flow Member" not in str(body)
    assert check("2025-06-01").json()["covered"] is False
    assert_error(check("2026-06-01", "SYN-M-999999"), 404, "RESOURCE_NOT_FOUND")


def test_submission_rules(client, auth, people, payload):
    headers = auth(PROVIDER_A)
    future = {**payload, "service_date": (date.today() + timedelta(3)).isoformat()}
    assert_error(client.post(SUBMIT, headers=headers, json=future), 422, "CLAIM_NOT_ACCEPTED")
    assert_error(client.post(SUBMIT, headers=headers, json={**payload, "billed_amount": "0"}), 422, "VALIDATION_ERROR")
    assert_error(client.post(SUBMIT, headers=headers, json={**payload, "status": "PROCESSED_PAID"}),
                 422, "FIELD_NOT_ALLOWED")
    assert client.post(SUBMIT, headers=headers, json=payload).status_code == 201
    assert_error(client.post(SUBMIT, headers=headers, json={**payload, "service_name": "office VISIT"}),
                 409, "DUPLICATE_CLAIM")


def test_two_submissions_at_once_create_one_claim(client, auth, payload):
    headers = auth(PROVIDER_A)
    with ThreadPoolExecutor(2) as pool:
        codes = list(pool.map(lambda _: client.post(SUBMIT, headers=headers, json=payload).status_code, range(2)))
    assert sorted(codes) == [201, 409]


def test_checks_are_facts_for_the_processor_only(client, auth, payload):
    mri = client.post(SUBMIT, headers=auth(PROVIDER_A), json={**payload, "service_name": "MRI (outpatient)"}).json()
    assert mri["checks"] == []
    seen = client.get(f"{QUEUE}/{mri['claim_number']}", headers=auth(PROCESSOR)).json()
    results = {c["label"]: c["passed"] for c in seen["checks"]}
    assert results == {"Coverage on the service date": True, "Service in the plan benefits": True,
                       "Prior authorization": False, "No other claim for the same service and date": True}
    assert seen["status"] == "RECEIVED"  # a failed check changes nothing by itself


def test_history_cannot_be_rewritten(db_session, submitted):
    event = db_session.scalars(select(ClaimEvent).join(Claim).where(
        Claim.claim_number == submitted["claim_number"])).first()
    with pytest.raises(DBAPIError, match="append-only"):
        db_session.execute(text("UPDATE claim_events SET note = 'x' WHERE id = :id"), {"id": event.id})
    db_session.rollback()


def test_a_visit_today_is_covered(client, auth, people):
    """The demo plans once ended with 2026, which quietly stopped new members and new claims."""
    body = client.post("/api/v1/provider/eligibility", headers=auth(PROVIDER_A),
                       json={"member_number": people["number"], "service_date": date.today().isoformat()}).json()
    assert (body["covered"], body["reason"]) == (True, None)
