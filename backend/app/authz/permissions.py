"""Role → permission map (doc 03 §2.1). The only place where role capabilities are defined."""

from enum import StrEnum

from app.models.enums import Role


class Permission(StrEnum):
    CHAT_USE = "chat:use"
    KNOWLEDGE_READ = "knowledge:read"
    CLAIMS_READ_OWN = "claims:read:own"
    CLAIMS_READ_CASE_LINKED = "claims:read:case_linked"
    CLAIMS_SUBMIT = "claims:submit"  # provider: submit and follow the claims of its own organization
    CLAIMS_SUBMIT_OWN = "claims:submit:own"  # member: a bill they paid themselves
    CLAIMS_PROCESS = "claims:process"  # insurer: work the claim queue
    AUTHORIZATIONS_REQUEST = "authorizations:request"  # provider
    AUTHORIZATIONS_DECIDE = "authorizations:decide"  # insurer
    AUTHORIZATIONS_READ_OWN = "authorizations:read:own"  # member
    APPEALS_FILE = "appeals:file"  # member, provider
    APPEALS_DECIDE = "appeals:decide"  # insurer
    BENEFITS_READ_OWN = "benefits:read:own"
    BENEFITS_READ_ANY = "benefits:read:any"
    REQUIREMENTS_READ = "requirements:read"
    DOCUMENTS_UPLOAD = "documents:upload"
    DOCUMENTS_READ_OWN = "documents:read:own"
    DOCUMENTS_READ_CASE_LINKED = "documents:read:case_linked"
    DOCUMENTS_REVIEW_CASE_LINKED = "documents:review:case_linked"  # IHSA 2.0 Phase 3 review queue
    DOCUMENTS_READ_ATTACHED = "documents:read:attached"  # insurer: only files attached to a claim or request
    READINESS_CREATE = "readiness:create"
    READINESS_READ_OWN = "readiness:read:own"
    READINESS_READ_CASE_LINKED = "readiness:read:case_linked"
    READINESS_REVIEW_CASE_LINKED = "readiness:review:case_linked"  # IHSA 2.0 Phase 4 item review
    CASES_CREATE = "cases:create"
    CASES_READ_OWN = "cases:read:own"
    CASES_UPDATE_OWN = "cases:update:own"
    CASES_READ_QUEUE = "cases:read:queue"
    CASES_READ_ASSIGNED = "cases:read:assigned"
    CASES_UPDATE_ASSIGNED = "cases:update:assigned"
    CASES_ASSIGN_SELF = "cases:assign:self"
    CASES_READ_METADATA_ALL = "cases:read:metadata_all"
    CASES_ASSIGN_ANY = "cases:assign:any"
    METRICS_READ = "metrics:read"
    KNOWLEDGE_GAPS_READ = "knowledge_gaps:read"
    POLICY_CHANGES_READ = "policy_changes:read"  # IHSA 2.0 Phase 5: compare document versions
    AUDIT_READ = "audit:read"
    FEEDBACK_CREATE = "feedback:create"
    CONFIG_MANAGE = "config:manage"
    USERS_MANAGE = "users:manage"


P = Permission

ROLE_PERMISSIONS: dict[Role, frozenset[Permission]] = {
    Role.MEMBER: frozenset({
        P.CHAT_USE, P.KNOWLEDGE_READ, P.CLAIMS_READ_OWN, P.BENEFITS_READ_OWN, P.REQUIREMENTS_READ,
        P.DOCUMENTS_UPLOAD, P.DOCUMENTS_READ_OWN, P.CASES_CREATE, P.CASES_READ_OWN, P.CASES_UPDATE_OWN,
        P.FEEDBACK_CREATE, P.AUTHORIZATIONS_READ_OWN, P.APPEALS_FILE, P.CLAIMS_SUBMIT_OWN,
    }),
    Role.PROVIDER: frozenset({
        P.CHAT_USE, P.KNOWLEDGE_READ, P.BENEFITS_READ_ANY, P.REQUIREMENTS_READ, P.DOCUMENTS_UPLOAD,
        P.DOCUMENTS_READ_OWN, P.READINESS_CREATE, P.READINESS_READ_OWN, P.CASES_CREATE, P.CASES_READ_OWN,
        P.CASES_UPDATE_OWN, P.FEEDBACK_CREATE, P.POLICY_CHANGES_READ, P.CLAIMS_SUBMIT,
        P.AUTHORIZATIONS_REQUEST, P.APPEALS_FILE,
    }),
    Role.SUPPORT_AGENT: frozenset({
        P.CHAT_USE, P.KNOWLEDGE_READ, P.CLAIMS_READ_CASE_LINKED, P.BENEFITS_READ_ANY, P.REQUIREMENTS_READ,
        P.DOCUMENTS_READ_CASE_LINKED, P.DOCUMENTS_REVIEW_CASE_LINKED, P.READINESS_READ_CASE_LINKED,
        P.READINESS_REVIEW_CASE_LINKED,
        P.CASES_READ_QUEUE,
        P.CASES_READ_ASSIGNED, P.CASES_UPDATE_ASSIGNED, P.CASES_ASSIGN_SELF, P.FEEDBACK_CREATE,
        P.POLICY_CHANGES_READ,
    }),
    # No assistant: the insurer's staff see claims, requests, the files attached to them, and plan benefits.
    Role.CLAIMS_PROCESSOR: frozenset({
        P.CLAIMS_PROCESS, P.AUTHORIZATIONS_DECIDE, P.APPEALS_DECIDE, P.DOCUMENTS_READ_ATTACHED,
        P.BENEFITS_READ_ANY,
    }),
    Role.ADMIN: frozenset({
        P.CHAT_USE, P.KNOWLEDGE_READ, P.BENEFITS_READ_ANY, P.REQUIREMENTS_READ, P.CASES_READ_METADATA_ALL,
        P.CASES_ASSIGN_ANY, P.METRICS_READ, P.KNOWLEDGE_GAPS_READ, P.AUDIT_READ, P.FEEDBACK_CREATE,
        P.CONFIG_MANAGE, P.USERS_MANAGE, P.POLICY_CHANGES_READ,
    }),
}


def permissions_for(role: str) -> frozenset[Permission]:
    try:
        return ROLE_PERMISSIONS[Role(role)]
    except ValueError:
        return frozenset()  # unknown role: deny everything
