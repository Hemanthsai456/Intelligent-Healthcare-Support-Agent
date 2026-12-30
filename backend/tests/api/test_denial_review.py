"""Human review of denial notices end to end (Phase 6): queue, assignment, findings, requests, explanations, the
conditions for "resolved", escalation, and who may see what."""

import threading
from uuid import uuid4

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError

from app.db.session import get_session_factory
from app.models import AuditLog, DenialReviewEntry, ExtractedField
from app.services import retention_service
from scripts.build_denial_samples import CLAIM, CONFLICT, CONFLICT_P2, NO_REASON
from tests.api.test_denials import api, field  # noqa: F401 - the shared fixture
from tests.conftest import ADMIN_A, AGENT_A, MEMBER_A, MEMBER_B, PROVIDER_A
from tests.helpers import assert_error, latest_audit

AGENT_B = "taylor.agent@example.test"
pytestmark = pytest.mark.postgres
GOOD = "The notice says the service isn't in the plan's list of benefits. You can ask the plan for a written review."


@pytest.fixture
def review(api, client, auth):  # noqa: F811
    class Review:
        def case(self, email, case_id):
            return client.get(f"/api/v1/support-cases/{case_id}", headers=auth(email))

        def patch(self, email, case_id, expect=200, version=None, **body):
            version = version or self.case(email, case_id).json().get("version", 1)
            r = client.patch(f"/api/v1/support-cases/{case_id}", headers=auth(email), json={"version": version, **body})
            assert r.status_code == expect, r.text
            return r

        def queue(self, email, scope, **params):
            return client.get("/api/v1/denial-reviews", params={"scope": scope, "limit": 50, **params},
                              headers=auth(email))

        def row(self, email, scope, denial_id):
            r = self.queue(email, scope)
            assert r.status_code == 200, r.text
            return next((i for i in r.json()["items"] if i["denial_id"] == denial_id), None)

        def asked(self, *pages, email=MEMBER_A, **body):
            """A notice whose owner asked for a person: (notice, case id)."""
            d = api.start(email, *(pages or (CLAIM,)))
            r = api.call("post", email, f"/{d['denial_id']}/support-case", body)
            return d, r.json()["case"]["case_id"]

        def started(self, *pages, agent=AGENT_A, **kw):
            d, case_id = self.asked(*pages, **kw)
            self.patch(agent, case_id, assign_to_me=True)
            self.patch(agent, case_id, status="IN_PROGRESS")
            return d, case_id

        def get(self, email, d):
            return api.call("get", email, f"/{d['denial_id']}/review")

        def post(self, email, d, part, expect=201, **body):
            seen = self.get(email, d)
            given = {"case_version": seen.json().get("case_version") or 1}
            if part != "information-request":
                given["job_id"] = d["processing_history"][0]["job_id"]
            r = api.call("post", email, f"/{d['denial_id']}/review/{part}", {**given, **body})
            assert r.status_code == expect, r.text
            return r

        def field(self, d, name, kind, expect=201, email=AGENT_A, **body):
            return self.post(email, d, "fields", expect, field_name=name, kind=kind, **body)

    return Review()


# --- the queue ----------------------------------------------------------------------------------------------


def test_the_queue_shows_what_is_needed_to_pick_up_a_case_and_nothing_more(review):
    d, case_id = review.asked(CONFLICT, CONFLICT_P2, reason="CUSTOMER_DISPUTES_REASON")
    row = review.row(AGENT_A, "queue", d["denial_id"])
    assert row["case_status"] == "OPEN" and row["content_withheld"] and row["assigned_to"] is None
    assert row["original_reason"] is None and row["appeal_deadline"] is None
    assert row["member_reference"].endswith("001") and "SYN-M" not in row["member_reference"]
    assert set(row["triggers"]) == {"FIELDS_CONFLICT", "CUSTOMER_DISPUTES"}
    assert row["extraction_status"] == "CONFLICTING_VALUES"  # how it was read, not "support requested"

    review.patch(AGENT_A, case_id, assign_to_me=True)
    assert review.row(AGENT_A, "queue", d["denial_id"]) is None
    mine = review.row(AGENT_A, "assigned", d["denial_id"])
    assert mine["original_reason"] == "Prior authorization was not obtained before the service."
    assert mine["member_reference"] == "SYN-M-000001" and not mine["content_withheld"] and mine["assigned_to"]
    assert review.row(AGENT_B, "assigned", d["denial_id"]) is None
    seen_by_admin = review.row(ADMIN_A, "all", d["denial_id"])
    assert seen_by_admin["content_withheld"] and seen_by_admin["original_reason"] is None


def test_each_role_gets_only_its_own_queues(review, client):
    for email, scope in ((MEMBER_A, "assigned"), (PROVIDER_A, "queue"), (MEMBER_A, "all")):
        assert_error(review.queue(email, scope), 403, "FORBIDDEN")
    assert review.queue(AGENT_A, "all").status_code in (403, 422)
    assert review.queue(ADMIN_A, "assigned").status_code in (403, 422)
    assert client.get("/api/v1/denial-reviews?scope=queue").status_code == 401


def test_the_queue_says_how_the_reading_went(review):
    no_reason = [line.replace("2026-13-45", "2026-12-18") for line in NO_REASON]
    for page, expected in ((CLAIM, "COMPLETE"), (NO_REASON, "PARTLY_READ"), (no_reason, "DETAILS_MISSING")):
        d, _ = review.asked(page)  # the sample's own date is impossible, so it was found but not usable
        assert review.row(AGENT_A, "queue", d["denial_id"])["extraction_status"] == expected


@pytest.mark.parametrize(("pages", "reason", "expected"), [
    ((NO_REASON,), "PERSON_REQUESTED", {"REASON_UNCLEAR", "PERSON_REQUESTED"}),
    ((CLAIM,), "DECISION_REQUESTED", {"DECISION_REQUESTED"}),
    ((CLAIM,), "DOCUMENT_UNREADABLE", {"EXTRACTION_UNRELIABLE"}),
    ((CLAIM,), "POLICY_NOT_IDENTIFIED", {"POLICY_NOT_FOUND"})])
def test_why_a_person_is_needed_is_named(review, pages, reason, expected):
    d, _ = review.asked(*pages, reason=reason)
    assert expected <= set(review.row(AGENT_A, "queue", d["denial_id"])["triggers"])


# --- who may review -----------------------------------------------------------------------------------------


def test_only_the_assigned_agent_can_review_and_only_while_it_is_in_progress(review, api):  # noqa: F811
    d, case_id = review.asked()
    bodies = {"fields": {"field_name": "notice_date", "kind": "FIELD_CONFIRMED"},
              "explanation": {"text": GOOD},
              "information-request": {"items": [{"kind": "DOCUMENT", "description": "The referral letter"}]}}
    for part, body in bodies.items():
        review.post(AGENT_A, d, part, 404, **body)  # not assigned yet
        for other in (MEMBER_A, MEMBER_B, PROVIDER_A, ADMIN_A):
            review.post(other, d, part, 403, **body)
    review.patch(AGENT_A, case_id, assign_to_me=True)
    for part, body in bodies.items():
        assert_error(review.post(AGENT_A, d, part, 409, **body), 409, "REVIEW_NOT_OPEN")  # taken, not started
        review.post(AGENT_B, d, part, 404, **body)
    assert latest_audit("ACCESS_DENIED").actor_role == "SUPPORT_AGENT"
    for stranger in (MEMBER_B, PROVIDER_A, AGENT_B):
        assert_error(review.get(stranger, d), 404, "RESOURCE_NOT_FOUND")
    assert review.get(ADMIN_A, d).status_code == 403
    assert _entries(d) == []


def test_an_agent_cannot_assign_a_case_to_someone_else_or_take_an_assigned_one(review, client, auth):
    d, case_id = review.asked()
    other = client.get("/api/v1/auth/me", headers=auth(AGENT_B)).json()["id"]
    assert_error(review.patch(AGENT_A, case_id, 403, assigned_to_user_id=other), 403, "FORBIDDEN")
    review.patch(AGENT_A, case_id, assign_to_me=True)
    review.patch(AGENT_B, case_id, 404, assign_to_me=True)
    assert latest_audit("SUPPORT_CASE_ASSIGNED").outcome == "SUCCESS"


# --- findings -----------------------------------------------------------------------------------------------


def _entries(d):
    with get_session_factory()() as s:
        return s.scalars(select(DenialReviewEntry).where(DenialReviewEntry.denial_id == d["denial_id"])).all()


def test_a_correction_is_stored_beside_the_original_with_its_evidence(review, api):  # noqa: F811
    d, _ = review.started(CONFLICT, CONFLICT_P2)
    job = d["processing_history"][0]["job_id"]
    with get_session_factory()() as s:
        before = {f.field_name: (f.raw_value, f.normalized_value) for f in s.scalars(
            select(ExtractedField).where(ExtractedField.job_id == job))}
    r = review.field(d, "date_of_service", "FIELD_CORRECTED", value="2026-12-12", source_page=2,
                     reason="Page 2 is the corrected notice.", source_quote="Date of service: 2026-12-12").json()
    f = r["findings"][0]
    assert (f["reviewed_value"], f["source_page"], f["evidence_check"]) == ("2026-12-12", 2, "FOUND_ON_PAGE")
    assert f["original_value"] == "2026-12-10 | 2026-12-12" and f["reviewed_by"] and f["reviewed_at"]
    with get_session_factory()() as s:
        after = {f.field_name: (f.raw_value, f.normalized_value) for f in s.scalars(
            select(ExtractedField).where(ExtractedField.job_id == job))}
    assert after == before
    shown = api.get(MEMBER_A, d["denial_id"]).json()
    assert len(field(shown, "date_of_service")["conflicting_values"]) == 2  # the notice still shows both
    assert field(shown, "date_of_service")["correction"] is None
    event = latest_audit("DENIAL_FIELD_REVIEWED", d["denial_id"])
    assert event.event_metadata == {"decision": "FIELD_CORRECTED", "field_name": "date_of_service",
                                    "evidence_check": "FOUND_ON_PAGE"}  # never the values
    assert review.get(MEMBER_A, d).json()["findings"][0]["reviewed_value"] == "2026-12-12"  # the owner sees it


def test_a_date_can_be_corrected_from_its_written_form(review):
    d, _ = review.started()
    review.field(d, "date_of_service", "FIELD_CORRECTED", value="2026-12-02", source_page=1,
                 reason="Read again.", source_quote="Date of service: December 2, 2026")
    review.field(d, "date_of_service", "FIELD_CORRECTED", 422, value="2026-12-03", source_page=1,
                 reason="Typed wrongly.", source_quote="Date of service: December 2, 2026")


@pytest.mark.parametrize(("name", "body"), [
    ("claim_number", {"value": "SYN-CLM-2026-000999", "source_quote": "Claim number: SYN-CLM-2026-000999"}),
    ("claim_number", {"value": "SYN-CLM-2026-000999", "source_quote": "Claim number: SYN-CLM-2026-000105"}),
    ("claim_number", {"value": "not a number", "source_quote": "not a number"}),
    ("requested_service", {"value": "Massage therapy session", "source_page": 9,
                           "source_quote": "Requested service: Massage therapy session"}),
    ("member_role", {"value": "ADMIN", "source_quote": "ADMIN"}),
    # The insurer's decision and reason can't be rewritten: only words printed in the notice are accepted.
    ("denial_status", {"value": "Approved", "source_quote": "Decision: Approved"}),
    ("denial_status", {"value": "Approved", "source_quote": "Decision: Denied"}),
    ("denial_reason", {"value": "The claim was paid.", "source_quote": "The claim was paid."})])
def test_a_correction_needs_words_that_are_really_in_the_notice(review, name, body):
    d, _ = review.started()
    review.field(d, name, "FIELD_CORRECTED", 422, reason="Trying to change it.", **{"source_page": 1, **body})
    assert _entries(d) == []


@pytest.mark.parametrize("body", [
    {"kind": "FIELD_CORRECTED", "value": "2026-12-18"}, {"kind": "FIELD_CONFIRMED", "value": "2026-12-18"},
    {"kind": "FIELD_NOT_IN_NOTICE"}, {"kind": "APPROVED"}, {"kind": "FIELD_CONFIRMED", "reviewer_user_id": "x"}])
def test_incomplete_or_foreign_findings_are_refused(review, body):
    d, _ = review.started()
    review.post(AGENT_A, d, "fields", 422, field_name="notice_date", **body)


def test_review_entries_cannot_be_changed_in_the_database(review):
    d, _ = review.started()
    review.field(d, "notice_date", "FIELD_CONFIRMED")
    with get_session_factory()() as s, pytest.raises(DBAPIError, match="append-only"):
        s.execute(text("UPDATE denial_review_entries SET kind = 'FIELD_NOT_IN_NOTICE'"))


def test_a_stale_page_cannot_overwrite_newer_work(review, api):  # noqa: F811
    d, _ = review.started()
    version = review.get(AGENT_A, d).json()["case_version"]
    body = {"case_version": version, "job_id": d["processing_history"][0]["job_id"], "field_name": "notice_date",
            "kind": "FIELD_CONFIRMED"}
    codes: list[int] = []
    threads = [threading.Thread(target=lambda: codes.append(
        api.call("post", AGENT_A, f"/{d['denial_id']}/review/fields", body).status_code)) for _ in range(3)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sorted(codes) == [201, 409, 409] and len(_entries(d)) == 1
    review.field(d, "notice_date", "FIELD_CONFIRMED", 409, job_id=str(uuid4()))  # another reading of the document


# --- information, explanation, resolution --------------------------------------------------------------------


def test_requested_information_goes_to_the_customer_and_their_answer_comes_back(review):
    d, case_id = review.started()
    items = [{"kind": "DOCUMENT", "description": "The referral letter"},
             {"kind": "INFORMATION", "description": "The date of the visit"}]
    r = review.post(AGENT_A, d, "information-request", items=items, note="A photo is fine.").json()
    assert r["case"]["status"] == "AWAITING_USER" and not r["can_review"]
    assert review.get(MEMBER_A, d).json()["information_requests"][0]["items"] == items
    assert "The referral letter" in review.case(MEMBER_A, case_id).json()["events"][-1]["note"]
    assert latest_audit("DENIAL_INFORMATION_REQUESTED", d["denial_id"]).event_metadata == {"requested_count": 2}
    review.patch(MEMBER_A, case_id, note="The visit was on December 2.")
    assert review.get(AGENT_A, d).json()["can_review"]


@pytest.mark.parametrize("words", [
    "Don't worry, your appeal will be approved.", "The denial is wrong and the plan made an error.",
    "The insurer must pay for this session.", "You should stop taking the medicine for now.",
    "This treatment is medically necessary for you.", "మీరు తప్పకుండా గెలుస్తారు, చింతించకండి."])
def test_a_person_may_not_promise_decide_or_advise_either(review, words):
    d, _ = review.started()
    assert_error(review.post(AGENT_A, d, "explanation", 422, text=words), 422, "EXPLANATION_NOT_ALLOWED")
    assert _entries(d) == [] and latest_audit("DENIAL_EXPLANATION_REFUSED", d["denial_id"])


def test_a_value_no_source_has_must_be_confirmed(review):
    d, _ = review.started()
    words = GOOD + " Send it before 2027-05-01."
    error = assert_error(review.post(AGENT_A, d, "explanation", 422, text=words), 422, "VALUES_NOT_IN_SOURCES")
    assert error["details"][0]["issue"] == "2027-05-01"
    r = review.post(AGENT_A, d, "explanation", text=words, values_confirmed=True).json()
    assert r["explanations"][0]["value_check"] == "VALUES_CONFIRMED_BY_REVIEWER"
    r = review.post(AGENT_A, d, "explanation", text=GOOD + " The claim is SYN-CLM-2026-000105.").json()
    assert r["explanations"][0]["value_check"] == "VALUES_IN_SOURCES" and len(r["explanations"]) == 2


def test_a_case_is_resolved_only_after_the_review_is_complete(review, api):  # noqa: F811
    d, case_id = review.started(CONFLICT, CONFLICT_P2)
    version = review.case(AGENT_A, case_id).json()["version"]
    error = assert_error(review.patch(AGENT_A, case_id, 409, status="RESOLVED", resolution_note="Done."), 409,
                         "REVIEW_INCOMPLETE")
    assert {x["field"] for x in error["details"]} == {"claim_number", "date_of_service", "explanation"}
    assert review.case(AGENT_A, case_id).json()["version"] == version
    review.field(d, "claim_number", "FIELD_CONFIRMED", 422)  # two values: say what was found
    review.field(d, "claim_number", "FIELD_CONFIRMED", reason="The notice prints two claim numbers.")
    review.field(d, "date_of_service", "FIELD_CONFIRMED", reason="Two visits.")
    r = review.post(AGENT_A, d, "explanation", text="The notice names two visits. Ask the plan which one it means.")
    assert r.json()["open_points"] == []
    done = review.patch(AGENT_A, case_id, status="RESOLVED", resolution_note="Explained to the member.").json()
    assert done["status"] == "RESOLVED"
    seen = review.get(MEMBER_A, d).json()
    assert seen["explanations"][0]["written_by"] and seen["explanations"][0]["is_current"]
    assert seen["open_points"] == [] and seen["triggers"] == [] and seen["case_version"] is None

    review.patch(AGENT_A, case_id, status="CLOSED")
    for response in (api.get(AGENT_A, d["denial_id"]), review.get(AGENT_A, d)):  # the work is over, so is the access
        assert_error(response, 404, "RESOURCE_NOT_FOUND")
    assert review.get(MEMBER_A, d).json()["explanations"]


# --- escalation -------------------------------------------------------------------------------------------------


def test_escalating_hands_the_case_to_an_administrator_and_ends_the_access(review, api, client, auth):  # noqa: F811
    d, case_id = review.started()
    assert_error(review.patch(AGENT_A, case_id, 422, status="ESCALATED"), 422, "VALIDATION_ERROR")
    review.patch(AGENT_A, case_id, note="Staff only: odd stamp on page 1.", internal=True)
    review.patch(AGENT_A, case_id, status="ESCALATED", note="Needs someone who knows this plan.")
    assert latest_audit("SUPPORT_CASE_ESCALATED").actor_role == "SUPPORT_AGENT"
    assert_error(api.get(AGENT_A, d["denial_id"]), 404, "RESOURCE_NOT_FOUND")
    assert review.row(AGENT_B, "queue", d["denial_id"]) is None  # not up for grabs
    review.patch(AGENT_B, case_id, 404, assign_to_me=True)

    own = review.case(MEMBER_A, case_id).json()
    assert own["status"] == "ESCALATED"
    assert "odd stamp" not in str(own) and "knows this plan" not in str(own)
    admin = review.case(ADMIN_A, case_id).json()
    assert "Needs someone who knows this plan." in str(admin) and "odd stamp" not in str(admin)
    assert api.get(ADMIN_A, d["denial_id"]).status_code == 403

    agent_b = client.get("/api/v1/auth/me", headers=auth(AGENT_B)).json()["id"]
    review.patch(ADMIN_A, case_id, assigned_to_user_id=agent_b, reason="Second reviewer.")
    assert review.get(AGENT_B, d).status_code == 200


def test_the_customer_cannot_escalate_or_write_staff_notes(review):
    d, case_id = review.asked()
    review.patch(MEMBER_A, case_id, 403, status="ESCALATED", note="Please hurry.")
    review.patch(MEMBER_A, case_id, 403, note="hidden", internal=True)


def test_what_was_written_about_a_notice_goes_with_it_but_the_audit_trail_stays(review, api):  # noqa: F811
    d, _ = review.started()
    review.field(d, "notice_date", "FIELD_CONFIRMED")
    review.post(AGENT_A, d, "explanation", text=GOOD)
    assert_error(api.call("delete", MEMBER_A, f"/{d['denial_id']}"), 409, "DOCUMENT_IN_USE")  # a case relies on it
    with get_session_factory()() as s:
        retention_service.purge_denials(s, [d["document_id"]])  # what retention runs after the case is over
        s.commit()
    assert _entries(d) == []
    with get_session_factory()() as s:
        actions = set(s.scalars(select(AuditLog.action).where(AuditLog.resource_ref == d["denial_id"])))
    assert {"DENIAL_FIELD_REVIEWED", "DENIAL_EXPLANATION_REVIEWED"} <= actions
