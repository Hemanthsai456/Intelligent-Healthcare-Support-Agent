"""IHSA 2.0 Phase 10: "Why this answer?" and "Why this status?" explanations, read from stored provenance
(PostgreSQL)."""

from datetime import timedelta
from uuid import uuid4

import pytest
from sqlalchemy import update

from app.core.config import get_settings
from app.models import ConversationMessage
from tests.conftest import AGENT_A, MEMBER_A, MEMBER_B
from tests.doc_helpers import PA_LINES, REFERRAL_LINES, text_pdf
from tests.helpers import assert_error, latest_audit

pytestmark = pytest.mark.postgres
PROVIDER = "casey.provider@example.test"
MRI = "SYN-PROC-MRI-LUMBAR"


@pytest.fixture
def ask(client, app, auth, knowledge, db_session):
    overrides = {"rag_min_relevance": 0.2, "chat_rate_limit_per_minute": 600, "document_uploads_per_hour": 1000,
                 "document_analyses_per_hour": 1000}
    app.dependency_overrides[get_settings] = lambda: get_settings().model_copy(update=overrides)
    sessions: list[str] = []

    def _ask(email, message):
        r = client.post("/api/v1/chat", json={"message": message, "client_message_id": str(uuid4())},
                        headers=auth(email))
        assert r.status_code == 200, r.text
        sessions.append(r.json()["session_id"])
        return r.json()

    yield _ask
    if sessions:
        db_session.execute(update(ConversationMessage).where(ConversationMessage.session_id.in_(sessions))
                           .values(created_at=ConversationMessage.created_at - timedelta(minutes=5)))
        db_session.commit()


def explain(client, auth, message_id, email=MEMBER_A):
    return client.get(f"/api/v1/chat/messages/{message_id}/explanation", headers=auth(email))


def test_a_cited_answer_explains_its_route_search_and_passages(client, auth, ask, db_session):
    answer = ask(MEMBER_A, "How many outpatient physical therapy visits are covered per plan year?")
    assert answer["citations"]
    r = explain(client, auth, answer["message_id"])
    assert r.status_code == 200, r.text
    e = r.json()
    assert e["question"] == "How many outpatient physical therapy visits are covered per plan year?"
    assert e["answer_type"] == answer["answer_type"] and e["evidence_status"] == answer["evidence_status"]
    assert e["interpretation"]["intent"] == answer["intent"] and e["steps"]
    assert e["search_recorded"] is True and len(e["searches"]) == 1
    search = e["searches"][0]
    assert search["decision"] == "SUPPORTED" and search["min_relevance"] == 0.2
    assert search["best_similarity"] >= search["min_relevance"]
    # Every cited passage appears among the passages the search considered, marked with its citation marker.
    cited = {p["cited_as"] for p in search["passages"] if p["outcome"] == "CITED"}
    assert {c["marker"] for c in answer["citations"]} <= cited
    assert [c["marker"] for c in e["citations"]] == [c["marker"] for c in answer["citations"]]
    for p in search["passages"]:
        assert p["outcome_text"]
        if p["outcome"] == "BELOW_THRESHOLD":
            assert p["similarity"] < search["min_relevance"]
        if p["lifecycle_status"] != "ACTIVE":
            assert p["outcome"] == "SUPERSEDED_VERSION"
    assert any("not the probability" in limit for limit in e["limits"])
    audit = latest_audit("ANSWER_EXPLANATION_VIEWED", answer["message_id"])
    assert audit.outcome == "SUCCESS" and audit.resource_ref == answer["message_id"]
    assert audit.event_metadata == {"search_count": 1, "step_count": len(e["steps"])}


def test_an_unanswerable_question_explains_why_nothing_was_used(client, auth, ask):
    answer = ask(MEMBER_A, "What is the capital city of France?")
    e = explain(client, auth, answer["message_id"]).json()
    assert e["citations"] == []
    assert all(p["outcome"] != "CITED" for s in e["searches"] for p in s["passages"])
    assert e["answer_type"] != "ANSWER"
    for search in e["searches"]:
        # Either nothing scored above the threshold, or what did had no sentence that answered the question.
        assert search["decision"] != "SUPPORTED" or "none of their sentences" in search["decision_text"]


def test_a_claim_answer_lists_the_records_it_read(client, auth, ask):
    answer = ask(MEMBER_A, "What's the status of claim SYN-CLM-2026-000101?")
    e = explain(client, auth, answer["message_id"]).json()
    assert any(r["kind"] == "CLAIM" and "SYN-CLM-2026-000101" in r["label"] for r in e["records_used"])
    assert e["search_recorded"] is True


def test_the_search_log_is_not_part_of_the_chat_response(client, auth, ask):
    answer = ask(MEMBER_A, "How many outpatient physical therapy visits are covered per plan year?")
    assert all(r["kind"] != "retrieval" for r in answer["records"])
    detail = client.get(f"/api/v1/chat/sessions/{answer['session_id']}", headers=auth(MEMBER_A)).json()
    assert all(r["kind"] != "retrieval" for m in detail["messages"] for r in m.get("records") or [])


def test_only_the_person_who_asked_can_see_the_explanation(client, auth, ask, db_session):
    answer = ask(MEMBER_A, "How do I get a replacement ID card?")
    assert_error(explain(client, auth, answer["message_id"], MEMBER_B), 404, "RESOURCE_NOT_FOUND")
    denied = latest_audit("ACCESS_DENIED", answer["message_id"])
    assert denied.resource_type == "conversation_message" and denied.resource_ref == answer["message_id"]
    assert_error(explain(client, auth, answer["message_id"], AGENT_A), 404, "RESOURCE_NOT_FOUND")
    assert_error(explain(client, auth, uuid4()), 404, "RESOURCE_NOT_FOUND")


def test_a_question_message_has_no_explanation(client, auth, ask, db_session):
    answer = ask(MEMBER_A, "How do I get a replacement ID card?")
    from sqlalchemy import select
    question_id = db_session.scalar(select(ConversationMessage.id).where(
        ConversationMessage.session_id == answer["session_id"], ConversationMessage.sender == "USER"))
    assert_error(explain(client, auth, question_id), 404, "RESOURCE_NOT_FOUND")


def test_older_answers_without_a_search_log_say_so(client, auth, ask, db_session):
    answer = ask(MEMBER_A, "How many outpatient physical therapy visits are covered per plan year?")
    msg = db_session.get(ConversationMessage, answer["message_id"])
    msg.records = [r for r in msg.records if r["kind"] != "retrieval"]
    db_session.commit()
    e = explain(client, auth, answer["message_id"]).json()
    assert e["search_recorded"] is False and e["searches"] == [] and e["citations"]


# --- checklist items --------------------------------------------------------------------------------


@pytest.fixture
def checklist(client, auth, app, knowledge):
    overrides = {"document_uploads_per_hour": 1000, "document_analyses_per_hour": 1000}
    app.dependency_overrides[get_settings] = lambda: get_settings().model_copy(update=overrides)
    ids = []
    for name, lines in (("form.pdf", PA_LINES), ("referral.pdf", REFERRAL_LINES)):
        r = client.post("/api/v1/documents", files={"file": (name, text_pdf(lines + [f"Ref: {uuid4()}"]),
                                                             "application/pdf")}, headers=auth(PROVIDER))
        assert r.status_code == 201, r.text
        assert client.post(f"/api/v1/documents/{r.json()['document_id']}/analyze",
                           headers=auth(PROVIDER)).status_code in (200, 202)
        ids.append(r.json()["document_id"])
    r = client.post("/api/v1/authorization/readiness", headers=auth(PROVIDER),
                    json={"procedure_code": MRI, "document_ids": ids})
    assert r.status_code == 201, r.text
    return r.json()


def item_explanation(client, auth, checklist_id, code, email=PROVIDER):
    return client.get(f"/api/v1/authorization/checklists/{checklist_id}/items/{code}/explanation",
                      headers=auth(email))


def test_a_field_item_explains_its_rule_and_what_each_document_had(client, auth, checklist, db_session):
    r = item_explanation(client, auth, checklist["checklist_id"], "REQ-MRI-04")
    assert r.status_code == 200, r.text
    e = r.json()
    item = next(i for i in checklist["items"] if i["requirement_code"] == "REQ-MRI-04")
    assert e["item_status"] == item["item_status"] == "SATISFIED"
    assert e["decision_text"] == item["explanation"] and e["links"] == item["links"]
    assert e["rule_text"].startswith("Needs a valid") and set(e["status_conditions"]) >= {"SATISFIED", "MISSING"}
    assert {f["original_filename"] for f in e["findings"]} == {"form.pdf", "referral.pdf"}
    assert any(f["found"] and f["value"] == "SYN-M-000001" for f in e["findings"])
    assert e["rules_version"] == checklist["rules_version"]
    audit = latest_audit("CHECKLIST_ITEM_EXPLANATION_VIEWED", checklist["checklist_id"])
    assert audit.event_metadata == {"requirement_code": "REQ-MRI-04", "finding_count": len(e["findings"])}


def test_document_type_and_manual_items_explain_themselves(client, auth, checklist):
    doc = item_explanation(client, auth, checklist["checklist_id"], "REQ-MRI-05").json()
    assert doc["rule_type"] == "DOCUMENT_TYPE_PRESENT" and "recognized as a" in doc["rule_text"]
    assert any(f["found"] and f["field_name"] is None for f in doc["findings"])
    manual = item_explanation(client, auth, checklist["checklist_id"], "REQ-MRI-06").json()
    assert manual["item_status"] == "NEEDS_MANUAL_REVIEW" and manual["findings"] == []
    assert list(manual["status_conditions"]) == ["NEEDS_MANUAL_REVIEW"]
    assert any("not an approval" in limit for limit in manual["limits"])


def test_item_explanations_follow_checklist_access(client, auth, checklist):
    assert_error(item_explanation(client, auth, checklist["checklist_id"], "REQ-MRI-04", MEMBER_A), 403, "FORBIDDEN")
    # Staff only see checklists linked to a case assigned to them.
    assert_error(item_explanation(client, auth, checklist["checklist_id"], "REQ-MRI-04", AGENT_A), 404,
                 "RESOURCE_NOT_FOUND")
    assert_error(item_explanation(client, auth, checklist["checklist_id"], "REQ-MRI-99"), 404, "RESOURCE_NOT_FOUND")
    assert_error(item_explanation(client, auth, uuid4(), "REQ-MRI-04"), 404, "RESOURCE_NOT_FOUND")


# --- PII helper in chat and feedback --------------------------------------------------------------------


def test_ssn_and_card_numbers_are_masked_before_the_message_is_stored(client, auth, ask, db_session):
    from sqlalchemy import select

    answer = ask(MEMBER_A, "My SSN is 123-45-6789 and card 4111 1111 1111 1111, why is my claim pending?")
    stored = db_session.scalar(select(ConversationMessage.content).where(
        ConversationMessage.session_id == answer["session_id"], ConversationMessage.sender == "USER"))
    assert "123-45-6789" not in stored and "4111" not in stored
    assert "[SSN]" in stored and "[PAYMENT_CARD]" in stored
    assert any("Social Security or payment card" in d for d in answer["disclaimers"])
    audit = latest_audit("CHAT_PII_MASKED")
    assert audit.event_metadata == {"pii_kinds": ["PAYMENT_CARD", "SSN"], "pii_count": 2}
    detail = client.get(f"/api/v1/chat/sessions/{answer['session_id']}", headers=auth(MEMBER_A)).json()
    assert "123-45-6789" not in detail["title"]


def test_messages_without_such_numbers_are_unchanged(ask, db_session):
    from sqlalchemy import select

    text = "My name is Priya, how do I get a replacement ID card?"
    answer = ask(MEMBER_A, text)
    stored = db_session.scalar(select(ConversationMessage.content).where(
        ConversationMessage.session_id == answer["session_id"], ConversationMessage.sender == "USER"))
    assert stored == text
    assert not any("Social Security" in d for d in answer["disclaimers"])


def test_feedback_comments_are_stored_with_personal_details_masked(client, auth, ask, db_session):
    from sqlalchemy import select

    from app.models import UserFeedback

    answer = ask(MEMBER_A, "How do I get a replacement ID card?")
    r = client.post(f"/api/v1/chat/messages/{answer['message_id']}/feedback", headers=auth(MEMBER_A),
                    json={"rating": "NOT_HELPFUL", "comment": "Call me at 555-201-3344, I am Priya Sharma"})
    assert r.status_code == 200, r.text
    comment = db_session.scalar(select(UserFeedback.comment).where(UserFeedback.message_id == answer["message_id"]))
    assert comment == "Call me at [PHONE], I am [PERSON_NAME]"
    audit = latest_audit("FEEDBACK_SUBMITTED", answer["message_id"])
    assert audit.event_metadata == {"rating": "NOT_HELPFUL", "pii_kinds": ["PERSON_NAME", "PHONE"], "pii_count": 2}
