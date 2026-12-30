"""What the customer pages need around a notice (Phase 5): limits, paged history, cited documents, reasons, counts."""

from datetime import UTC, datetime
from uuid import uuid4

import pytest
from sqlalchemy import select, update

from app.core.config import get_settings
from app.db.session import get_session_factory
from app.denials import explanation_checks as checks
from app.documents.ocr import DisabledOcr
from app.models import DenialNotice, KnowledgeDocument, SupportCase
from scripts.build_denial_samples import CLAIM, CONFLICT, CONFLICT_P2
from tests.api.test_denial_evidence import NO_AUTH, notice, policies  # noqa: F401 - shared fixture
from tests.api.test_denial_explanations import again, ask, explain, settings  # noqa: F401 - shared fixtures
from tests.api.test_denials import api  # noqa: F401 - the shared fixture
from tests.conftest import ADMIN_A, AGENT_A, MEMBER_A, MEMBER_B, PROVIDER_A
from tests.helpers import assert_error, latest_audit

pytestmark = pytest.mark.postgres
OPTIONS = "/api/v1/documents/upload-options"


# --- what can be uploaded -----------------------------------------------------------------------------------


def test_the_stated_limits_are_the_enforced_ones(client, app, auth, api):  # noqa: F811
    app.dependency_overrides[get_settings] = lambda: get_settings().model_copy(
        update={"max_upload_bytes": 2048, "document_uploads_per_hour": 1000})
    o = client.get(OPTIONS, headers=auth(MEMBER_A)).json()
    assert o["max_bytes"] == 2048 and o["max_pdf_pages"] == get_settings().max_pdf_pages
    assert {t["mime_type"]: t["extensions"] for t in o["accepted_types"]} == {
        "application/pdf": [".pdf"], "image/png": [".png"], "image/jpeg": [".jpg", ".jpeg"]}
    assert_error(api.upload(MEMBER_A, b"%PDF-1.7" + b"x" * 2048), 413, "FILE_TOO_LARGE")
    api.ocr(DisabledOcr())
    assert client.get(OPTIONS, headers=auth(MEMBER_A)).json()["scans_readable"] is False


def test_upload_options_need_an_account_that_may_upload(client, auth):
    assert client.get(OPTIONS).status_code == 401
    assert client.get(OPTIONS, headers=auth(AGENT_A)).status_code == 403


# --- history ----------------------------------------------------------------------------------------------------


def test_history_pages_do_not_repeat_or_skip_when_a_notice_changes(api):  # noqa: F811
    mine = [api.start(MEMBER_B, CLAIM)["denial_id"] for _ in range(3)]
    first = api.call("get", MEMBER_B, "?limit=2").json()
    assert [i["denial_id"] for i in first["items"]] == [mine[2], mine[1]] and first["next_cursor"]
    changed = api.get(MEMBER_B, mine[0]).json()
    assert api.details(MEMBER_B, changed, confirm=True).status_code == 200  # updated between the two pages
    seen, cursor = [i["denial_id"] for i in first["items"]], first["next_cursor"]
    while cursor:
        page = api.call("get", MEMBER_B, f"?limit=2&cursor={cursor}").json()
        seen += [i["denial_id"] for i in page["items"]]
        cursor = page["next_cursor"]
    assert seen[:3] == mine[::-1] and len(seen) == len(set(seen))
    others = {i["denial_id"] for i in api.call("get", MEMBER_A, "?limit=50").json()["items"]}
    assert not others & set(mine)


@pytest.mark.parametrize("query", ["cursor=nonsense", "cursor=%C3%A9", "cursor=YWJj", "limit=0", "limit=51"])
def test_a_bad_page_request_is_refused(api, query):  # noqa: F811
    assert_error(api.call("get", MEMBER_A, f"?{query}"), 422, "VALIDATION_ERROR")


def test_history_says_what_was_explained_and_in_which_language(explain, api):  # noqa: F811
    d, _ = explain()
    assert api.start(MEMBER_A, CLAIM)["explanation_state"] is None
    again(api, d, language="te")
    row = next(i for i in api.call("get", MEMBER_A, "").json()["items"] if i["denial_id"] == d["denial_id"])
    assert (row["explanation_state"]["language"], row["explanation_state"]["status"]) == ("te", "READY")
    assert row["explanation_state"]["languages"] == ["en", "te"]
    assert row["explanation_state"]["human_review"] == "NOT_NEEDED"
    assert row["last_activity_at"] == row["explanation_state"]["created_at"] > row["updated_at"]


# --- cited documents ----------------------------------------------------------------------------------------------


def test_a_cited_plan_document_opens_where_the_passage_is(explain, api):  # noqa: F811
    d, e = explain()
    source = next(s for s in e["sources"] if s["opens_in"] == "PLAN_DOCUMENT")
    path = f"/{d['denial_id']}/cited-documents/{source['document_id']}"
    doc = api.call("get", MEMBER_A, path).json()
    assert (doc["title"], doc["version"], doc["is_latest_version"]) == (source["title"], source["version"], True)
    assert any(checks.squash(source["supporting_text"]) in checks.squash(s["text"]) for s in doc["sections"]
               if s["page"] is None or s["page"] <= source["page_number"])
    assert latest_audit("PLAN_DOCUMENT_VIEWED", source["document_id"]) is not None


def test_only_cited_documents_open_and_only_for_the_notice_s_readers(explain, api, client, auth):  # noqa: F811
    d, e = explain()
    cited = next(s for s in e["sources"] if s["opens_in"] == "PLAN_DOCUMENT")["document_id"]
    all_cited = {s["document_id"] for s in e["sources"]}
    with get_session_factory()() as s:
        internal = s.scalars(select(KnowledgeDocument.id).where(
            KnowledgeDocument.audience.contains(["SUPPORT_INTERNAL"]))).first()
        other = next(i for i in s.scalars(select(KnowledgeDocument.id)) if str(i) not in all_cited)
    base = f"/{d['denial_id']}/cited-documents"
    for not_cited in (internal, other, uuid4(), d["document_id"]):
        assert_error(api.call("get", MEMBER_A, f"{base}/{not_cited}"), 404, "RESOURCE_NOT_FOUND")
    for stranger in (MEMBER_B, PROVIDER_A, AGENT_A):
        assert_error(api.call("get", stranger, f"{base}/{cited}"), 404, "RESOURCE_NOT_FOUND")
    assert api.call("get", ADMIN_A, f"{base}/{cited}").status_code == 403
    assert client.get(f"/api/v1/denials{base}/{cited}").status_code == 401

    sent = api.call("post", MEMBER_A, f"/{d['denial_id']}/explanation/escalate", {}).json()["case"]
    case_path = f"/api/v1/support-cases/{sent['case_id']}"
    version = client.get(case_path, headers=auth(AGENT_A)).json()["version"]
    client.patch(case_path, headers=auth(AGENT_A), json={"version": version, "assign_to_me": True})
    assert api.call("get", AGENT_A, f"{base}/{cited}").status_code == 200  # the assigned agent checks the evidence


def test_a_document_cited_only_in_an_answer_opens_for_its_owner(explain, api, settings):  # noqa: F811
    d, _ = explain()
    settings(rag_min_relevance=0.0)  # the test embedding isn't semantic
    source = ask(api, d, "Does outpatient imaging require authorization?")["sources"][0]
    assert source["opens_in"] == "PLAN_DOCUMENT"
    assert api.call("get", MEMBER_A, f"/{d['denial_id']}/cited-documents/{source['document_id']}").status_code == 200


# --- questions the page suggests -----------------------------------------------------------------------------------


def test_every_suggested_question_gets_an_answer(explain, api):  # noqa: F811
    d, e = explain()
    assert len(e["suggested_questions"]) == 8
    for question in e["suggested_questions"]:
        a = ask(api, d, question)
        assert a["answer_type"] in ("DOCUMENT_GROUNDED", "INSUFFICIENT_EVIDENCE") and a["sentences"], question
        assert a["language"] == {"Telugu": "te", "Hindi": "hi"}.get(question.rstrip(".").split()[-1], "en")


# --- asking for a person ------------------------------------------------------------------------------------------


@pytest.mark.parametrize(("reason", "stored", "category"), [
    ("REASON_UNCLEAR", "NO_ADEQUATE_ANSWER", "CLAIM_INQUIRY"),
    ("POLICY_NOT_IDENTIFIED", "NO_ADEQUATE_ANSWER", "CLAIM_INQUIRY"),
    ("EVIDENCE_CONFLICTS", "CONFLICTING_INFORMATION", "CLAIM_INQUIRY"),
    ("DOCUMENT_UNREADABLE", "DOCUMENT_REQUIRES_REVIEW", "DOCUMENT_ISSUE"),
    ("CUSTOMER_DISPUTES_REASON", "CONFLICTING_INFORMATION", "CLAIM_INQUIRY")])
@pytest.mark.parametrize("explained", [False, True])
def test_the_chosen_reason_reaches_the_case(explain, api, reason, stored, category, explained):  # noqa: F811
    d = explain()[0] if explained else api.start(MEMBER_A, CLAIM)
    path = f"/{d['denial_id']}/{'explanation/escalate' if explained else 'support-case'}"
    r = api.call("post", MEMBER_A, path, {"reason": reason})
    assert r.status_code == 201, r.text
    with get_session_factory()() as s:
        case = s.get(SupportCase, r.json()["case"]["case_id"])
        assert (case.escalation_reason, case.category) == (stored, category)
        assert reason.replace("_", " ").lower() in case.summary
    assert api.call("post", MEMBER_A, path, {"reason": reason}).json()["already_open"]


def test_an_unknown_reason_is_refused_and_a_plain_request_keeps_the_found_one(api):  # noqa: F811
    d = api.start(MEMBER_A, CONFLICT, CONFLICT_P2)
    path = f"/{d['denial_id']}/support-case"
    assert api.call("post", MEMBER_A, path, {"reason": "APPROVE_IT"}).status_code == 422
    case_id = api.call("post", MEMBER_A, path, {}).json()["case"]["case_id"]
    with get_session_factory()() as s:
        assert s.get(SupportCase, case_id).escalation_reason == "CONFLICTING_INFORMATION"


# --- counts for administrators --------------------------------------------------------------------------------------


def test_admin_counts_match_and_name_nobody(explain, api, client, auth):  # noqa: F811
    explained, plain = explain()[0], api.start(MEMBER_A, CLAIM)
    again(api, explained, language="hi")
    api.details(MEMBER_A, plain, confirm=True)
    api.call("post", MEMBER_A, f"/{plain['denial_id']}/support-case", {})
    with get_session_factory()() as s, s.begin():
        s.execute(update(DenialNotice).where(DenialNotice.id.in_([explained["denial_id"], plain["denial_id"]]))
                  .values(created_at=datetime(2018, 3, 5, tzinfo=UTC)))
    r = client.get("/api/v1/admin/support-operations", params={"from": "2018-03-01", "to": "2018-03-31"},
                   headers=auth(ADMIN_A))
    counts = r.json()["denial_notices"]
    assert counts == {
        "notices": 2, "confirmed_by_requester": 1, "explained": 1, "sent_to_a_person": 1,
        "reading": {"read_as_denial": 2, "type_uncertain": 0, "not_a_denial": 0, "failed": 0, "not_finished": 0},
        "explained_by_language": {"en": 1, "hi": 1}}
    assert NO_AUTH not in r.text and explained["denial_id"] not in r.text
    assert client.get("/api/v1/admin/support-operations", headers=auth(MEMBER_A)).status_code == 403
