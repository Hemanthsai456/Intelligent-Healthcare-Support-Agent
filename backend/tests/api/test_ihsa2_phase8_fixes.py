"""IHSA 2.0 Phase 8: the benchmark-failure fixes, end to end through the chat API.

Claims picked by status or visit date, a request for a person that names a claim, a reply that only names the
procedure, procedure names in everyday words, the status guide's timing, and questions the assistant must not
answer from nearby text (decision predictions, provider payment rates)."""

from datetime import timedelta
from uuid import uuid4

import pytest
from sqlalchemy import func, select, update

from app.core.config import get_settings
from app.models import ConversationMessage, SupportCase
from tests.conftest import MEMBER_A, MEMBER_B, PROVIDER_A

pytestmark = pytest.mark.postgres

FLAGSHIP = "Why is my request still pending, and what information is missing?"


@pytest.fixture
def chat(client, app, auth, knowledge, db_session):
    overrides = {"rag_min_relevance": 0.2, "chat_rate_limit_per_minute": 600}
    app.dependency_overrides[get_settings] = lambda: get_settings().model_copy(update=overrides)
    sent: list[str] = []

    def send(email: str, message: str, session_id: str | None = None) -> dict:
        body = {"message": message, "client_message_id": str(uuid4())}
        if session_id:
            body["session_id"] = session_id
        r = client.post("/api/v1/chat", json=body, headers=auth(email))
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


def actions(body: dict) -> set[str]:
    return {a["action_type"] for a in body["proposed_actions"]}


def test_claim_picked_by_status(chat):
    body = chat(MEMBER_A, "Which of my claims got denied, and what was the reason?")
    # The caller's own list, then the one matching claim's full record.
    assert tools(body) == ["get_claim_status", "get_claim_status"]
    assert "SYN-CLM-2026-000105" in body["answer_text"]
    assert "SYN-CLM-2026-000104" not in body["answer_text"]  # the paid claim is not shown as denied
    assert "Service not listed in synthetic plan benefits" in body["answer_text"]


def test_claim_picked_by_visit_date(chat):
    body = chat(MEMBER_A, "Did the claim for my May 9 visit get paid?")
    assert tools(body)[0] == "get_claim_status"
    assert "SYN-CLM-2026-000104" in body["answer_text"]


def test_several_claims_match(chat):
    body = chat(MEMBER_A, "Which of my claims are still being processed or were received?")
    assert "SYN-CLM-2026-000102" in body["answer_text"] and "SYN-CLM-2026-000103" in body["answer_text"]
    assert "SYN-CLM-2026-000105" not in body["answer_text"]


def test_no_claim_matches_is_said_plainly(chat):
    body = chat(MEMBER_B, "What happened with my claim from December?")
    assert "didn't find a claim for a visit in December" in body["answer_text"]
    # The claims that do exist are shown, so nothing is hidden.
    assert "SYN-CLM-2026-000201" in body["answer_text"]


def test_other_members_claims_are_never_matched(chat):
    body = chat(MEMBER_B, "Which of my claims got denied?")
    assert "SYN-CLM-2026-0001" not in body["answer_text"]


def test_request_for_a_person_that_names_a_claim(chat, db_session):
    before = db_session.scalar(select(func.count()).select_from(SupportCase))
    body = chat(MEMBER_A, "I'd like a person to look at claim SYN-CLM-2026-000101 please.")
    assert "CREATE_SUPPORT_CASE" in actions(body)
    assert body["workflow"]["route"] == "CASE_CREATE"
    offer = next(a for a in body["proposed_actions"] if a["action_type"] == "CREATE_SUPPORT_CASE")
    assert offer["prefill"]["category"] == "CLAIM_INQUIRY"  # the request itself names a claim
    assert db_session.scalar(select(func.count()).select_from(SupportCase)) == before  # offered, not created


def test_reply_that_names_the_procedure_completes_the_earlier_question(chat):
    first = chat(PROVIDER_A, FLAGSHIP)
    assert first["answer_type"] == "CLARIFICATION"
    second = chat(PROVIDER_A, "It's for the heart bypass surgery.", first["session_id"])
    assert "get_required_documents" in tools(second)
    assert "cardiologist" in second["answer_text"]
    assert any("read together with the earlier question" in s for s in second["workflow"]["signals"])


def test_procedure_in_everyday_words(chat):
    body = chat(PROVIDER_A, "What do I need to submit for extra physical therapy visits beyond the limit?")
    assert "get_required_documents" in tools(body)
    assert "referral" in body["answer_text"].lower()


def test_a_reply_without_an_earlier_requirements_question_is_not_rewritten(chat):
    first = chat(MEMBER_A, "What's my specialist copay?")
    second = chat(MEMBER_A, "It's for the heart bypass surgery.", first["session_id"])
    assert not any("read together" in s for s in second["workflow"]["signals"])


def test_decision_prediction_is_declined(chat):
    body = chat(MEMBER_A, "Will my MRI authorization be approved?")
    assert body["answer_type"] == "UNSUPPORTED_REQUEST"
    assert "approved" not in body["answer_text"].lower().replace("never an approval", "")


def test_provider_payment_rates_are_not_answered_from_nearby_text(chat):
    body = chat(PROVIDER_A, "What is the payment rate for a lumbar MRI?")
    assert body["answer_type"] == "INSUFFICIENT_EVIDENCE"
    assert "payment rates" in body["answer_text"] and not body["citations"]
    assert "CREATE_SUPPORT_CASE" in actions(body)
