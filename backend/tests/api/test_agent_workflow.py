"""IHSA 2.0 Phase 1: every chat answer carries the supervisor's structured workflow trace, built from what
actually ran, and questions that mix several account topics get a choice instead of a guess."""

from datetime import timedelta
from uuid import uuid4

import pytest
from sqlalchemy import update

from app.core.config import get_settings
from app.models import ConversationMessage
from tests.conftest import ADMIN_A, MEMBER_A, PROVIDER_A

pytestmark = pytest.mark.postgres


@pytest.fixture
def chat(client, app, auth, knowledge, db_session):
    overrides = {"rag_min_relevance": 0.2, "chat_rate_limit_per_minute": 600}
    app.dependency_overrides[get_settings] = lambda: get_settings().model_copy(update=overrides)
    sent = []

    def _send(email, message, session_id=None):
        body = {"message": message, "client_message_id": str(uuid4()), "session_id": session_id}
        r = client.post("/api/v1/chat", json=body, headers=auth(email))
        assert r.status_code == 200, r.text
        sent.append(r.json()["session_id"])
        return r.json()

    yield _send
    # Later test modules use the default per-minute chat limit for the same demo users: move these
    # messages out of the current minute so they don't count against it.
    if sent:
        db_session.execute(update(ConversationMessage).where(ConversationMessage.session_id.in_(sent))
                           .values(created_at=ConversationMessage.created_at - timedelta(minutes=5)))
        db_session.commit()


def test_claim_answer_has_claims_then_policy_steps(chat):
    body = chat(MEMBER_A, "What is the status of my claim SYN-CLM-2026-000101?")
    wf = body["workflow"]
    assert wf["route"] == "CLAIM_TOOL" and wf["confidence_level"] == "HIGH"
    assert wf["steps"][0]["specialist"] == "claims" and wf["steps"][0]["status"] == "COMPLETED"
    assert wf["steps"][0]["tools"][0]["tool_name"] == "get_claim_status"
    assert [s["step"] for s in wf["steps"]] == list(range(1, len(wf["steps"]) + 1))
    # The seeded claim is waiting for information, and the trace says so from the record.
    assert any("SYN-CLM-2026-000101 is waiting for more information" in m for m in wf["missing_information"])
    # Not exposed as a normal record.
    assert all(r["kind"] != "workflow" for r in body["records"])


def test_other_members_claim_trace_shows_no_result(chat):
    wf = chat(MEMBER_A, "What is the status of claim SYN-CLM-2026-000201?")["workflow"]
    assert wf["steps"][0]["status"] == "NO_RESULT"
    assert not any("SYN-CLM-2026-000201" in m for m in wf["missing_information"])


def test_permission_denied_tool_is_reported_as_refused(chat):
    wf = chat(ADMIN_A, "What is the status of my claim SYN-CLM-2026-000101?")["workflow"]
    assert wf["steps"][0]["status"] == "REFUSED"


def test_mixed_topics_get_a_choice_and_run_no_tools(chat):
    body = chat(MEMBER_A, "Check my claim status, which documents do I need, and I want to talk to a person")
    assert body["answer_type"] == "CLARIFICATION" and body["tool_executions"] == []
    wf = body["workflow"]
    assert wf["confidence_level"] == "LOW" and wf["steps"] == [
        {"step": 1, "specialist": "supervisor", "action": "Asked which topic to handle first",
         "status": "NEEDS_INPUT", "tools": [], "evidence": 0, "duration_ms": wf["steps"][0]["duration_ms"]}]
    options = next(r for r in body["records"] if r["kind"] == "suggestions")["data"]["options"]
    assert [o["message"] for o in options] == ["Show my claims", "Which documents do I need?",
                                               "I want to talk to a person"]


def test_mixed_topics_only_offer_what_the_account_can_use(chat):
    # Providers have no claims of their own, so the claim choice isn't offered; two choices remain.
    body = chat(PROVIDER_A, "Check my claim status, which documents do I need, and I want to talk to a person")
    options = next(r for r in body["records"] if r["kind"] == "suggestions")["data"]["options"]
    assert "Show my claims" not in [o["message"] for o in options]


def test_medical_question_is_handled_by_the_safety_guardrail(chat):
    wf = chat(MEMBER_A, "What dosage of ibuprofen should I take?")["workflow"]
    assert [(s["specialist"], s["status"]) for s in wf["steps"]] == [("safety", "REFUSED")]
    assert wf["escalation_reason"] == "OUT_OF_SCOPE"


def test_case_proposal_step_is_not_a_created_case(chat):
    wf = chat(MEMBER_A, "I want to talk to a person about my bill")["workflow"]
    assert wf["steps"][0]["specialist"] == "support"
    assert "created only after you confirm" in wf["steps"][0]["action"]


def test_workflow_is_kept_in_the_session_history(chat, client, auth):
    body = chat(MEMBER_A, "Show my plan benefits")
    detail = client.get(f"/api/v1/chat/sessions/{body['session_id']}", headers=auth(MEMBER_A)).json()
    reply = [m for m in detail["messages"] if m["sender"] == "ASSISTANT"][-1]
    assert reply["workflow"] == body["workflow"]
    assert reply["workflow"]["steps"][0]["specialist"] == "benefits"
