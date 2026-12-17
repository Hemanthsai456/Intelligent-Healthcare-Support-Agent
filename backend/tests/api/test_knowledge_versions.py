"""IHSA 2.0 Phase 5: filtered knowledge search and policy version comparison, under the existing access rules."""

import pytest
from sqlalchemy import select

from app.db.session import get_session_factory
from app.models import AuditLog
from tests.conftest import ADMIN_A, AGENT_A, MEMBER_A, PROVIDER_A

pytestmark = pytest.mark.postgres
SEARCH = "/api/v1/knowledge/search"
VERSIONS = "/api/v1/knowledge/versions"
COMPARE = "/api/v1/knowledge/versions/pa-imaging-guide/compare"


def _search(client, auth, who, **params):
    r = client.get(SEARCH, headers=auth(who), params=params)
    assert r.status_code == 200, r.text
    return r.json()


def test_search_shows_current_versions_with_effective_dates(client, auth, knowledge):
    body = _search(client, auth, PROVIDER_A, q="lumbar MRI conservative therapy")
    imaging = [h for h in body["hits"] if "Imaging" in h["title"]]
    assert imaging and all(h["version"] == "2.0" and h["in_effect"] and not h["superseded"] for h in imaging)
    assert imaging[0]["effective_date"] == "2026-01-01"


def test_search_as_of_an_earlier_date_shows_the_version_then_in_effect(client, auth, knowledge):
    body = _search(client, auth, PROVIDER_A, q="lumbar MRI conservative therapy", as_of="2025-06-01")
    imaging = [h for h in body["hits"] if "Imaging" in h["title"]]
    assert imaging and all(h["version"] == "1.0" for h in imaging)
    assert all(h["effective_date"] is None or h["effective_date"] <= "2025-06-01" for h in body["hits"])


def test_document_type_filter(client, auth, knowledge):
    body = _search(client, auth, PROVIDER_A, q="what documents are required", document_type="PA_REQUIREMENTS")
    assert body["hits"] and {h["document_type"] for h in body["hits"]} == {"PA_REQUIREMENTS"}
    r = client.get(SEARCH, headers=auth(PROVIDER_A), params={"q": "x y", "document_type": "NOT_A_TYPE"})
    assert r.status_code == 422


def test_superseded_versions_only_for_roles_that_compare_versions(client, auth, knowledge):
    staff = _search(client, auth, AGENT_A, q="lumbar MRI conservative therapy weeks", include_superseded="true")
    old = [h for h in staff["hits"] if h["superseded"]]
    assert old and all(not h["in_effect"] for h in old)
    member = _search(client, auth, MEMBER_A, q="lumbar MRI conservative therapy weeks", include_superseded="true")
    assert not any(h["superseded"] for h in member["hits"])


def test_search_respects_audience_and_plan(client, auth, knowledge):
    body = _search(client, auth, MEMBER_A, q="internal agent procedures bronze plan deductible")
    titles = {h["title"] for h in body["hits"]}
    assert not any("Internal" in t or "Bronze" in t or "Provider Administrative" in t for t in titles)


def test_misspelled_search_reports_the_wording_change(client, auth, knowledge):
    body = _search(client, auth, MEMBER_A, q="how do I apeal a denied claim")
    assert any("appeal" in c for c in body["search_wording_changes"])
    assert body["hits"]


def test_search_is_audited_without_the_query_text(client, auth, knowledge):
    _search(client, auth, MEMBER_A, q="specialist copay secret-words")
    with get_session_factory()() as s:
        event = s.scalars(select(AuditLog).where(AuditLog.action == "KNOWLEDGE_SEARCHED")
                          .order_by(AuditLog.id.desc())).first()
    assert event is not None and "secret-words" not in str(event.event_metadata)


def test_versioned_documents_and_compare(client, auth, knowledge):
    listed = client.get(VERSIONS, headers=auth(AGENT_A)).json()
    imaging = next(v for v in listed if v["document_key"] == "pa-imaging-guide")
    assert [v["version"] for v in imaging["versions"]] == ["1.0", "2.0"]

    r = client.get(COMPARE, headers=auth(AGENT_A))
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["from_version"]["version"] == "1.0" and body["to_version"]["version"] == "2.0"
    statements = [c for s in body["sections"] for c in s["changes"]]
    assert any(c["op"] == "REWORDED" and "four weeks" in (c["before"] or "") for c in statements)
    assert any(c["op"] == "REWORDED" and "7 business days" in (c["after"] or "") for c in statements)
    assert any(c["op"] == "ADDED" and "referral letter" in (c["after"] or "").lower() for c in statements)
    status = {i["requirement_code"]: i["status"] for i in body["requirements"]}
    assert status and all(v in {"NEW_IN_VERSION", "IN_CHANGED_SECTION", "UNCHANGED", "NOT_FOUND_IN_NEW_VERSION"}
                          for v in status.values())
    assert "does not decide" in body["note"]


def test_explicit_versions_and_unknown_documents(client, auth, knowledge):
    same = client.get(COMPARE, headers=auth(ADMIN_A), params={"from_version": "2.0", "to_version": "2.0"})
    assert same.status_code == 404
    assert client.get(COMPARE, headers=auth(ADMIN_A), params={"from_version": "9.9"}).status_code == 404
    assert client.get("/api/v1/knowledge/versions/general-member-faq/compare", headers=auth(ADMIN_A)).status_code == 404
    assert client.get("/api/v1/knowledge/versions/Bad_Key/compare", headers=auth(ADMIN_A)).status_code == 422


def test_members_cannot_compare_versions(client, auth, knowledge):
    assert client.get(VERSIONS, headers=auth(MEMBER_A)).status_code == 403
    assert client.get(COMPARE, headers=auth(MEMBER_A)).status_code == 403
    assert client.get(COMPARE, headers=auth(PROVIDER_A)).status_code == 200
