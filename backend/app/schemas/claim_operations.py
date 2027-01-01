"""Claim submission (providers), processing (the insurer's staff) and the member's claim history."""

from datetime import date
from decimal import Decimal
from typing import Annotated, Literal, Self
from uuid import UUID

from pydantic import AfterValidator, Field, model_validator

from app.models.enums import ClaimStatus
from app.schemas.claim import ClaimSummary
from app.schemas.common import DATA_ENVIRONMENT, ApiModel, DataEnvironment, RequestModel, UtcDatetime

MEMBER_NUMBER_PATTERN = r"^SYN-M-\d{6}$"
PRIOR_AUTH_PATTERN = r"^SYN-AUTH-\d{4}-\d{4,6}$"
Money = Annotated[Decimal, Field(ge=0, max_digits=10, decimal_places=2)]
Note = Annotated[str, Field(min_length=5, max_length=500)]


def _unique(ids: list[UUID]) -> list[UUID]:
    if len(set(ids)) != len(ids):
        raise ValueError("documents must not repeat")
    return ids


DocumentIds = Annotated[list[UUID], Field(max_length=10), AfterValidator(_unique)]

ClaimAction = Literal["START", "REQUEST_INFORMATION", "PAY", "DENY"]
InfoCode = Literal["PI-01", "PI-02", "PI-03"]
DenialCode = Literal["DN-01", "DN-02", "DN-03", "DN-04", "DN-05"]


class EligibilityRequest(RequestModel):
    member_number: str = Field(pattern=MEMBER_NUMBER_PATTERN)
    service_date: date


class EligibleService(ApiModel):
    service_name: str
    benefit_category: str
    prior_auth_required: bool
    in_network_cost_share: str | None


class ValidAuthorization(ApiModel):
    auth_number: str
    service_name: str


class AttachedDocument(ApiModel):
    document_id: UUID
    original_filename: str
    mime_type: str
    size_bytes: int
    attached_at: UtcDatetime
    available: bool


class EligibilityResult(ApiModel):
    member_number: str
    service_date: date
    covered: bool
    reason: str | None
    plan_code: str
    plan_name: str
    services: list[EligibleService]
    authorizations: list[ValidAuthorization]  # my organization's approvals valid on this date
    data_environment: DataEnvironment = DATA_ENVIRONMENT


class SubmitClaimRequest(RequestModel):
    member_number: str = Field(pattern=MEMBER_NUMBER_PATTERN)
    service_date: date
    service_name: str = Field(min_length=2, max_length=150)
    billed_amount: Decimal = Field(gt=0, max_digits=10, decimal_places=2)
    prior_auth_number: str | None = Field(default=None, pattern=PRIOR_AUTH_PATTERN)
    document_ids: DocumentIds = []


class BillReadingRequest(RequestModel):
    document_id: UUID


class BillReading(ApiModel):
    """What a bill says, to fill in the claim form. Empty where the bill is silent, unclear or contradicts itself.
    Nothing is saved: the clinic checks it and sends the claim."""

    member_number: str | None
    service_date: date | None
    service_name: str | None
    billed_amount: Decimal | None
    prior_auth_number: str | None
    readable: bool = Field(description="False when no text could be read from the file")
    data_environment: DataEnvironment = DATA_ENVIRONMENT


CareProvider = Annotated[str, Field(min_length=2, max_length=150)]


class MemberClaimRequest(RequestModel):
    """A bill the member paid themselves. The member comes from the token, never from the request."""

    service_date: date
    service_name: str = Field(min_length=2, max_length=150)
    care_provider_name: CareProvider
    billed_amount: Decimal = Field(gt=0, max_digits=10, decimal_places=2)
    prior_auth_number: str | None = Field(default=None, pattern=PRIOR_AUTH_PATTERN)
    document_ids: DocumentIds = []


class CorrectClaimRequest(RequestModel):
    """The claim as it should be. `care_provider_name` belongs to a member's claim only."""

    version: int = Field(ge=1)
    service_date: date
    service_name: str = Field(min_length=2, max_length=150)
    care_provider_name: CareProvider | None = None
    billed_amount: Decimal = Field(gt=0, max_digits=10, decimal_places=2)
    prior_auth_number: str | None = Field(default=None, pattern=PRIOR_AUTH_PATTERN)
    reason: Note
    document_ids: DocumentIds = []


class CancelClaimRequest(RequestModel):
    version: int = Field(ge=1)


class ProvideInformationRequest(RequestModel):
    version: int = Field(ge=1)
    message: Note
    document_ids: DocumentIds = []


class ClaimDecisionRequest(RequestModel):
    version: int = Field(ge=1)
    action: ClaimAction
    reason_code: InfoCode | DenialCode | None = None
    message: Note | None = None
    allowed_amount: Money | None = None
    member_responsibility: Money | None = None

    @model_validator(mode="after")
    def _complete(self) -> Self:
        prefix = {"REQUEST_INFORMATION": "PI", "DENY": "DN"}.get(self.action)
        if prefix:
            if not self.reason_code or not self.reason_code.startswith(prefix):
                raise ValueError("choose a reason that fits this action")
            if not self.message:
                raise ValueError("explain what is needed or why")
        elif self.reason_code:
            raise ValueError("this action takes no reason code")
        amounts = (self.allowed_amount, self.member_responsibility)
        if self.action == "PAY":
            if None in amounts:
                raise ValueError("payment needs the allowed amount and the member's share")
            if self.member_responsibility > self.allowed_amount:
                raise ValueError("the member's share can't be more than the allowed amount")
        elif any(a is not None for a in amounts):
            raise ValueError("only a payment takes amounts")
        return self


class ClaimChange(ApiModel):
    field: Literal["service_date", "service_name", "care_provider_name", "billed_amount", "prior_auth_number"]
    before: str | None
    after: str | None


SubmitterAction = Literal["PROVIDE_INFORMATION", "CORRECT", "CANCEL"]


class ClaimEventOut(ApiModel):
    event_type: str
    to_status: ClaimStatus
    actor: Literal["PROVIDER", "MEMBER", "INSURER"]
    note: str | None
    changes: list[ClaimChange]
    created_at: UtcDatetime


class ClaimAmounts(ApiModel):
    billed: Decimal | None
    allowed: Decimal | None
    plan_paid: Decimal | None
    member_responsibility: Decimal | None


class ClaimHistory(ApiModel):
    """What the member sees next to the claim: each step, the amounts once it is paid, and what they can do.

    The files and actions are filled only for a claim the member sent."""

    claim_number: str
    status: ClaimStatus
    filed_by: Literal["PROVIDER", "MEMBER"]
    version: int
    service_name: str | None
    prior_auth_number: str | None
    documents: list[AttachedDocument]
    allowed_actions: list[SubmitterAction]
    amounts: ClaimAmounts
    events: list[ClaimEventOut]
    data_environment: DataEnvironment = DATA_ENVIRONMENT


class StaffClaim(ClaimSummary):
    member_number: str
    service_name: str | None
    billed_amount: Decimal | None
    version: int


class StaffClaimPage(ApiModel):
    items: list[StaffClaim]
    has_more: bool
    data_environment: DataEnvironment = DATA_ENVIRONMENT


class ClaimCheck(ApiModel):
    """A fact read from the records. It never decides anything: the processor does."""

    label: str
    passed: bool
    detail: str


class StaffClaimDetail(StaffClaim):
    status_description: str | None
    prior_auth_number: str | None
    amounts: ClaimAmounts
    events: list[ClaimEventOut]
    checks: list[ClaimCheck]
    documents: list[AttachedDocument]
    allowed_actions: list[ClaimAction | SubmitterAction]
    data_environment: DataEnvironment = DATA_ENVIRONMENT
