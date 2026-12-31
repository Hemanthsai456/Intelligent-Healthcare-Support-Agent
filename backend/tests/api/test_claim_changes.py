"""Correcting and cancelling a claim, and a member sending in a bill they paid."""

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, date, datetime, timedelta

import pytest
from sqlalchemy import select

from app.models import Claim
from app.rag.claim_query import parse
from tests.api.test_claim_operations import (  # noqa: F401 - fixtures
    PROCESSOR,
    QUEUE,
    SUBMIT,
    _decide,
    _started,
    payload,
    people,
    submitted,
)
from tests.api.test_prior_authorizations import upload  # noqa: F401 - fixture
from tests.conftest import ADMIN_A, AGENT_A, MEMBER_A, MEMBER_B, PROVIDER_A
from tests.helpers import assert_error, latest_audit

pytestmark = pytest.mark.postgres
OWN = "/api/v1/member/claims"


@pytest.fixture
def bill(payload):  # noqa: F811
    return {"service_date": payload["service_date"], "service_name": "Office visit",
            "care_provider_name": "Dr. Example", "billed_amount": "90.00"}


@pytest.fixture
def sent(client, auth, people, bill):  # noqa: F811
    response = client.post(OWN, headers=auth(people["member"]), json=bill)
    assert response.status_code == 201, response.text
    return response.json()


def _corrected(claim, base, **changes):
    return {"version": claim["version"], "reason": "Typing mistake.",
            **{k: v for k, v in base.items() if k != "member_number"}, **changes}


def _titles(client, headers, number):
    items = client.get("/api/v1/notifications", headers=headers).json()["items"]
    return [n["title"] for n in items if number in n["title"]]


# --- correcting ---

def test_a_correction_keeps_the_old_values_and_stops_an_old_decision(client, auth, people, payload, submitted):  # noqa: F811
    number = submitted["claim_number"]
    started = _started(client, auth, submitted)
    fixed = client.post(f"{SUBMIT}/{number}/correction", headers=auth(PROVIDER_A),
                        json=_corrected(started, payload, billed_amount="120.00", service_name="Specialist visit"))
    assert fixed.status_code == 200, fixed.text
    body = fixed.json()
    assert (body["status"], body["billed_amount"], body["service_name"]) == (
        "UNDER_PROCESSING", "120.00", "Specialist visit")
    changes = [{"field": "service_name", "before": "Office visit", "after": "Specialist visit"},
               {"field": "billed_amount", "before": "150.00", "after": "120.00"}]
    assert body["events"][-1]["event_type"] == "CORRECTED" and body["events"][-1]["changes"] == changes
    # The processor still has the old version open.
    assert_error(_decide(client, auth, started, "PAY", allowed_amount="150.00", member_responsibility="0"),
                 409, "CLAIM_CONFLICT")
    history = client.get(f"/api/v1/claims/{number}/history", headers=auth(people["member"])).json()
    assert history["events"][-1]["changes"] == changes and "Typing mistake" not in str(history)
    assert history["allowed_actions"] == []  # the clinic's claim isn't the member's to change
    assert f"The clinic corrected claim {number}" in _titles(client, auth(PROCESSOR), number)
    assert f"Your clinic corrected claim {number}" in _titles(client, auth(people["member"]), number)
    assert latest_audit("CLAIM_CORRECTED", number).actor_role == "PROVIDER"


def test_a_correction_while_the_insurer_waits_still_needs_the_answer(client, auth, payload, submitted):  # noqa: F811
    waiting = _decide(client, auth, _started(client, auth, submitted), "REQUEST_INFORMATION", reason_code="PI-01",
                      message="Please send the itemized bill.").json()
    fixed = client.post(f"{SUBMIT}/{waiting['claim_number']}/correction", headers=auth(PROVIDER_A),
                        json=_corrected(waiting, payload, billed_amount="140.00")).json()
    assert (fixed["status"], fixed["status_reason_code"]) == ("PENDING_INFORMATION", "PI-01")
    assert fixed["allowed_actions"] == ["PROVIDE_INFORMATION", "CORRECT", "CANCEL"]


def test_corrections_that_make_no_sense_are_refused(client, auth, payload, submitted):  # noqa: F811
    url, headers = f"{SUBMIT}/{submitted['claim_number']}/correction", auth(PROVIDER_A)
    other_day = {**payload, "service_date": (date.fromisoformat(payload["service_date"]) + timedelta(400)).isoformat()}
    for body in (_corrected(submitted, payload),  # nothing changed
                 _corrected(submitted, payload, service_date=(date.today() + timedelta(2)).isoformat()),
                 _corrected(submitted, payload, care_provider_name="Dr. Example"), _corrected(submitted, other_day)):
        assert_error(client.post(url, headers=headers, json=body), 422, "CLAIM_NOT_ACCEPTED")
    assert_error(client.post(url, headers=headers, json=_corrected(submitted, payload, status="PROCESSED_PAID")),
                 422, "FIELD_NOT_ALLOWED")
    assert client.get(f"{SUBMIT}/{submitted['claim_number']}", headers=headers).json()["version"] == 1


def test_a_correction_cannot_turn_a_claim_into_a_duplicate(client, auth, payload, submitted):  # noqa: F811
    second = client.post(SUBMIT, headers=auth(PROVIDER_A), json={**payload, "service_name": "Specialist visit"}).json()
    assert_error(client.post(f"{SUBMIT}/{second['claim_number']}/correction", headers=auth(PROVIDER_A),
                             json=_corrected(second, payload)), 409, "DUPLICATE_CLAIM")
    kept = client.get(f"{SUBMIT}/{second['claim_number']}", headers=auth(PROVIDER_A)).json()
    assert (kept["service_name"], kept["version"]) == ("Specialist visit", 1)


# --- cancelling ---

def test_a_cancelled_claim_is_final_and_makes_room_for_a_new_one(client, auth, people, payload, submitted):  # noqa: F811
    number, headers = submitted["claim_number"], auth(PROVIDER_A)
    done = client.post(f"{SUBMIT}/{number}/cancellation", headers=headers, json={"version": 1})
    assert done.status_code == 200, done.text
    assert (done.json()["status"], done.json()["allowed_actions"]) == ("CANCELLED", [])
    for path, extra in (("cancellation", {}), ("correction", _corrected(done.json(), payload, billed_amount="1.00"))):
        assert_error(client.post(f"{SUBMIT}/{number}/{path}", headers=headers,
                                 json={**extra, "version": done.json()["version"]}), 409, "CLAIM_CONFLICT")
    assert_error(_decide(client, auth, done.json(), "START"), 409, "CLAIM_CONFLICT")
    assert client.get(f"/api/v1/claims/{number}", headers=auth(people["member"])).json()["status"] == "CANCELLED"
    again = client.post(SUBMIT, headers=headers, json=payload)
    assert again.status_code == 201
    seen = client.get(f"{QUEUE}/{again.json()['claim_number']}", headers=auth(PROCESSOR)).json()
    assert next(c for c in seen["checks"] if c["label"].startswith("No other claim"))["passed"] is True


def test_a_decided_claim_can_be_neither_corrected_nor_cancelled(client, auth, payload, submitted):  # noqa: F811
    paid = _decide(client, auth, _started(client, auth, submitted), "PAY", allowed_amount="10.00",
                   member_responsibility="0").json()
    url = f"{SUBMIT}/{paid['claim_number']}"
    assert_error(client.post(f"{url}/cancellation", headers=auth(PROVIDER_A), json={"version": paid["version"]}),
                 409, "CLAIM_CONFLICT")
    assert_error(client.post(f"{url}/correction", headers=auth(PROVIDER_A),
                             json=_corrected(paid, payload, billed_amount="5.00")), 409, "CLAIM_CONFLICT")


def test_cancelling_and_starting_at_once_lets_only_one_through(client, auth, submitted):  # noqa: F811
    provider, processor, url = auth(PROVIDER_A), auth(PROCESSOR), submitted["claim_number"]
    with ThreadPoolExecutor(2) as pool:
        jobs = [pool.submit(client.post, f"{SUBMIT}/{url}/cancellation", headers=provider, json={"version": 1}),
                pool.submit(client.post, f"{QUEUE}/{url}/decision", headers=processor,
                            json={"version": 1, "action": "START"})]
        assert sorted(j.result().status_code for j in jobs) == [200, 409]


# --- a member's own claim ---

def test_a_member_sends_a_bill_answers_and_is_paid(client, auth, people, sent):  # noqa: F811
    number, mine = sent["claim_number"], auth(people["member"])
    assert (sent["status"], sent["filed_by"], sent["allowed_actions"]) == ("RECEIVED", "MEMBER", ["CORRECT", "CANCEL"])
    seen = client.get(f"{QUEUE}/{number}", headers=auth(PROCESSOR)).json()
    assert (seen["provider_name"], seen["filed_by"], seen["member_number"]) == ("Dr. Example", "MEMBER",
                                                                                people["number"])
    asked = _decide(client, auth, _started(client, auth, seen), "REQUEST_INFORMATION", reason_code="PI-01",
                    message="Please send the itemized bill.").json()
    assert f"The insurer needs information from you about claim {number}" in _titles(client, mine, number)
    replied = client.post(f"{OWN}/{number}/information", headers=mine,
                          json={"version": asked["version"], "message": "One visit, ninety dollars."})
    assert replied.status_code == 200, replied.text
    assert replied.json()["events"][-1]["note"] == "One visit, ninety dollars."  # their own words
    assert replied.json()["events"][-1]["actor"] == "MEMBER"
    paid = _decide(client, auth, replied.json(), "PAY", allowed_amount="80.00", member_responsibility="20.00").json()
    assert "issued to member" in paid["status_description"]
    assert client.get(f"/api/v1/claims/{number}/history", headers=mine).json()["amounts"]["plan_paid"] == "60.00"


def test_a_member_corrects_and_cancels_their_own_claim(client, auth, people, bill, sent):  # noqa: F811
    url, mine = f"{OWN}/{sent['claim_number']}", auth(people["member"])
    assert_error(client.post(f"{url}/correction", headers=mine, json=_corrected(
        sent, {k: v for k, v in bill.items() if k != "care_provider_name"}, billed_amount="95.00")),
        422, "CLAIM_NOT_ACCEPTED")
    fixed = client.post(f"{url}/correction", headers=mine,
                        json=_corrected(sent, bill, care_provider_name="Dr. Sample"))
    assert fixed.status_code == 200, fixed.text
    assert client.get(f"/api/v1/claims/{sent['claim_number']}", headers=mine).json()["provider_name"] == "Dr. Sample"
    gone = client.post(f"{url}/cancellation", headers=mine, json={"version": fixed.json()["version"]})
    assert (gone.json()["status"], gone.json()["documents"]) == ("CANCELLED", [])


def test_nobody_else_can_touch_a_members_claim(client, auth, people, payload, bill, sent, submitted):  # noqa: F811
    number = sent["claim_number"]
    for email in (MEMBER_A, MEMBER_B):
        assert_error(client.post(f"{OWN}/{number}/cancellation", headers=auth(email), json={"version": 1}),
                     404, "RESOURCE_NOT_FOUND")
    for email in (PROVIDER_A, AGENT_A, ADMIN_A, PROCESSOR):
        assert_error(client.post(OWN, headers=auth(email), json=bill), 403, "FORBIDDEN")
    # No clinic sees it, and the member can't change what a clinic sent.
    for email in (PROVIDER_A, people["other_provider"]):
        assert_error(client.get(f"{SUBMIT}/{number}", headers=auth(email)), 404, "RESOURCE_NOT_FOUND")
    for path, body in (("cancellation", {"version": 1}), ("correction", _corrected(submitted, bill)),
                       ("information", {"version": 1, "message": "Not my claim to answer."})):
        assert_error(client.post(f"{OWN}/{submitted['claim_number']}/{path}", headers=auth(people["member"]),
                                 json=body), 404, "RESOURCE_NOT_FOUND")
    # The member always comes from the sign-in.
    assert_error(client.post(OWN, headers=auth(people["member"]), json={**bill, "member_number": "SYN-M-000001"}),
                 422, "FIELD_NOT_ALLOWED")


def test_the_insurer_sees_when_a_clinic_sent_the_same_visit(client, auth, people, bill, sent, submitted):  # noqa: F811
    assert_error(client.post(OWN, headers=auth(people["member"]), json={**bill, "care_provider_name": "dr. EXAMPLE"}),
                 409, "DUPLICATE_CLAIM")
    assert client.post(OWN, headers=auth(people["member"]),
                       json={**bill, "care_provider_name": "Dr. Second"}).status_code == 201
    seen = client.get(f"{QUEUE}/{sent['claim_number']}", headers=auth(PROCESSOR)).json()
    check = next(c for c in seen["checks"] if c["label"].startswith("No other claim"))
    assert check["passed"] is False and submitted["claim_number"] in check["detail"]


def test_a_member_sees_their_coverage_and_only_their_own_approvals(client, auth, people, bill, upload):  # noqa: F811
    today = datetime.now(UTC).date()
    numbers = {}
    for member in (people["number"], "SYN-M-000001"):
        asked = client.post("/api/v1/provider/authorizations", headers=auth(PROVIDER_A), json={
            "member_number": member, "service_name": "MRI (outpatient)", "service_date": today.isoformat(),
            "justification": "Six weeks of knee pain.", "document_ids": [upload()]})
        assert asked.status_code == 201, asked.text
        numbers[member], version = asked.json()["auth_number"], 1
        for body in ({"action": "START"}, {"action": "APPROVE", "valid_from": today.isoformat(),
                                           "valid_to": (today + timedelta(30)).isoformat()}):
            done = client.post(f"/api/v1/authorization-reviews/{numbers[member]}/decision", headers=auth(PROCESSOR),
                               json={"version": version, **body})
            assert done.status_code == 200, done.text
            version = done.json()["version"]
    mine = auth(people["member"])
    url = f"/api/v1/member/eligibility?service_date={today.isoformat()}"
    body = client.get(url, headers=mine).json()
    assert body["covered"] is True and body["member_number"] == people["number"]
    assert [a["auth_number"] for a in body["authorizations"]] == [numbers[people["number"]]]
    assert_error(client.get(url, headers=auth(PROVIDER_A)), 403, "FORBIDDEN")
    # The approval counts on the bill, whichever clinic asked for it; someone else's doesn't.
    for number, passed in ((numbers[people["number"]], True), (numbers["SYN-M-000001"], False)):
        claim = client.post(OWN, headers=mine, json={
            **bill, "service_date": today.isoformat(), "service_name": "MRI (outpatient)",
            "care_provider_name": f"Dr. {passed}", "prior_auth_number": number}).json()
        seen = client.get(f"{QUEUE}/{claim['claim_number']}", headers=auth(PROCESSOR)).json()
        assert next(c for c in seen["checks"] if c["label"] == "Prior authorization")["passed"] is passed


def test_a_member_can_appeal_when_their_bill_is_denied(client, auth, people, sent):  # noqa: F811
    seen = client.get(f"{QUEUE}/{sent['claim_number']}", headers=auth(PROCESSOR)).json()
    _decide(client, auth, _started(client, auth, seen), "DENY", reason_code="DN-03", message="No bill was sent.")
    filed = client.post("/api/v1/appeals", headers=auth(people["member"]),
                        json={"claim_number": sent["claim_number"], "reason": "The bill is attached now."})
    assert filed.status_code == 201, filed.text


def test_member_claims_need_a_provider_name_in_the_database_too(db_session, sent):
    claim = db_session.scalars(select(Claim).where(Claim.claim_number == sent["claim_number"])).one()
    assert (claim.provider_organization_id, claim.filed_by, claim.care_provider_name) == (None, "MEMBER", "Dr. Example")


@pytest.mark.parametrize(("question", "found"), [
    ("Which of my claims were cancelled?", True), ("Show my canceled claims", True),
    ("My appointment was cancelled, what now?", False)])
def test_the_assistant_understands_cancelled_claims(question, found):
    result = parse(question)
    assert (result is not None and "CANCELLED" in result.statuses) is found
