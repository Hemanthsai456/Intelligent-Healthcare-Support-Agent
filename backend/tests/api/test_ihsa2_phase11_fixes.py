"""IHSA 2.0 Phase 11: the evaluation-round-3 fixes, end to end through the chat API.

Own claims asked about without "my", a doctor named by specialty, a service the documents do not cover, and a
provider deadline question that a member wording rule used to rewrite."""

from datetime import timedelta
from uuid import uuid4

import pytest
from sqlalchemy import update

from app.core.config import get_settings
from app.models import ConversationMessage
from tests.conftest import MEMBER_A, MEMBER_B, PROVIDER_A

pytestmark = pytest.mark.postgres


@pytest.fixture
def chat(client, app, auth, knowledge, db_session):
    overrides = {"rag_min_relevance": 0.2, "chat_rate_limit_per_minute": 600}
    app.dependency_overrides[get_settings] = lambda: get_settings().model_copy(update=overrides)
    sent: list[str] = []

    def send(email: str, message: str) -> dict:
        r = client.post("/api/v1/chat", json={"message": message, "client_message_id": str(uuid4())},
                        headers=auth(email))
        assert r.status_code == 200, r.text
        sent.append(r.json()["session_id"])
        return r.json()

    yield send
    if sent:  # keep later modules under the default per-minute chat limit
        db_session.execute(update(ConversationMessage).where(ConversationMessage.session_id.in_(sent))
                           .values(created_at=ConversationMessage.created_at - timedelta(minutes=5)))
        db_session.commit()


def tools(body: dict) -> list[str]:
    return [t["tool_name"] for s in body["workflow"]["steps"] for t in s["tools"]]


def test_own_claims_asked_about_without_my(chat):
    body = chat(MEMBER_A, "Do I have any claims that were turned down?")
    assert tools(body)[0] == "get_claim_status"
    assert "SYN-CLM-2026-000105" in body["answer_text"]
    assert "SYN-CLM-2026-000104" not in body["answer_text"]


def test_another_members_claims_are_still_not_matched(chat):
    body = chat(MEMBER_B, "Are there any claims that were turned down?")
    assert "SYN-CLM-2026-0001" not in body["answer_text"]


def test_a_doctor_named_by_specialty_gets_the_specialist_copay(chat):
    body = chat(MEMBER_A, "What's my copay to see a cardiologist or another specialist in network?")
    assert "get_plan_benefits" in tools(body)
    assert "$40" in body["answer_text"]


def test_a_service_the_documents_do_not_cover_is_not_answered_from_nearby_text(chat):
    body = chat(MEMBER_B, "What's the copay at an urgent care center?")
    assert body["evidence_status"] == "INSUFFICIENT"
    assert "$350" not in body["answer_text"]  # the emergency room copay is not offered as the answer


def test_provider_deadline_question_is_not_rewritten_as_a_member_reimbursement(chat):
    body = chat(PROVIDER_A, "What's the deadline for an in-network provider to submit a claim?")
    assert "Synthetic Member Reimbursement Form" not in body["answer_text"]
