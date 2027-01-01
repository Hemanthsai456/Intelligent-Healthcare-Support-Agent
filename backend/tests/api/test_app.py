import pytest
from fastapi.routing import APIRoute

from app.authz.dependencies import get_current_principal

pytestmark = pytest.mark.postgres

PUBLIC_ROUTES = {("GET", "/api/v1/health"), ("POST", "/api/v1/auth/login"),
                 ("POST", "/api/v1/auth/password-help"),  # for people who can't sign in
                 ("GET", "/api/v1/fhir/metadata"),  # what the FHIR server can do; no records
                 ("GET", "/api/v1/health/live"), ("GET", "/api/v1/health/ready")}  # IHSA 2.0 Phase 6 probes
# IHSA 2.0 Phase 10: no bearer token; the short-lived signed link is the credential, and the service re-checks
# the signer's sign-in and access on every use (tests/api/test_ihsa2_phase10_downloads.py).
SIGNED_LINK_ROUTES = {("GET", "/api/v1/documents/download/{token}")}


def _flatten(dependant):
    for dep in dependant.dependencies:
        yield dep.call
        yield from _flatten(dep)


def _walk(routes, prefix=""):
    # FastAPI >= 0.16x wraps included routers instead of copying their routes onto the app.
    for route in routes:
        if isinstance(route, APIRoute):
            yield prefix + route.path, route
        elif hasattr(route, "original_router"):
            yield from _walk(route.original_router.routes, prefix + route.include_context.prefix)


def _api_routes(app):
    routes = list(_walk(app.routes))
    assert routes, "route discovery found nothing; FastAPI internals changed"
    return routes


def test_all_routes_use_the_versioned_prefix(app):
    assert all(path.startswith("/api/v1/") for path, _ in _api_routes(app))


def test_implemented_routes_match_the_contract(app):
    implemented = {(m, path) for path, r in _api_routes(app) for m in r.methods}
    assert implemented == PUBLIC_ROUTES | SIGNED_LINK_ROUTES | {
        ("GET", "/api/v1/claim-processing/{claim_number}/record.pdf"),
        ("GET", "/api/v1/authorization-reviews/{auth_number}/record.pdf"),
        ("GET", "/api/v1/provider/claims/{claim_number}/record.pdf"),
        ("GET", "/api/v1/provider/authorizations/{auth_number}/record.pdf"),
        ("POST", "/api/v1/provider/bill-reading"),
        ("POST", "/api/v1/auth/logout"), ("GET", "/api/v1/auth/me"), ("GET", "/api/v1/claims"),
        ("GET", "/api/v1/claims/{claim_number}"), ("GET", "/api/v1/benefits/{plan_code}"),
        ("POST", "/api/v1/chat"), ("GET", "/api/v1/chat/sessions"), ("GET", "/api/v1/chat/sessions/{session_id}"),
        ("POST", "/api/v1/support-cases"), ("GET", "/api/v1/support-cases"),
        ("GET", "/api/v1/support-cases/{case_id}"), ("GET", "/api/v1/authorization/requirements/{procedure_code}"),
        ("POST", "/api/v1/documents"), ("GET", "/api/v1/documents"), ("GET", "/api/v1/documents/{document_id}"),
        ("POST", "/api/v1/documents/{document_id}/analyze"), ("GET", "/api/v1/documents/{document_id}/text"),
        ("GET", "/api/v1/authorization/requirement-sets"),
        ("POST", "/api/v1/authorization/readiness"), ("GET", "/api/v1/authorization/checklists"),
        ("GET", "/api/v1/authorization/checklists/{checklist_id}"),
        ("PATCH", "/api/v1/support-cases/{case_id}"), ("GET", "/api/v1/admin/metrics"),
        ("GET", "/api/v1/admin/audit-events"), ("GET", "/api/v1/admin/knowledge-gaps"),
        ("GET", "/api/v1/admin/support-agents"), ("GET", "/api/v1/admin/users"),
        ("GET", "/api/v1/admin/users/options"), ("POST", "/api/v1/admin/users"),
        ("POST", "/api/v1/chat/messages/{message_id}/feedback"),
        ("POST", "/api/v1/chat/messages/{message_id}/translate"),
        ("GET", "/api/v1/knowledge/documents"), ("GET", "/api/v1/knowledge/documents/{document_id}"),
        # IHSA 2.0 Phase 3 document review queue
        ("GET", "/api/v1/document-reviews"), ("POST", "/api/v1/document-reviews/{item_id}/decision"),
        # IHSA 2.0 Phase 4 readiness item review
        ("GET", "/api/v1/authorization/review-queue"),
        ("POST", "/api/v1/authorization/checklists/{checklist_id}/items/{requirement_code}/review"),
        # IHSA 2.0 Phase 5 filtered search and policy version comparison
        ("GET", "/api/v1/knowledge/search"), ("GET", "/api/v1/knowledge/versions"),
        ("GET", "/api/v1/knowledge/versions/{document_key}/compare"),
        # IHSA 2.0 Phase 6 monitoring
        ("GET", "/api/v1/metrics"), ("GET", "/api/v1/admin/operations"),
        # IHSA 2.0 Phase 9: staff aids and support-operations analytics.
        ("GET", "/api/v1/support-cases/{case_id}/handoff"), ("GET", "/api/v1/support-cases/{case_id}/similar"),
        ("GET", "/api/v1/admin/support-operations"),
        # IHSA 2.0 Phase 10: explanations and download links.
        ("GET", "/api/v1/chat/messages/{message_id}/explanation"),
        # IHSA 2.0 Phase 12: voice input.
        ("GET", "/api/v1/chat/speech"), ("POST", "/api/v1/chat/transcriptions"),
        ("GET", "/api/v1/authorization/checklists/{checklist_id}/items/{requirement_code}/explanation"),
        ("POST", "/api/v1/documents/{document_id}/download-link"),
        # Denial Explanation Assistant, Phase 2: denial notice intake.
        ("POST", "/api/v1/denials"), ("GET", "/api/v1/denials"), ("GET", "/api/v1/denials/{denial_id}"),
        ("DELETE", "/api/v1/denials/{denial_id}"), ("POST", "/api/v1/denials/{denial_id}/details"),
        ("POST", "/api/v1/denials/{denial_id}/reprocess"), ("POST", "/api/v1/denials/{denial_id}/support-case"),
        ("POST", "/api/v1/denials/{denial_id}/related-documents"),
        ("DELETE", "/api/v1/denials/{denial_id}/related-documents/{document_id}"),
        ("POST", "/api/v1/denials/{denial_id}/evidence"), ("GET", "/api/v1/denials/{denial_id}/evidence"),
        ("GET", "/api/v1/denials/{denial_id}/classification"),
        ("POST", "/api/v1/denials/{denial_id}/explanation"), ("GET", "/api/v1/denials/{denial_id}/explanation"),
        ("POST", "/api/v1/denials/{denial_id}/explanation/questions"),
        ("GET", "/api/v1/denials/{denial_id}/explanation/questions"),
        ("POST", "/api/v1/denials/{denial_id}/explanation/escalate"),
        # Denial Explanation Assistant, Phase 6: human review.
        ("GET", "/api/v1/denial-reviews"), ("GET", "/api/v1/denials/{denial_id}/review"),
        ("POST", "/api/v1/denials/{denial_id}/review/fields"),
        ("POST", "/api/v1/denials/{denial_id}/review/information-request"),
        ("POST", "/api/v1/denials/{denial_id}/review/explanation"),
        # Denial Explanation Assistant, Phase 5: upload limits and the plan document behind a source.
        ("GET", "/api/v1/documents/upload-options"),
        ("GET", "/api/v1/denials/{denial_id}/cited-documents/{document_id}"),
        # Exchange in the health standard format (HL7 FHIR R4).
        *(("GET", f"/api/v1/fhir/{kind}/{{key}}") for kind in (
            "Patient", "Coverage", "Organization", "Claim", "ClaimResponse", "ExplanationOfBenefit")),
        *(("GET", f"/api/v1/fhir/{kind}") for kind in ("Claim", "ClaimResponse", "ExplanationOfBenefit")),
        ("GET", "/api/v1/fhir/Patient/{key}/$everything"),
        ("POST", "/api/v1/fhir/Claim"), ("POST", "/api/v1/fhir/Claim/$validate"),
        ("GET", "/api/v1/admin/policies"), ("POST", "/api/v1/admin/policies/reindex"),
        # Claim operations: submission by the provider, decisions by the insurer, history for the member.
        ("POST", "/api/v1/provider/eligibility"), ("POST", "/api/v1/provider/claims"),
        ("GET", "/api/v1/provider/claims"), ("GET", "/api/v1/provider/claims/{claim_number}"),
        ("POST", "/api/v1/provider/claims/{claim_number}/information"),
        ("GET", "/api/v1/claim-processing"), ("GET", "/api/v1/claim-processing/{claim_number}"),
        ("POST", "/api/v1/claim-processing/{claim_number}/decision"),
        ("GET", "/api/v1/claims/{claim_number}/history"), ("GET", "/api/v1/claims/records.pdf"),
        ("GET", "/api/v1/claims/{claim_number}/record.pdf"),
        ("GET", "/api/v1/my-authorizations/{auth_number}/record.pdf"),
        # Prior authorization requests, decisions and the member's view.
        ("POST", "/api/v1/provider/authorizations"), ("GET", "/api/v1/provider/authorizations"),
        ("GET", "/api/v1/provider/authorizations/{auth_number}"),
        ("POST", "/api/v1/provider/authorizations/{auth_number}/information"),
        ("POST", "/api/v1/provider/authorizations/{auth_number}/cancel"),
        ("GET", "/api/v1/authorization-reviews"), ("GET", "/api/v1/authorization-reviews/{auth_number}"),
        ("POST", "/api/v1/authorization-reviews/{auth_number}/decision"), ("GET", "/api/v1/my-authorizations"),
        # Appeals against a denied claim.
        ("POST", "/api/v1/appeals"), ("GET", "/api/v1/appeals"),
        ("POST", "/api/v1/appeals/{appeal_number}/information"), ("POST", "/api/v1/appeals/{appeal_number}/withdraw"),
        ("GET", "/api/v1/appeal-reviews"), ("GET", "/api/v1/appeal-reviews/{appeal_number}"),
        ("POST", "/api/v1/appeal-reviews/{appeal_number}/decision"),
        # Correcting and cancelling a claim, and the bills a member sends in themselves.
        ("POST", "/api/v1/provider/claims/{claim_number}/correction"),
        ("POST", "/api/v1/provider/claims/{claim_number}/cancellation"),
        ("GET", "/api/v1/member/eligibility"), ("POST", "/api/v1/member/claims"),
        ("POST", "/api/v1/member/claims/{claim_number}/information"),
        ("POST", "/api/v1/member/claims/{claim_number}/correction"),
        ("POST", "/api/v1/member/claims/{claim_number}/cancellation"),
        # Notifications of the signed-in user.
        # Own password and two-step sign-in; blocking and resetting by an administrator.
        ("POST", "/api/v1/auth/password"), ("POST", "/api/v1/auth/two-step/setup"),
        ("POST", "/api/v1/auth/two-step/confirm"), ("POST", "/api/v1/auth/two-step/stop"),
        ("POST", "/api/v1/admin/users/{user_id}/access"), ("POST", "/api/v1/admin/users/{user_id}/password-reset"),
        ("GET", "/api/v1/notifications"), ("POST", "/api/v1/notifications/read"),
    }


def test_every_non_public_route_requires_authentication(app):
    """Route inventory (NFR-001/SEC-02): a new route without an auth dependency fails this test."""
    checked = 0
    for path, route in _api_routes(app):
        for method in route.methods:
            if (method, path) in PUBLIC_ROUTES | SIGNED_LINK_ROUTES:
                continue
            assert get_current_principal in set(_flatten(route.dependant)), f"{method} {path} lacks auth"
            checked += 1
    assert checked == 136


def test_openapi_documents_the_response_schemas(client):
    spec = client.get("/api/v1/openapi.json").json()
    for name in ("HealthResponse", "LoginResponse", "MeResponse", "ClaimDetail", "ClaimPage",
                 "BenefitsResponse", "ErrorResponse", "CaseDetail", "CasePage", "RequirementSetResponse"):
        assert name in spec["components"]["schemas"]
    assert "/api/v1/claims/{claim_number}" in spec["paths"]


def test_unknown_route_uses_standard_error_format(client):
    from tests.helpers import assert_error

    assert_error(client.get("/api/v1/does-not-exist"), 404, "RESOURCE_NOT_FOUND")
