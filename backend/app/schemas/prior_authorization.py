"""Prior authorization requests (providers), decisions (the insurer's staff) and the member's view."""

from datetime import date
from typing import Literal, Self

from pydantic import Field, model_validator

from app.models.enums import AuthorizationStatus
from app.schemas.claim_operations import (
    MEMBER_NUMBER_PATTERN,
    AttachedDocument,
    ClaimCheck,
    DocumentIds,
    Note,
)
from app.schemas.common import DATA_ENVIRONMENT, ApiModel, DataEnvironment, RequestModel, UtcDatetime

AUTH_NUMBER_PATTERN = r"^SYN-AUTH-\d{4}-\d{6}$"
MAX_VALID_DAYS = 365
Urgency = Literal["STANDARD", "URGENT"]
DecisionAction = Literal["START", "REQUEST_INFORMATION", "APPROVE", "DENY"]
DenialCode = Literal["AD-01", "AD-02", "AD-03", "AD-04"]


class SubmitAuthorizationRequest(RequestModel):
    member_number: str = Field(pattern=MEMBER_NUMBER_PATTERN)
    service_date: date
    service_name: str = Field(min_length=2, max_length=150)
    urgency: Urgency = "STANDARD"
    justification: str = Field(min_length=10, max_length=1000)
    document_ids: DocumentIds = Field(min_length=1)


class AuthorizationReplyRequest(RequestModel):
    version: int = Field(ge=1)
    message: Note
    document_ids: DocumentIds = []


class CancelAuthorizationRequest(RequestModel):
    version: int = Field(ge=1)


class AuthorizationDecisionRequest(RequestModel):
    version: int = Field(ge=1)
    action: DecisionAction
    reason_code: DenialCode | None = None
    message: Note | None = None
    valid_from: date | None = None
    valid_to: date | None = None

    @model_validator(mode="after")
    def _complete(self) -> Self:
        if (self.reason_code is not None) != (self.action == "DENY"):
            raise ValueError("a denial needs a reason, and only a denial takes one")
        if self.action in ("DENY", "REQUEST_INFORMATION") and not self.message:
            raise ValueError("explain what is needed or why")
        period = (self.valid_from, self.valid_to)
        if self.action == "APPROVE":
            if self.valid_from is None or self.valid_to is None:
                raise ValueError("an approval needs its first and last day")
            if not 0 <= (self.valid_to - self.valid_from).days <= MAX_VALID_DAYS:
                raise ValueError(f"the period must end after it starts and last at most {MAX_VALID_DAYS} days")
        elif any(period):
            raise ValueError("only an approval takes a period")
        return self


class AuthorizationEventOut(ApiModel):
    event_type: str
    to_status: AuthorizationStatus
    actor: Literal["PROVIDER", "INSURER"]
    note: str | None
    created_at: UtcDatetime


class AuthorizationSummary(ApiModel):
    auth_number: str
    member_number: str
    plan_code: str
    provider_name: str
    service_name: str
    service_date: date
    urgency: Urgency
    status: AuthorizationStatus
    status_description: str
    valid_from: date | None
    valid_to: date | None
    created_at: UtcDatetime
    last_status_change_at: UtcDatetime
    version: int


class AuthorizationPage(ApiModel):
    items: list[AuthorizationSummary]
    has_more: bool
    data_environment: DataEnvironment = DATA_ENVIRONMENT


class AuthorizationDetail(AuthorizationSummary):
    justification: str
    documents: list[AttachedDocument]
    events: list[AuthorizationEventOut]
    checks: list[ClaimCheck]
    allowed_actions: list[DecisionAction | Literal["PROVIDE_INFORMATION", "CANCEL"]]
    data_environment: DataEnvironment = DATA_ENVIRONMENT


class MemberAuthorization(ApiModel):
    """The member sees the result and the insurer's messages, not the provider's notes or files."""

    auth_number: str
    provider_name: str
    service_name: str
    service_date: date
    status: AuthorizationStatus
    status_description: str
    valid_from: date | None
    valid_to: date | None
    last_status_change_at: UtcDatetime
    events: list[AuthorizationEventOut]


class MemberAuthorizations(ApiModel):
    items: list[MemberAuthorization]
    data_environment: DataEnvironment = DATA_ENVIRONMENT
