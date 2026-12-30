"""One notice through every step of the Denial Explanation Assistant (Phase 7), and what stays behind when a step
fails: account, upload, details, reasons, plan rules, explanation, question, support request, review, result."""

from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.core.config import get_settings
from app.db.session import get_session_factory
from app.models import AuditLog, DenialEvidencePackage, DenialExplanation, SupportCase
from app.services import denial_evidence_service, denial_explanation_service
from tests.api.test_denial_evidence import NO_AUTH, notice, policies  # noqa: F401 - shared fixture
from tests.api.test_denial_explanations import FULL, ask
from tests.api.test_denial_review import GOOD, review  # noqa: F401 - shared fixture
from tests.api.test_denials import api  # noqa: F401 - shared fixture
from tests.conftest import AGENT_A, MEMBER_A, MEMBER_B

pytestmark = pytest.mark.postgres
LINES = notice(NO_AUTH, extra=FULL)


@pytest.fixture(autouse=True)
def limits(app, api):  # noqa: F811
    app.dependency_overrides[get_settings] = lambda: get_settings().model_copy(update={
        "document_uploads_per_hour": 1000, "document_analyses_per_hour": 1000, "explanations_per_hour": 1000,
        "evidence_builds_per_hour": 1000, "support_cases_per_hour": 1000, "chat_rate_limit_per_minute": 1000})


def stored(model, d):
    with get_session_factory()() as s:
        column = model.related_denial_id if model is SupportCase else model.denial_id
        return s.scalar(select(func.count()).select_from(model).where(column == d["denial_id"]))


def test_a_notice_from_upload_to_the_reviewed_result_leaves_a_complete_trail(api, review, client, auth):  # noqa: F811
    with get_session_factory()() as s:
        start = s.scalar(select(func.max(AuditLog.id))) or 0
    d = api.start(MEMBER_A, LINES)
    base = f"/{d['denial_id']}"
    assert {f["field_name"]: f["normalized_value"] or f["extracted_value"] for f in d["fields"]}["claim_number"] \
        == "SYN-CLM-2026-990001"

    pack = api.call("post", MEMBER_A, f"{base}/evidence").json()
    assert pack["classification"]["primary_category"] == "AUTHORIZATION"
    assert pack["evidence"] and pack["evidence_assessment"]["status"]

    e = api.call("post", MEMBER_A, f"{base}/explanation", {"language": "te"}).json()
    assert e["package_id"] == pack["package_id"] and e["validation"]["status"] == "PASSED"
    cited = {i for part in e["sections"] for s in part["sentences"] for i in s["source_ids"]}
    assert cited and cited <= {s["source_id"] for s in e["sources"]}
    assert e["validation"]["sources"]["not_found"] == 0
    assert ask(api, d, "When is the deadline?")["answer_type"] == "DOCUMENT_GROUNDED"

    case_id = api.call("post", MEMBER_A, f"{base}/explanation/escalate", {}).json()["case"]["case_id"]
    review.patch(AGENT_A, case_id, assign_to_me=True)
    review.patch(AGENT_A, case_id, status="IN_PROGRESS")
    review.post(AGENT_A, d, "explanation", text=GOOD, values_confirmed=False)
    assert GOOD in review.get(MEMBER_A, d).text
    assert client.get("/api/v1/admin/audit-events", headers=auth(MEMBER_A)).status_code == 403

    with get_session_factory()() as s:
        rows = s.scalars(select(AuditLog).where(AuditLog.id > start).order_by(AuditLog.id)).all()
        done = [r.action for r in rows]
        everything = " ".join(str(r.event_metadata) for r in rows)
    steps = ["DENIAL_CREATED", "DENIAL_EVIDENCE_PREPARED", "DENIAL_EXPLAINED", "DENIAL_QUESTION_ANSWERED",
             "SUPPORT_CASE_CREATED", "SUPPORT_CASE_ASSIGNED", "SUPPORT_CASE_STATUS_CHANGED",
             "DENIAL_EXPLANATION_REVIEWED"]
    assert set(steps) <= set(done), set(steps) - set(done)
    assert [done.index(a) for a in steps] == sorted(done.index(a) for a in steps)
    for private in ("990001", "Prior authorization was not", GOOD, "When is the deadline"):
        assert private not in everything


@pytest.mark.parametrize(("module", "name", "path", "model"), [
    (denial_evidence_service, "_build", "evidence", DenialEvidencePackage),
    (denial_explanation_service, "_explanation", "explanation", DenialExplanation)])
def test_a_step_that_breaks_stores_nothing_and_can_be_tried_again(api, app, auth, monkeypatch, module, name,  # noqa: F811
                                                                  path, model):
    d = api.start(MEMBER_A, LINES)
    headers = auth(MEMBER_A)
    with monkeypatch.context() as m:
        m.setattr(module, name, lambda *a, **k: 1 / 0)
        quiet = TestClient(app, raise_server_exceptions=False)
        r = quiet.post(f"/api/v1/denials/{d['denial_id']}/{path}", json={}, headers=headers)
    assert r.status_code == 500 and "ZeroDivision" not in r.text
    assert stored(model, d) == 0
    assert api.call("post", MEMBER_A, f"/{d['denial_id']}/{path}", {}).status_code == 201
    assert stored(model, d) == 1


def test_pressing_a_button_twice_gives_one_result(api):  # noqa: F811
    d = api.start(MEMBER_A, LINES)
    path = f"/{d['denial_id']}"
    first = api.call("post", MEMBER_A, f"{path}/explanation", {})
    again = api.call("post", MEMBER_A, f"{path}/explanation", {})
    assert (first.status_code, again.status_code) == (201, 200)
    assert first.json()["explanation_id"] == again.json()["explanation_id"] and stored(DenialExplanation, d) == 1
    with ThreadPoolExecutor(4) as pool:
        made = list(pool.map(lambda _: api.call("post", MEMBER_A, f"{path}/support-case", {}), range(4)))
    assert {r.status_code for r in made} <= {200, 201} and len({r.json()["case"]["case_id"] for r in made}) == 1
    assert stored(SupportCase, d) == 1


def test_a_stranger_gets_the_same_answer_for_a_notice_that_exists_and_one_that_does_not(api):  # noqa: F811
    d = api.start(MEMBER_A, LINES)
    api.call("post", MEMBER_A, f"/{d['denial_id']}/explanation", {})
    ask(api, d, "Why was it denied?")
    for method, part, body in (("get", "", None), ("get", "/evidence", None), ("get", "/explanation", None),
                               ("get", "/explanation/questions", None), ("post", "/explanation", {}),
                               ("post", "/explanation/questions",
                                {"message": "Why?", "client_message_id": str(uuid4())})):
        real = api.call(method, MEMBER_B, f"/{d['denial_id']}{part}", body)
        none = api.call(method, MEMBER_B, f"/{uuid4()}{part}", body)
        assert (real.status_code, real.json()["error"]["code"], real.json()["error"]["message"]) \
            == (none.status_code, none.json()["error"]["code"], none.json()["error"]["message"])
        assert real.status_code == 404
