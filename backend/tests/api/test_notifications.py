"""Notifications: the right people hear about a change, nobody else does, and only its number is in the text."""

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from sqlalchemy import select, text, update
from sqlalchemy.exc import IntegrityError

from app.documents.storage import get_storage
from app.models import Notification, User
from app.services import retention_service
from tests.api import test_prior_authorizations as prior_auth
from tests.api.test_appeals import REVIEWER, _file, _in_review, _review, denied  # noqa: F401  # shared fixtures
from tests.api.test_claim_operations import (  # noqa: F401
    PROCESSOR,
    SUBMIT,
    _decide,
    _started,
    payload,
    people,
    submitted,
)
from tests.api.test_prior_authorizations import upload  # noqa: F401
from tests.conftest import ADMIN_A, AGENT_A, MEMBER_A, PROVIDER_A, PROVIDER_B
from tests.helpers import assert_error

pytestmark = pytest.mark.postgres

URL, CASES = "/api/v1/notifications", "/api/v1/support-cases"
AGENT_B = "taylor.agent@example.test"


@pytest.fixture
def request_body(people, upload):  # noqa: F811
    return {"member_number": people["number"], "service_name": "MRI (outpatient)",
            "service_date": str(prior_auth.TODAY + timedelta(next(prior_auth._days))),
            "justification": "Back pain for eight weeks.", "document_ids": [upload()]}


@pytest.fixture
def heard(client, auth):
    """Titles about one record that a user was sent, oldest first."""
    def _heard(email, number):
        items = client.get(URL, headers=auth(email)).json()["items"]
        return [n["title"] for n in reversed(items) if number in n["title"]]
    return _heard


def test_a_claim_tells_the_insurer_the_clinic_and_the_member(client, auth, people, submitted, heard):  # noqa: F811
    member, number = people["member"], submitted["claim_number"]
    assert heard(PROCESSOR, number) == heard(REVIEWER, number) == [f"New claim to process: {number}"]
    assert heard(member, number) == [f"Your clinic sent claim {number} to the insurer"]
    assert heard(PROVIDER_A, number) == []  # they did it themselves
    row = _decide(client, auth, _started(client, auth, submitted), "REQUEST_INFORMATION", reason_code="PI-01",
                  message="A private question about the bill.").json()
    client.post(f"{SUBMIT}/{number}/information", headers=auth(PROVIDER_A),
                json={"version": row["version"], "message": "Here it is."})
    assert heard(PROCESSOR, number)[-1] == f"The clinic answered about claim {number}"
    row = client.get(f"/api/v1/claim-processing/{number}", headers=auth(PROCESSOR)).json()
    assert _decide(client, auth, row, "PAY", allowed_amount="100.00", member_responsibility="10.00").status_code == 200
    for email in (PROVIDER_A, PROVIDER_B):
        assert heard(email, number)== [
            f"The insurer started processing claim {number}",
            f"The insurer needs information from you about claim {number}",
            f"Claim {number} was paid"]
    assert heard(member, number)[-1] == f"Claim {number} was paid"
    assert len(heard(PROCESSOR, number)) == 2  # not told about their own decisions
    for email in (MEMBER_A, AGENT_A, ADMIN_A):
        assert heard(email, number) == []
    body = client.get(URL, headers=auth(member)).text
    assert "private question" not in body and "100.00" not in body


def test_a_refused_change_tells_nobody(client, auth, people, submitted, heard):  # noqa: F811
    row = _started(client, auth, submitted)
    before = heard(people["member"], row["claim_number"])
    assert_error(_decide(client, auth, {**row, "version": 1}, "DENY", reason_code="DN-03", message="Too old."),
                 409, "CLAIM_CONFLICT")
    assert heard(people["member"], row["claim_number"]) == before


def test_an_authorization_tells_each_side(client, auth, people, request_body, heard):  # noqa: F811
    row = client.post("/api/v1/provider/authorizations", headers=auth(PROVIDER_A),
                      json={**request_body, "urgency": "URGENT"}).json()
    number = row["auth_number"]
    assert heard(PROCESSOR, number) == [f"Urgent: new prior authorization request {number}"]
    prior_auth._approved(client, auth, row)
    assert heard(PROVIDER_B, number)[-1] == f"Request {number} was approved"
    assert heard(people["member"], number)[-1] == f"Prior authorization {number} was approved"


def test_an_appeal_skips_the_processor_who_denied_it(client, auth, people, denied, heard):  # noqa: F811
    member, number = people["member"], denied["claim_number"]
    row = _file(client, auth, member, denied).json()
    assert heard(REVIEWER, number)[-1] == f"New appeal against the denial of claim {number}"
    assert not any("appeal" in t for t in heard(PROCESSOR, number))
    assert heard(PROVIDER_A, number)[-1] == f"The member appealed the denial of claim {number}"
    row = _in_review(client, auth, row)
    _review(client, auth, row, "REQUEST_INFORMATION", message="Please explain the visit.")
    assert heard(member, number)[-1] == f"The insurer needs information from you about the appeal on claim {number}"
    assert heard(PROVIDER_A, number)[-1] == f"The member appealed the denial of claim {number}"
    row = client.get(f"/api/v1/appeal-reviews/{row['appeal_number']}", headers=auth(REVIEWER)).json()
    client.post(f"/api/v1/appeals/{row['appeal_number']}/information", headers=auth(member),
                json={"version": row["version"], "message": "It was a follow-up."})
    row = client.get(f"/api/v1/appeal-reviews/{row['appeal_number']}", headers=auth(REVIEWER)).json()
    done = _review(client, auth, row, "OVERTURN", message="Covered.", allowed_amount="50.00",
                   member_responsibility="0.00")
    assert done.status_code == 200, done.text
    for email in (member, PROVIDER_A):
        assert heard(email, number)[-1] == f"Appeal decided: claim {number} is now paid"
        assert f"Claim {number} was paid" not in heard(email, number)


def test_a_support_case_tells_the_customer_and_the_agents(client, auth, heard):
    case = client.post(CASES, headers={**auth(MEMBER_A), "Idempotency-Key": str(uuid4())}, json={
        "category": "CLAIM_INQUIRY", "summary": "Please look at my claim with me."}).json()
    number, case_url = case["case_number"], f"{CASES}/{case['case_id']}"

    def change(email, **body):
        nonlocal case
        response = client.patch(case_url, headers=auth(email), json={"version": case["version"], **body})
        assert response.status_code == 200, response.text
        case = response.json()

    assert heard(AGENT_A, number) == heard(AGENT_B, number) == [f"New support case {number}"]
    change(AGENT_A, assign_to_me=True)
    assert heard(MEMBER_A, number) == [f"A support agent took your case {number}"]
    change(AGENT_A, status="IN_PROGRESS")
    change(AGENT_A, note="For staff only.", internal=True)
    assert len(heard(MEMBER_A, number)) == 1  # a staff note stays hidden
    change(AGENT_A, note="I am checking it.")
    assert heard(MEMBER_A, number)[-1] == f"New message on your case {number}"
    change(AGENT_A, status="AWAITING_USER", note="Which visit is it?")
    assert heard(MEMBER_A, number)[-1] == f"We need an answer from you on case {number}"
    change(MEMBER_A, note="The one in May.")
    assert heard(AGENT_A, number)[-1] == f"The customer replied on case {number}"
    change(AGENT_A, status="ESCALATED", note="Needs a specialist.")
    assert heard(ADMIN_A, number) == [f"Case {number} was escalated and needs an agent"]
    assert not any("escalated" in t for t in heard(MEMBER_A, number) + heard(AGENT_B, number))
    agent_b = next(a["id"] for a in client.get("/api/v1/admin/support-agents", headers=auth(ADMIN_A)).json()
                   if "Taylor" in a["display_name"])
    change(ADMIN_A, assigned_to_user_id=agent_b)
    assert heard(AGENT_B, number)[-1] == f"Case {number} was assigned to you"


def test_reading_is_personal(client, auth, people, submitted):  # noqa: F811
    member = people["member"]
    mine = client.get(URL, headers=auth(member)).json()
    [item] = [n for n in mine["items"] if submitted["claim_number"] in n["title"]]
    assert item["read"] is False and item["link"] == f"/claims?open={submitted['claim_number']}"

    def read(email, **body):
        return client.post(f"{URL}/read", headers=auth(email), json=body)

    read(MEMBER_A, notification_ids=[item["notification_id"]])  # someone else's: nothing changes
    assert client.get(URL, headers=auth(member)).json()["unread_count"] == mine["unread_count"]
    after = read(member, notification_ids=[item["notification_id"]]).json()
    assert after["unread_count"] == mine["unread_count"] - 1
    assert read(member, all=True).json()["unread_count"] == 0
    assert read(member).status_code == read(member, all=True, notification_ids=[str(uuid4())]).status_code == 422
    assert client.get(URL).status_code == 401


def test_a_disabled_account_is_not_told(client, auth, db_session, payload):  # noqa: F811
    riley = db_session.scalar(select(User).where(User.email == REVIEWER))
    db_session.execute(update(User).where(User.id == riley.id).values(account_status="DISABLED"))
    db_session.commit()
    try:
        number = client.post(SUBMIT, headers=auth(PROVIDER_A), json=payload).json()["claim_number"]
        assert db_session.scalars(select(Notification).where(
            Notification.user_id == riley.id, Notification.title.contains(number))).all() == []
    finally:
        db_session.execute(update(User).where(User.id == riley.id).values(account_status="ACTIVE"))
        db_session.commit()


def test_old_notifications_are_deleted(db_session, submitted):  # noqa: F811
    ids = list(db_session.scalars(select(Notification.id).where(
        Notification.title.contains(submitted["claim_number"])).order_by(Notification.id)))
    db_session.execute(update(Notification).where(Notification.id == ids[0])
                       .values(created_at=datetime.now(UTC) - timedelta(days=91)))
    db_session.commit()
    assert retention_service.run(db_session, get_storage(), dry_run=True).notifications_deleted == 1
    assert retention_service.run(db_session, get_storage()).notifications_deleted == 1
    left = set(db_session.scalars(select(Notification.id).where(Notification.id.in_(ids))))
    assert left == set(ids[1:])


def test_a_link_can_only_point_inside_the_app(db_session, people):  # noqa: F811
    with pytest.raises(IntegrityError):
        db_session.execute(text("INSERT INTO notifications (user_id, kind, title, link) "
                                "SELECT id, 'CLAIM', 'x', '//evil.example' FROM users LIMIT 1"))
    db_session.rollback()
