"""IHSA 2.0 Phase 9: source-linked handoff summaries and similar-case suggestions for staff (PostgreSQL)."""

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from sqlalchemy import func, select, update

from app.core.config import get_settings
from app.models import (
    Claim,
    ConversationMessage,
    ConversationSession,
    DocumentProcessingJob,
    SupportCase,
    SupportCaseEvent,
    UploadedDocument,
    User,
)
from tests.conftest import ADMIN_A, AGENT_A, MEMBER_A, MEMBER_B, PROVIDER_A
from tests.helpers import latest_audit

pytestmark = pytest.mark.postgres
AGENT_B = "taylor.agent@example.test"
FLAGSHIP = "Why is my request still pending, and what information is missing?"


@pytest.fixture
def staff(client, app, auth, knowledge, db_session):
    overrides = {"rag_min_relevance": 0.2, "chat_rate_limit_per_minute": 600, "document_uploads_per_hour": 1000,
                 "document_analyses_per_hour": 1000}
    app.dependency_overrides[get_settings] = lambda: get_settings().model_copy(update=overrides)
    sessions: list[str] = []

    class Staff:
        def chat(self, email, message, session_id=None):
            body = {"message": message, "client_message_id": str(uuid4())}
            if session_id:
                body["session_id"] = session_id
            r = client.post("/api/v1/chat", json=body, headers=auth(email))
            assert r.status_code == 200, r.text
            sessions.append(r.json()["session_id"])
            return r.json()

        def create(self, email=MEMBER_A, **body):
            body = {"category": "CLAIM_INQUIRY", "summary": "Synthetic support case for Phase 9 tests.", **body}
            r = client.post("/api/v1/support-cases", json=body,
                            headers={**auth(email), "Idempotency-Key": str(uuid4())})
            assert r.status_code == 201, r.text
            return r.json()

        def take(self, case, email=AGENT_A):
            r = client.patch(f"/api/v1/support-cases/{case['case_id']}", headers=auth(email),
                             json={"version": case["version"], "assign_to_me": True})
            assert r.status_code == 200, r.text
            return r.json()

        def handoff(self, case, email=AGENT_A):
            return client.get(f"/api/v1/support-cases/{case['case_id']}/handoff", headers=auth(email))

        def similar(self, case, email=AGENT_A):
            return client.get(f"/api/v1/support-cases/{case['case_id']}/similar", headers=auth(email))

    yield Staff()
    if sessions:  # keep later modules under the default per-minute chat limit
        db_session.execute(update(ConversationMessage).where(ConversationMessage.session_id.in_(sessions))
                           .values(created_at=ConversationMessage.created_at - timedelta(minutes=5)))
        db_session.commit()


def statements(handoff: dict, key: str) -> list[dict]:
    return next((s["statements"] for s in handoff["sections"] if s["key"] == key), [])


def texts(handoff: dict, key: str) -> str:
    return " | ".join(s["text"] for s in statements(handoff, key))


# --- handoff summary ---------------------------------------------------------------------------------


def test_handoff_is_built_from_the_conversation_and_records_with_a_source_on_every_statement(staff, db_session):
    answer = staff.chat(MEMBER_A, FLAGSHIP)
    session_id = answer["session_id"]
    case = staff.take(staff.create(related_session_id=session_id, related_claim_number="SYN-CLM-2026-000101",
                                   escalation_reason="USER_REQUESTED_HUMAN"))
    r = staff.handoff(case)
    assert r.status_code == 200, r.text
    h = r.json()
    assert h["method"] == "TEMPLATE_FROM_RECORDS" and h["data_environment"] == "SYNTHETIC_PROTOTYPE"
    assert all(s["sources"] for sec in h["sections"] for s in sec["statements"])

    assert FLAGSHIP in texts(h, "request")
    assert "user requested human" in texts(h, "request")
    claims = statements(h, "claims")
    assert claims[0]["text"].startswith("Claim SYN-CLM-2026-000101 (linked to this case): pending information")
    assert claims[0]["sources"][0] == {**claims[0]["sources"][0], "kind": "CLAIM", "ref": "SYN-CLM-2026-000101"}
    assistant = texts(h, "assistant")
    assert "get claim status" in assistant and "Cited" in assistant
    assert any(src["kind"] == "CITATION" and src["quote"] for s in statements(h, "assistant") for src in s["sources"])
    assert "created" in texts(h, "history") and "assigned" in texts(h, "history")

    # Every message source points at a message of the linked conversation.
    ids = {str(m) for m in db_session.scalars(select(ConversationMessage.id)
                                              .where(ConversationMessage.session_id == session_id))}
    refs = [src["ref"] for sec in h["sections"] for s in sec["statements"] for src in s["sources"]
            if src["kind"] in ("MESSAGE", "TOOL")]
    assert refs and set(refs) <= ids
    assert latest_audit("SUPPORT_CASE_HANDOFF_VIEWED", case["case_number"]).actor_role == "SUPPORT_AGENT"


def test_handoff_is_for_the_assigned_agent_only(staff):
    case = staff.create()
    assert staff.handoff(case).status_code == 404  # queue agent, not assigned yet
    case = staff.take(case)
    for email in (AGENT_B, ADMIN_A, MEMBER_A, MEMBER_B, PROVIDER_A):
        assert staff.handoff(case, email).status_code == 404, email
    assert latest_audit("ACCESS_DENIED", case["case_id"]) is not None
    assert staff.handoff(case).status_code == 200


def test_handoff_never_shows_another_members_claim(staff, db_session):
    answer = staff.chat(MEMBER_A, "Show my claims")
    # A tampered record naming another member's claim must not reach the summary.
    msg = db_session.scalars(select(ConversationMessage).where(
        ConversationMessage.session_id == answer["session_id"], ConversationMessage.sender == "ASSISTANT")).first()
    msg.records = [*msg.records, {"kind": "claims", "data": {"claims": [{"claim_number": "SYN-CLM-2026-000201"}]}}]
    db_session.commit()
    case = staff.take(staff.create(related_session_id=answer["session_id"]))
    h = staff.handoff(case).json()
    assert "SYN-CLM-2026-000201" not in str(h)
    assert "SYN-CLM-2026-000101" in texts(h, "claims")  # her own claims, re-read from the database


def test_handoff_without_conversation_says_what_is_missing(staff):
    case = staff.take(staff.create(summary="Member called about a claim but gave no number (synthetic)."))
    check = texts(staff.handoff(case).json(), "check")
    assert "No assistant conversation is linked" in check
    assert "confirm the claim number" in check


def test_handoff_lists_open_checklist_items_and_documents(client, auth, staff):
    from tests.doc_helpers import PA_LINES, text_pdf

    doc = client.post("/api/v1/documents", files={"file": ("pa-form.pdf", text_pdf(PA_LINES + [str(uuid4())]),
                                                           "application/pdf")}, headers=auth(PROVIDER_A)).json()
    client.post(f"/api/v1/documents/{doc['document_id']}/analyze", headers=auth(PROVIDER_A))
    checklist = client.post("/api/v1/authorization/readiness", headers=auth(PROVIDER_A), json={
        "procedure_code": "SYN-PROC-MRI-LUMBAR", "document_ids": [doc["document_id"]]}).json()
    offer = checklist["escalation_offer"]
    case = staff.take(staff.create(PROVIDER_A, **{k: offer[k] for k in (
        "category", "escalation_reason", "summary", "related_checklist_id", "document_ids")}))
    h = staff.handoff(case).json()
    readiness = statements(h, "readiness")
    assert readiness[0]["text"].startswith("Checklist status:")
    assert readiness[0]["sources"][0]["kind"] == "CHECKLIST"
    assert any(s["sources"][0]["kind"] == "CHECKLIST_ITEM" for s in readiness[1:])
    assert "pa-form.pdf: analysis" in texts(h, "documents")
    for word in ("approved", "denied", "approve"):
        assert word not in str(h).lower().replace("not a decision", "")


# --- similar cases -----------------------------------------------------------------------------------


def test_similar_cases_are_suggested_with_reasons_and_change_nothing(staff, db_session):
    token = uuid4().hex[:6]
    words = f"orthotic insoles {token} reimbursement form rejected twice podiatrist receipt"
    a = staff.take(staff.create(category="BENEFITS_QUESTION", summary=f"Member says the {words} (synthetic)."))
    b = staff.create(category="BENEFITS_QUESTION", summary=f"Second contact: {words} again (synthetic).")
    staff.create(category="TECHNICAL_ISSUE",
                 summary=f"Password reset email never arrives {uuid4().hex[:6]} (synthetic).")
    versions = dict(db_session.execute(select(SupportCase.case_number, SupportCase.version)).all())

    r = staff.similar(a)
    assert r.status_code == 200, r.text
    body = r.json()
    top = body["items"][0]
    assert top["case_number"] == b["case_number"]
    assert any(x.startswith("similar wording") for x in top["reasons"])
    assert "same category (benefits question)" in top["reasons"]
    assert "for review only" in body["note"] and body["candidates_considered"] >= 2
    assert len(body["items"]) <= 3 and a["case_number"] not in {i["case_number"] for i in body["items"]}
    db_session.expire_all()
    assert dict(db_session.execute(select(SupportCase.case_number, SupportCase.version)).all()) == versions
    assert latest_audit("SUPPORT_CASE_SIMILAR_VIEWED", a["case_number"]) is not None


def test_similar_cases_only_come_from_cases_the_agent_can_already_see(staff):
    token = uuid4().hex[:6]
    words = f"wheelchair rental {token} invoice duplicated supplier refund"
    mine = staff.take(staff.create(summary=f"Member reports {words} (synthetic)."))
    other = staff.take(staff.create(summary=f"Member reports {words} again (synthetic)."), email=AGENT_B)
    seen = {i["case_number"] for i in staff.similar(mine).json()["items"]}
    assert other["case_number"] not in seen  # assigned to another agent: not visible to AGENT_A
    admin = {i["case_number"] for i in staff.similar(mine, ADMIN_A).json()["items"]}
    assert other["case_number"] in admin  # admins see all case metadata


def test_similar_cases_are_staff_only(staff):
    case = staff.create()
    assert staff.similar(case, MEMBER_A).status_code == 404  # even the creator: a staff tool
    assert staff.similar(case, MEMBER_B).status_code == 404
    assert staff.similar(case).status_code == 200  # queue agent can see an open unassigned case


# --- operations analytics ----------------------------------------------------------------------------

JUNE = datetime(2019, 6, 3, tzinfo=UTC)


@pytest.fixture(scope="module")
def june(database):
    """Synthetic records dated June 2019 so no other test touches the period. All cases are closed, so the
    current backlog snapshot is unchanged."""
    from app.db.session import get_session_factory

    with get_session_factory()() as s, s.begin():
        users = {u.email: u for u in s.scalars(select(User))}
        priya, lee, sam = users[MEMBER_A], users[MEMBER_B], users[AGENT_A]
        claim = s.scalars(select(Claim).where(Claim.claim_number == "SYN-CLM-2026-000101")).one()

        def case(n, requester, category, created, assign_h, resolve_h, claim_id=None):
            c = SupportCase(case_number=f"CASE-2019-8{n:05d}", created_by_user_id=requester.id, category=category,
                            status="CLOSED", escalation_reason="USER_INITIATED", summary="Synthetic analytics case.",
                            idempotency_key=uuid4(), request_hash="x" * 64, created_at=created, updated_at=created,
                            resolved_at=created + timedelta(hours=resolve_h), closed_at=created + timedelta(days=1),
                            assigned_to_user_id=sam.id, related_claim_id=claim_id)
            c.events = [SupportCaseEvent(actor_user_id=requester.id, event_type="CREATED", to_status="OPEN",
                                         created_at=created),
                        SupportCaseEvent(actor_user_id=sam.id, event_type="ASSIGNED", to_status="ASSIGNED",
                                         created_at=created + timedelta(hours=assign_h))]
            s.add(c)
            return c

        c1 = case(1, priya, "CLAIM_INQUIRY", JUNE, 2, 6, claim.id)
        case(2, priya, "CLAIM_INQUIRY", JUNE + timedelta(hours=1), 4, 10, claim.id)
        case(3, lee, "OTHER", JUNE + timedelta(days=1), 6, 14)
        s.flush()
        s.add(SupportCaseEvent(case_id=c1.id, actor_user_id=priya.id, event_type="STATUS_CHANGED",
                               from_status="RESOLVED", to_status="IN_PROGRESS", created_at=JUNE + timedelta(days=2)))

        sess = ConversationSession(user_id=lee.id, title="analytics", expires_at=JUNE + timedelta(days=30),
                                   created_at=JUNE, last_message_at=JUNE)
        s.add(sess)
        s.flush()
        for text in ("Where is my refund?", "where is my refund", "Something else entirely"):
            s.add(ConversationMessage(session_id=sess.id, sender="USER", content=text, created_at=JUNE))

        def upload(sha, ocr_pages, status, checks, quality, run_ms, minute=0):
            d = UploadedDocument(owner_user_id=priya.id, original_filename="synthetic.pdf",
                                 storage_key=f"uploads/{uuid4()}", mime_type="application/pdf", size_bytes=10,
                                 page_count=1, content_sha256=sha * 64, expires_at=JUNE + timedelta(days=30),
                                 created_at=JUNE + timedelta(minutes=minute))
            s.add(d)
            s.flush()
            s.add(DocumentProcessingJob(
                uploaded_document_id=d.id, requested_by_user_id=priya.id, status=status, pages_ocr=ocr_pages,
                quality_checks=checks, quality_status=quality, created_at=JUNE, started_at=JUNE,
                completed_at=JUNE + timedelta(milliseconds=run_ms),
                error_code="OCR_FAILED" if status == "FAILED" else None))

        ok = [{"code": "UNREADABLE_PAGES", "status": "PASS"}, {"code": "DUPLICATE_CONTENT", "status": "PASS"}]
        upload("a", 0, "COMPLETED", ok, "GOOD", 100)
        upload("a", 0, "COMPLETED_WITH_WARNINGS", [ok[0], {"code": "DUPLICATE_CONTENT", "status": "WARN"}],
               "NEEDS_ATTENTION", 200, minute=5)  # the same file again, five minutes later
        upload("b", 1, "COMPLETED", [{"code": "UNREADABLE_PAGES", "status": "FAIL"}, ok[1]], "POOR", 3000)
        upload("c", 1, "FAILED", [], None, 50)
    return {"from": "2019-06-01", "to": "2019-06-30"}


def ops(client, auth, params=None, email=ADMIN_A):
    return client.get("/api/v1/admin/support-operations", params=params or {}, headers=auth(email))


def test_operations_period_figures_match_hand_computed_values(client, auth, june):
    o = ops(client, auth, june).json()
    t = o["timing"]
    assert t["hours_to_first_assignment"] == {"sample_size": 3, "p50": 4.0, "p90": 5.6}
    assert t["hours_to_resolution"] == {"sample_size": 3, "p50": 10.0, "p90": 13.2}
    # Two claim inquiries: too few for a median, so it is withheld but the sample size is shown.
    assert t["hours_to_resolution_by_category"]["CLAIM_INQUIRY"] == {"sample_size": 2, "p50": None, "p90": None}
    assert t["reopened"] == 1
    d = o["documents"]
    assert (d["finished_jobs"], d["failed"], d["failure_rate_pct"], d["analysed"]) == (4, 1, 25.0, 3)
    assert (d["unreadable"], d["poor_quality"], d["duplicate_text"], d["used_ocr"]) == (1, 1, 1, 1)
    assert d["unreadable_rate_pct"] == 33.3
    assert d["processing_ms_text_layer"] == {"sample_size": 2, "p50": None, "p90": None}
    assert d["processing_ms_ocr"]["sample_size"] == 1
    r = o["rework"]
    assert (r["uploads"], r["same_file_uploaded_again"], r["same_file_uploaders"]) == (4, 1, 1)
    assert (r["repeated_questions"], r["repeated_question_users"]) == (1, 1)
    assert (r["requesters_with_several_cases_same_category"], r["cases_from_those_requesters"]) == (1, 2)
    assert r["claims_with_several_cases"] == 1
    assert o["data_environment"] == "SYNTHETIC_PROTOTYPE" and o["limitations"]


def test_operations_backlog_and_workload_snapshot(client, auth, staff, db_session):
    before = ops(client, auth).json()
    case = staff.take(staff.create())
    db_session.execute(update(SupportCase).where(SupportCase.id == case["case_id"]).values(
        created_at=func.now() - timedelta(days=10), updated_at=func.now() - timedelta(days=5)))
    db_session.commit()
    after = ops(client, auth).json()
    assert after["backlog"]["by_age"]["7_to_14_days"] == before["backlog"]["by_age"]["7_to_14_days"] + 1
    assert after["backlog"]["idle"] == before["backlog"]["idle"] + 1
    sam = lambda o: next(w for w in o["workload"] if w["agent"] == "Sam Reviewer")  # noqa: E731
    assert sam(after)["total"] == sam(before)["total"] + 1 and sam(after)["oldest_hours"] >= 240
    assert all("email" not in w for w in after["workload"])  # display names of staff only


def test_operations_access_and_audit(client, auth):
    for email in (MEMBER_A, AGENT_A, PROVIDER_A):
        assert ops(client, auth, email=email).status_code == 403
    assert ops(client, auth, {"from": "2026-02-01", "to": "2026-01-01"}).status_code == 422
    assert ops(client, auth).status_code == 200
    from app.db.session import get_session_factory
    from app.models import AuditLog
    with get_session_factory()() as s:
        row = s.scalars(select(AuditLog).where(AuditLog.action == "ADMIN_METRICS_VIEWED")
                        .order_by(AuditLog.occurred_at.desc())).first()
    assert row.resource_type == "support_operations"


def test_handoff_reads_claim_numbers_the_requester_wrote_but_only_their_own(staff):
    case = staff.take(staff.create(
        summary="Member asks about SYN-CLM-2026-000104 and also mentions SYN-CLM-2026-000201 (synthetic)."))
    h = staff.handoff(case).json()
    assert "Claim SYN-CLM-2026-000104: processed paid" in texts(h, "claims")
    assert "SYN-CLM-2026-000201" not in texts(h, "claims")  # Lee's claim: never shown for Priya's case
    assert "confirm the claim number" not in texts(h, "check")
