"""Authoritative enumeration values (doc 02 §3), shared by models, schemas and CHECK constraints."""

from enum import StrEnum


class Role(StrEnum):
    MEMBER = "MEMBER"
    PROVIDER = "PROVIDER"
    SUPPORT_AGENT = "SUPPORT_AGENT"
    CLAIMS_PROCESSOR = "CLAIMS_PROCESSOR"  # the simulated insurer's staff
    ADMIN = "ADMIN"


class AccountStatus(StrEnum):
    ACTIVE = "ACTIVE"
    DISABLED = "DISABLED"


class OrgType(StrEnum):
    PROVIDER_PRACTICE = "PROVIDER_PRACTICE"
    SUPPORT_CENTER = "SUPPORT_CENTER"
    INSURER = "INSURER"


class ClaimStatus(StrEnum):
    RECEIVED = "RECEIVED"
    UNDER_PROCESSING = "UNDER_PROCESSING"
    PENDING_INFORMATION = "PENDING_INFORMATION"
    PROCESSED_PAID = "PROCESSED_PAID"
    PROCESSED_DENIED = "PROCESSED_DENIED"
    CANCELLED = "CANCELLED"  # by whoever submitted it, before a decision


class ClaimEventType(StrEnum):
    SUBMITTED = "SUBMITTED"
    STARTED = "STARTED"
    INFORMATION_REQUESTED = "INFORMATION_REQUESTED"
    INFORMATION_PROVIDED = "INFORMATION_PROVIDED"
    PAID = "PAID"
    DENIED = "DENIED"
    APPEAL_OVERTURNED = "APPEAL_OVERTURNED"
    CORRECTED = "CORRECTED"
    CANCELLED = "CANCELLED"


class AuthorizationStatus(StrEnum):
    SUBMITTED = "SUBMITTED"
    IN_REVIEW = "IN_REVIEW"
    PENDING_INFORMATION = "PENDING_INFORMATION"
    APPROVED = "APPROVED"
    DENIED = "DENIED"
    CANCELLED = "CANCELLED"


class AuthorizationEventType(StrEnum):
    SUBMITTED = "SUBMITTED"
    STARTED = "STARTED"
    INFORMATION_REQUESTED = "INFORMATION_REQUESTED"
    INFORMATION_PROVIDED = "INFORMATION_PROVIDED"
    APPROVED = "APPROVED"
    DENIED = "DENIED"
    CANCELLED = "CANCELLED"


class AppealStatus(StrEnum):
    SUBMITTED = "SUBMITTED"
    IN_REVIEW = "IN_REVIEW"
    PENDING_INFORMATION = "PENDING_INFORMATION"
    OVERTURNED = "OVERTURNED"
    UPHELD = "UPHELD"
    WITHDRAWN = "WITHDRAWN"


class AppealEventType(StrEnum):
    SUBMITTED = "SUBMITTED"
    STARTED = "STARTED"
    INFORMATION_REQUESTED = "INFORMATION_REQUESTED"
    INFORMATION_PROVIDED = "INFORMATION_PROVIDED"
    OVERTURNED = "OVERTURNED"
    UPHELD = "UPHELD"
    WITHDRAWN = "WITHDRAWN"


class AuditOutcome(StrEnum):
    SUCCESS = "SUCCESS"
    DENIED = "DENIED"
    FAILURE = "FAILURE"


def sql_in(enum: type[StrEnum]) -> str:
    """Renders the value list for a CHECK (col IN (...)) constraint."""
    return ", ".join(f"'{member.value}'" for member in enum)
