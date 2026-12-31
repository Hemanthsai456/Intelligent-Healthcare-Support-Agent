"""Appeals against a denied claim: filing, answering and deciding."""

from datetime import date
from typing import Literal, Self

from pydantic import Field, model_validator

from app.models.enums import AppealStatus
from app.schemas.claim_operations import AttachedDocument, DocumentIds, Money, Note, StaffClaimDetail
from app.schemas.common import DATA_ENVIRONMENT, ApiModel, DataEnvironment, RequestModel, UtcDatetime

APPEAL_NUMBER_PATTERN = r"^SYN-APL-\d{4}-\d{6}$"
CLAIM_NUMBER_PATTERN = r"^SYN-CLM-\d{4}-\d{6}$"
AppealAction = Literal["START", "REQUEST_INFORMATION", "OVERTURN", "UPHOLD"]
Party = Literal["MEMBER", "PROVIDER"]


class FileAppealRequest(RequestModel):
    claim_number: str = Field(pattern=CLAIM_NUMBER_PATTERN)
    reason: str = Field(min_length=10, max_length=1000)
    document_ids: DocumentIds = []


class AppealReplyRequest(RequestModel):
    version: int = Field(ge=1)
    message: Note
    document_ids: DocumentIds = []


class WithdrawAppealRequest(RequestModel):
    version: int = Field(ge=1)


class AppealDecisionRequest(RequestModel):
    version: int = Field(ge=1)
    action: AppealAction
    message: Note | None = None
    allowed_amount: Money | None = None
    member_responsibility: Money | None = None

    @model_validator(mode="after")
    def _complete(self) -> Self:
        if self.action != "START" and not self.message:
            raise ValueError("explain what is needed or why")
        if self.action == "OVERTURN":
            if self.allowed_amount is None or self.member_responsibility is None:
                raise ValueError("payment needs the allowed amount and the member's share")
            if self.member_responsibility > self.allowed_amount:
                raise ValueError("the member's share can't be more than the allowed amount")
        elif self.allowed_amount is not None or self.member_responsibility is not None:
            raise ValueError("only a payment takes amounts")
        return self


class AppealEventOut(ApiModel):
    event_type: str
    to_status: AppealStatus
    actor: Literal["MEMBER", "PROVIDER", "INSURER"]
    note: str | None
    created_at: UtcDatetime


class AppealSummary(ApiModel):
    appeal_number: str
    claim_number: str
    filed_by: Party
    member_number: str
    provider_name: str | None
    service_name: str | None
    service_date: date
    denial_description: str | None
    status: AppealStatus
    status_description: str
    created_at: UtcDatetime
    last_status_change_at: UtcDatetime
    version: int


class AppealPage(ApiModel):
    items: list[AppealSummary]
    has_more: bool
    data_environment: DataEnvironment = DATA_ENVIRONMENT


class AppealDetail(AppealSummary):
    """`reason` and `documents` are empty for the party that didn't file. `claim` is only for the insurer."""

    reason: str | None
    documents: list[AttachedDocument]
    events: list[AppealEventOut]
    claim: StaffClaimDetail | None
    notice: str | None  # why this processor can't decide it
    allowed_actions: list[AppealAction | Literal["PROVIDE_INFORMATION", "WITHDRAW"]]


class MyAppeals(ApiModel):
    items: list[AppealDetail]
    data_environment: DataEnvironment = DATA_ENVIRONMENT
