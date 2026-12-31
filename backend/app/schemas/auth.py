from typing import Literal
from uuid import UUID

from pydantic import Field, field_validator

from app.schemas.common import ApiModel, RequestModel

CODE_PATTERN = r"^(\d{6}|[A-Za-z2-9]{5}-?[A-Za-z2-9]{5})$"


def _email(value: str) -> str:
    local, sep, domain = value.partition("@")
    if not sep or not local or "." not in domain or any(c.isspace() for c in value):
        raise ValueError("must be an email address")
    return value.lower()


class LoginRequest(RequestModel):
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=8, max_length=128)
    code: str | None = Field(default=None, pattern=CODE_PATTERN,
                             description="Two-step sign-in: the 6 digits from the app, or a recovery code.")

    @field_validator("email")
    @classmethod
    def _email_shape(cls, value: str) -> str:
        return _email(value)


class PasswordHelpRequest(RequestModel):
    email: str = Field(min_length=3, max_length=254)

    @field_validator("email")
    @classmethod
    def _email_shape(cls, value: str) -> str:
        return _email(value)


class ChangePasswordRequest(RequestModel):
    current_password: str = Field(min_length=8, max_length=128)
    new_password: str = Field(min_length=12, max_length=128)


class PasswordOnly(RequestModel):
    password: str = Field(min_length=8, max_length=128)


class ConfirmTwoStepRequest(RequestModel):
    code: str = Field(pattern=r"^\d{6}$")


class StopTwoStepRequest(PasswordOnly):
    code: str = Field(pattern=CODE_PATTERN)


class TwoStepSetup(ApiModel):
    secret: str = Field(description="For typing into the app by hand. Shown during setup only.")
    setup_uri: str
    qr_rows: list[str] = Field(description="The same as a QR code: rows of 0 and 1, where 1 is dark.")


class UserSummary(ApiModel):
    id: UUID
    display_name: str
    role: str


class LoginResponse(ApiModel):
    access_token: str
    token_type: Literal["bearer"] = "bearer"  # noqa: S105 - OAuth token type, not a secret
    expires_in: int
    user: UserSummary


class TwoStepEnabled(ApiModel):
    recovery_codes: list[str] = Field(description="Each works once, instead of the app. Shown only now.")
    session: LoginResponse


class OrganizationRef(ApiModel):
    id: UUID
    name: str


class MemberRef(ApiModel):
    member_number: str
    plan_code: str


class MeResponse(ApiModel):
    id: UUID
    display_name: str
    email: str
    role: str
    organization: OrganizationRef | None
    member: MemberRef | None
    permissions: list[str] = Field(description="For UI rendering only; the backend enforces access.")
    setup_pending: bool
    two_step_enabled: bool
    recovery_codes_left: int
