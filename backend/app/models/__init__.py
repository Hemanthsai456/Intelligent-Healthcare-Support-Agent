"""Importing this package registers every model on Base.metadata (used by Alembic)."""

from app.models.appeal import ClaimAppeal, ClaimAppealDocument, ClaimAppealEvent
from app.models.audit_log import AuditLog, RevokedToken
from app.models.authorization import (
    ClaimDocument,
    PriorAuthorization,
    PriorAuthorizationDocument,
    PriorAuthorizationEvent,
)
from app.models.claim import Claim, ClaimEvent
from app.models.conversation import ConversationMessage, ConversationSession, MessageCitation, UserFeedback
from app.models.denial import (
    DenialAnalysis,
    DenialCorrection,
    DenialEvidencePackage,
    DenialExplanation,
    DenialNotice,
    DenialRelatedDocument,
    DenialReviewEntry,
    DenialStatement,
)
from app.models.document import (
    AuthorizationChecklist,
    AuthorizationChecklistItem,
    ChecklistDocument,
    ChecklistEvidenceLink,
    ChecklistItemReview,
    DocumentProcessingJob,
    DocumentReviewItem,
    ExtractedField,
    UploadedDocument,
)
from app.models.jobs import BackgroundJob, WorkerHeartbeat
from app.models.knowledge import DocumentChunk, KnowledgeDocument
from app.models.member import Member
from app.models.notification import Notification
from app.models.organization import Organization
from app.models.plan import Plan, PlanBenefit
from app.models.support import (
    PaRequirement,
    PaRequirementSet,
    SupportCase,
    SupportCaseDocument,
    SupportCaseEvent,
    ToolInvocation,
)
from app.models.user import User

__all__ = [
    "AuditLog", "AuthorizationChecklist", "BackgroundJob", "WorkerHeartbeat", "AuthorizationChecklistItem",
    "ChecklistDocument",
    "ChecklistEvidenceLink", "ChecklistItemReview", "Claim", "ClaimAppeal", "ClaimAppealDocument", "ClaimAppealEvent",
    "ClaimDocument", "Notification", "ClaimEvent",
    "PriorAuthorization", "PriorAuthorizationDocument", "PriorAuthorizationEvent",
    "ConversationMessage", "ConversationSession", "DocumentChunk", "DocumentProcessingJob", "DocumentReviewItem",
    "DenialAnalysis", "DenialCorrection", "DenialEvidencePackage", "DenialExplanation", "DenialNotice",
    "DenialRelatedDocument", "DenialReviewEntry", "DenialStatement", "ExtractedField",
    "KnowledgeDocument", "Member", "MessageCitation", "Organization", "PaRequirement", "PaRequirementSet", "Plan",
    "PlanBenefit", "RevokedToken", "SupportCase", "SupportCaseDocument", "SupportCaseEvent", "ToolInvocation",
    "UploadedDocument", "User", "UserFeedback",
]