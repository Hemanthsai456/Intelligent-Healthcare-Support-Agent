"""Records as a PDF that anyone can read. For a member: plan, claims, appeals and prior authorizations, all
together or one claim or authorization by itself. For a clinic and the insurer: one claim or authorization.

It says what that person's pages say, in the same words (frontend: components/status.tsx, features/claims/parts.tsx),
and hides what they hide. The same records for another computer system are in fhir_service.everything.
"""

from __future__ import annotations

import io
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from html import escape
from threading import Lock

import pymupdf
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.authz.dependencies import Principal
from app.core.exceptions import NotFoundError
from app.models import Claim, ClaimAppeal, Member, PriorAuthorization, User
from app.models.enums import AuditOutcome
from app.schemas.appeal import AppealDetail
from app.schemas.claim_operations import StaffClaimDetail
from app.schemas.prior_authorization import AuthorizationDetail
from app.services import appeal_service, claim_operations_service, prior_authorization_service
from app.services.audit_service import AuditService

_CLAIM_STATUS = {
    "RECEIVED": ("Received", "The claim was received and is waiting to be processed."),
    "UNDER_PROCESSING": ("Under processing", "The claim is being processed."),
    "PENDING_INFORMATION": ("Pending information", "More information is needed before processing can continue."),
    "PROCESSED_PAID": ("Paid", "Processing finished and payment was issued."),
    "PROCESSED_DENIED": ("Denied", "Processing finished and the claim was not paid."),
    "CANCELLED": ("Cancelled", "The claim was cancelled before a decision. Nothing was paid or denied."),
}
_AUTHORIZATION_STATUS = {
    "SUBMITTED": ("Submitted", "The request was received and is waiting for review."),
    "IN_REVIEW": ("In review", "The insurer is reviewing the request."),
    "PENDING_INFORMATION": ("Pending information", "The insurer needs more information."),
    "APPROVED": ("Approved", "The insurer approved the service for the dates shown."),
    "DENIED": ("Denied", "The insurer did not approve the service."),
    "CANCELLED": ("Cancelled", "The provider cancelled the request."),
}
_APPEAL_STATUS = {
    "SUBMITTED": "The appeal was received and is waiting for review.",
    "IN_REVIEW": "The insurer is looking at the claim again.",
    "PENDING_INFORMATION": "The insurer needs more information.",
    "OVERTURNED": "The insurer changed its decision and paid the claim.",
    "UPHELD": "The insurer kept its decision.",
    "WITHDRAWN": "The appeal was taken back.",
}
_CLAIM_EVENT = {
    "SUBMITTED": "{who} submitted the claim",
    "STARTED": "Insurer started processing",
    "INFORMATION_REQUESTED": "Insurer asked for more information",
    "INFORMATION_PROVIDED": "{who} sent the information",
    "PAID": "Insurer paid the claim",
    "DENIED": "Insurer denied the claim",
    "APPEAL_OVERTURNED": "Insurer paid the claim after an appeal",
    "CORRECTED": "{who} corrected the claim",
    "CANCELLED": "{who} cancelled the claim",
}
_AUTHORIZATION_EVENT = {
    "SUBMITTED": "{who} sent the request",
    "STARTED": "Insurer started the review",
    "INFORMATION_REQUESTED": "Insurer asked for more information",
    "INFORMATION_PROVIDED": "{who} sent the information",
    "APPROVED": "Insurer approved the request",
    "DENIED": "Insurer denied the request",
    "CANCELLED": "{who} cancelled the request",
}
_APPEAL_EVENT = {
    "SUBMITTED": "{who} filed the appeal",
    "STARTED": "Insurer started the review",
    "INFORMATION_REQUESTED": "Insurer asked for more information",
    "INFORMATION_PROVIDED": "{who} sent the information",
    "OVERTURNED": "Insurer overturned the denial",
    "UPHELD": "Insurer kept the denial",
    "WITHDRAWN": "{who} withdrew the appeal",
}
_FIELDS = {"service_date": "Service date", "service_name": "Service", "care_provider_name": "Provider",
           "billed_amount": "Amount", "prior_auth_number": "Prior authorization"}
_TONE = {"PROCESSED_PAID": "good", "APPROVED": "good", "PROCESSED_DENIED": "bad", "DENIED": "bad",
         "PENDING_INFORMATION": "wait"}

_CSS = """
body { margin: 0; font-family: sans-serif; font-size: 10pt; color: #1b2733; line-height: 1.35; }
h1 { font-size: 20pt; color: #0b2545; margin: 0 0 2pt 0; }
h2 { font-size: 14pt; color: #0b2545; margin: 18pt 0 5pt 0; }
h3 { font-size: 11.5pt; color: #0a6e68; margin: 14pt 0 3pt 0; }
p { margin: 0 0 4pt 0; }
p.step { margin-left: 12pt; }
td, th { padding: 3pt 10pt 3pt 0; text-align: left; vertical-align: top; }
th { color: #51606f; font-size: 9pt; }
.quiet, .name { color: #51606f; }
.name, .line { white-space: nowrap; }
.good { color: #1a6b35; } .bad { color: #a61b1b; } .wait { color: #7a5200; }
"""
_PAGE = pymupdf.paper_rect("a4")
_BODY = _PAGE + (50, 48, -50, -62)
_ROWS = 12  # claims in one piece of the overview; with long service names it still fits on a page
_FOOTER = "IHSA prototype. Not a real insurance document."
_MUPDF = Lock()  # MuPDF isn't safe to use from two threads at once


class _Writer:
    """Turns values into text. Everything a person typed is escaped, so it can only ever be text."""

    def __init__(self, utc_offset: int, *, member: str = "You", clinic: str = "Your clinic") -> None:
        self.shift = timedelta(minutes=utc_offset)
        self.who = {"MEMBER": member, "PROVIDER": clinic}

    @staticmethod
    def day(value: date | None) -> str:
        return f"{value:%b} {value.day}, {value.year}" if value else "Not recorded"

    def moment(self, value: datetime) -> str:
        return self.day((value.astimezone(UTC) + self.shift).date())

    @staticmethod
    def money(value: Decimal | str | None) -> str:
        return "Not recorded" if value is None else f"${Decimal(value):,.2f}"

    @staticmethod
    def facts(rows: list[tuple[str, str | None]]) -> str:
        cells = "".join(f'<tr><td class="name">{escape(k)}</td><td>{escape(v)}</td></tr>'
                        for k, v in rows if v)
        return f"<table>{cells}</table>"

    @staticmethod
    def status(code: str, label: str) -> str:
        return f'<b class="{_TONE.get(code, "quiet")}">{escape(label)}</b>'

    def steps(self, texts: dict[str, str], events: list, none: str) -> list[str]:
        if not events:
            return [f'<p class="quiet">{none}</p>']
        out = []
        for number, e in enumerate(events, 1):
            who = self.who.get(e.actor, "Insurer")
            line = f'{number}. {self.moment(e.created_at)}: <b>{escape(texts[e.event_type].format(who=who))}</b>'
            for c in getattr(e, "changes", []):
                before, after = self.changed(c.field, c.before), self.changed(c.field, c.after)
                line += f"<br/>{_FIELDS[c.field]}: {before} to {after}"
            if e.note:
                line += f"<br/>Message: {escape(e.note)}"
            out.append(f'<p class="step">{line}</p>')
        return out

    def changed(self, field: str, value: str | None) -> str:
        if value is None:
            return "none"
        if field == "billed_amount":
            return self.money(value)
        return self.day(date.fromisoformat(value)) if field == "service_date" else escape(value)


def _denial(claim: Claim, events: list, appeals: list[AppealDetail]) -> str:
    """The denial in the words a denial letter uses, so that people and "Denial help" find the reason in it."""
    note = next((e.note for e in reversed(events) if e.event_type == "DENIED"), None)
    html = f"<p><b>Reason for denial:</b></p><p>{escape(claim.status_description or 'No reason was recorded.')}</p>"
    if claim.status_reason_code:
        html += f"<p>Reason code: {escape(claim.status_reason_code)}</p>"
    if note:
        html += f"<p>Message from the insurer: {escape(note)}</p>"
    if all(a.status == "WITHDRAWN" for a in appeals):
        html += ("<p><b>How to appeal:</b></p><p>Open this claim under My claims and choose Appeal this denial. "
                 "Someone who didn't deny the claim reviews it again. The claim record holds no last day to appeal, "
                 "so ask the plan.</p>")
    return html


def _claim(w: _Writer, db: Session, claim: Claim, appeals: list[AppealDetail], *, notice: bool = False) -> list[str]:
    """`notice`: the claim was denied and the document is the notice about it."""
    history = claim_operations_service._history(db, claim)
    denied_at = next((e.created_at for e in reversed(history.events) if e.event_type == "DENIED"),
                     claim.last_status_change_at)
    label, meaning = _CLAIM_STATUS[claim.status]
    paid = claim.allowed_amount is not None
    pieces = [f"<h3>Claim {claim.claim_number}</h3><p>{w.status(claim.status, label)}. {meaning}</p>" + w.facts([
        ("Notice date", w.moment(denied_at) if notice else None),
        ("Decision", "Denied" if notice else None),
        ("Service", claim.service_name or "Not recorded"),
        ("Provider", claim.provider_name or "Not recorded"),
        ("Date of service", w.day(claim.service_date)),
        ("Sent to the insurer", f"{w.day(claim.submission_date)}, by "
                                f"{'you' if claim.filed_by == 'MEMBER' else 'your clinic'}"),
        ("Prior authorization", claim.prior_auth_number),
        ("Billed", w.money(claim.billed_amount)),
        ("Allowed by the plan", w.money(claim.allowed_amount) if paid else None),
        ("The plan paid", w.money(claim.plan_paid_amount) if paid else None),
        ("Your share", w.money(claim.member_responsibility) if paid else None),
        ("The insurer's note", None if notice else claim.status_description),
    ]) + (_denial(claim, history.events, appeals) if notice else "")
        + "<p><b>What happened:</b></p>", *w.steps(_CLAIM_EVENT, history.events,
                                                 "No steps were recorded for this older claim.")]
    for a in appeals:
        pieces += [f"<p><b>Appeal {a.appeal_number}</b>: {_APPEAL_STATUS[a.status]}</p>"
                   + (f"<p>Your reason: {escape(a.reason)}</p>" if a.reason else ""),
                   *w.steps(_APPEAL_EVENT, a.events, "No steps were recorded.")]
    return pieces


def _authorization(w: _Writer, db: Session, row: PriorAuthorization) -> list[str]:
    label, meaning = _AUTHORIZATION_STATUS[row.status]
    valid = f"{w.day(row.valid_from)} to {w.day(row.valid_to)}" if row.valid_from else None
    return [f"<h3>Prior authorization {row.auth_number}</h3><p>{w.status(row.status, label)}. {meaning}</p>"
            + w.facts([("Service", row.service_name), ("Provider", row.provider_organization.name),
                       ("Planned date", w.day(row.service_date)), ("Valid", valid),
                       ("The insurer's note", row.status_description)])
            + "<p><b>What happened</b></p>",
            *w.steps(_AUTHORIZATION_EVENT, prior_authorization_service._events(db, row, for_member=True),
                     "No steps were recorded.")]


def _files(documents: list) -> str | None:
    return ", ".join(d.original_filename for d in documents) or None


def _staff_claim(w: _Writer, c: StaffClaimDetail) -> list[str]:
    label, meaning = _CLAIM_STATUS[c.status]
    a = c.amounts
    paid = a.allowed is not None
    return [f"<h3>Claim {c.claim_number}</h3><p>{w.status(c.status, label)}. {meaning}</p>" + w.facts([
        ("Member number", c.member_number), ("Plan", c.plan_code),
        ("Service", c.service_name or "Not recorded"), ("Provider", c.provider_name or "Not recorded"),
        ("Date of service", w.day(c.service_date)),
        ("Sent to the insurer", f"{w.day(c.submission_date)}, by the "
                                f"{'member' if c.filed_by == 'MEMBER' else 'provider'}"),
        ("Prior authorization", c.prior_auth_number or "None given"), ("Billed", w.money(a.billed)),
        ("Allowed by the plan", w.money(a.allowed) if paid else None),
        ("The plan paid", w.money(a.plan_paid) if paid else None),
        ("Member's share", w.money(a.member_responsibility) if paid else None),
        ("The insurer's note", c.status_description), ("Reason code", c.status_reason_code),
        ("Attached files", _files(c.documents)),
    ]) + "<p><b>What happened:</b></p>",
        *w.steps(_CLAIM_EVENT, c.events, "No steps were recorded for this older claim.")]


def _staff_authorization(w: _Writer, r: AuthorizationDetail) -> list[str]:
    label, meaning = _AUTHORIZATION_STATUS[r.status]
    return [f"<h3>Prior authorization {r.auth_number}</h3><p>{w.status(r.status, label)}. {meaning}</p>" + w.facts([
        ("Member number", r.member_number), ("Plan", r.plan_code), ("Service", r.service_name),
        ("Provider", r.provider_name), ("Planned date", w.day(r.service_date)),
        ("Urgent", "Yes" if r.urgency == "URGENT" else "No"),
        ("Valid", f"{w.day(r.valid_from)} to {w.day(r.valid_to)}" if r.valid_from else None),
        ("The insurer's note", r.status_description), ("Attached files", _files(r.documents)),
    ]) + f"<p><b>Why the service is needed:</b></p><p>{escape(r.justification)}</p><p><b>What happened:</b></p>",
        *w.steps(_AUTHORIZATION_EVENT, r.events, "No steps were recorded.")]


def _overview(w: _Writer, claims: list[Claim]) -> list[str]:
    def row(c: Claim) -> str:
        service = f"<td>{escape(c.service_name)}</td>" if c.service_name else '<td class="line">Not recorded</td>'
        return (f'<tr><td class="line">{c.claim_number}</td><td class="line">{w.day(c.service_date)}</td>{service}'
                f'<td class="line">{w.status(c.status, _CLAIM_STATUS[c.status][0])}</td>'
                f'<td class="line">{w.money(c.billed_amount)}</td></tr>')
    head = "<tr><th>Claim number</th><th>Service date</th><th>Service</th><th>Status</th><th>Billed</th></tr>"
    return [f"<table>{head}{''.join(row(c) for c in claims[n:n + _ROWS])}</table>"
            for n in range(0, len(claims), _ROWS)]


def _titled(title: str, blocks: list[list[str]]) -> list[list[str]]:
    """The title belongs to the first piece, so that it never stands alone at the foot of a page."""
    (first, *rest), *others = blocks
    return [[f"<h2>{title}</h2>{first}", *rest], *others]


def _render(blocks: list[list[str]], title: str, footer: str) -> bytes:
    """A block is a list of pieces. It stays on one page if it can; otherwise the page ends between two pieces.

    MuPDF never splits anything here: when it does, it can lose lines without saying so. Each piece is laid out with
    endless room, measured, and drawn where it fits."""
    endless = 100_000
    with _MUPDF:
        out = io.BytesIO()
        writer = pymupdf.DocumentWriter(out)
        device, top = writer.begin_page(_PAGE), _BODY.y0
        for block in blocks:
            stories = [pymupdf.Story(html, user_css=_CSS) for html in block]
            heights = []
            for story in stories:
                _, filled = story.place(pymupdf.Rect(_BODY.x0, 0, _BODY.x1, endless))
                heights.append(pymupdf.Rect(filled).y1)
                story.reset()
            together = sum(heights) <= _BODY.height
            for n, (story, height) in enumerate(zip(stories, heights, strict=True)):
                needed = sum(heights) if together and n == 0 else height
                if top > _BODY.y0 and top + needed > _BODY.y1:
                    writer.end_page()
                    device, top = writer.begin_page(_PAGE), _BODY.y0
                story.place(pymupdf.Rect(_BODY.x0, top, _BODY.x1, endless))
                story.draw(device)
                top += height
        writer.end_page()
        writer.close()
        with pymupdf.open(stream=out.getvalue(), filetype="pdf") as doc:
            for number, page in enumerate(doc, 1):
                page.insert_text((50, _PAGE.height - 34), footer, fontsize=8, color=(0.32, 0.38, 0.44))
                page.insert_text((_PAGE.width - 100, _PAGE.height - 34), f"Page {number} of {doc.page_count}",
                                 fontsize=8, color=(0.32, 0.38, 0.44))
            doc.set_metadata({"title": title})
            return doc.tobytes(garbage=3, deflate=True)


def _member(db: Session, principal: Principal) -> Member:
    member = None if principal.member_id is None else db.scalars(
        select(Member).options(joinedload(Member.plan)).where(Member.id == principal.member_id)).first()
    if member is None:
        raise NotFoundError()
    return member


def _head(w: _Writer, db: Session, principal: Principal, title: str) -> str:
    name = db.scalar(select(User.display_name).where(User.id == principal.user_id)) or "the reader"
    return f'<h1>{title}</h1><p class="quiet">Prepared for {escape(name)} on {w.moment(datetime.now(UTC))}</p>'


def _about(member: Member) -> list[tuple[str, str | None]]:
    return [("Member number", member.member_number), ("Plan", f"{member.plan.plan_name} ({member.plan.plan_code})")]


def _refuse(audit: AuditService, principal: Principal, kind: str, number: str) -> NotFoundError:
    audit.record("ACCESS_DENIED", AuditOutcome.DENIED, actor=principal, resource_type=kind, resource_ref=number,
                 reason_code="NOT_FOUND_OR_NOT_PERMITTED")
    return NotFoundError()


def _one(db: Session, audit: AuditService, principal: Principal, w: _Writer, member: Member, title: str, kind: str,
         number: str, pieces: list[str]) -> tuple[str, bytes]:
    first = _head(w, db, principal, title) + w.facts(_about(member))
    content = _render([[first], pieces], f"{title} {number}", _FOOTER)
    audit.record("RECORDS_DOWNLOADED", AuditOutcome.SUCCESS, actor=principal, resource_type=kind, resource_ref=number,
                 metadata={"result_count": 1})
    return f"{number}.pdf", content


def build_claim(db: Session, audit: AuditService, principal: Principal, number: str,
                utc_offset: int = 0) -> tuple[str, bytes]:
    """One of the member's claims with its appeals. For a denied claim it is the denial notice."""
    member, w = _member(db, principal), _Writer(utc_offset)
    claim = db.scalars(select(Claim).options(joinedload(Claim.provider_organization))
                       .where(Claim.claim_number == number, Claim.member_id == member.id)).first()
    if claim is None:
        raise _refuse(audit, principal, "claim", number)
    appeals = [appeal_service._detail(db, principal, row) for row in db.scalars(
        appeal_service._own_claims(appeal_service._query(), principal)
        .where(ClaimAppeal.claim_id == claim.id).order_by(ClaimAppeal.created_at))]
    notice = claim.status == "PROCESSED_DENIED"
    name, content = _one(db, audit, principal, w, member, "Notice of Claim Denial" if notice else "My claim", "claim",
                         number, _claim(w, db, claim, appeals, notice=notice))
    return (f"denial-notice-{name}" if notice else name), content  # not to be mixed up with an earlier download


def build_authorization(db: Session, audit: AuditService, principal: Principal, number: str,
                        utc_offset: int = 0) -> tuple[str, bytes]:
    """One prior authorization request about the member."""
    member, w = _member(db, principal), _Writer(utc_offset)
    row = db.scalars(prior_authorization_service._query().where(
        PriorAuthorization.auth_number == number, PriorAuthorization.member_id == member.id)).first()
    if row is None:
        raise _refuse(audit, principal, "prior_authorization", number)
    return _one(db, audit, principal, w, member, "My prior authorization", "prior_authorization", number,
                _authorization(w, db, row))


def _staff(db: Session, audit: AuditService, principal: Principal, w: _Writer, title: str, kind: str, number: str,
           pieces: list[str]) -> tuple[str, bytes]:
    content = _render([[_head(w, db, principal, title)], pieces], f"{title} {number}", _FOOTER)
    audit.record("RECORDS_DOWNLOADED", AuditOutcome.SUCCESS, actor=principal, resource_type=kind, resource_ref=number,
                 metadata={"result_count": 1})
    return f"{number}.pdf", content


def build_staff_claim(db: Session, audit: AuditService, principal: Principal, number: str,
                      utc_offset: int = 0) -> tuple[str, bytes]:
    """One claim as the clinic that sent it, or the insurer, sees it on the screen."""
    w = _Writer(utc_offset, member="Member", clinic="Provider")
    claim = claim_operations_service.get_claim(db, audit, principal, number)
    return _staff(db, audit, principal, w, "Claim record", "claim", number, _staff_claim(w, claim))


def build_staff_authorization(db: Session, audit: AuditService, principal: Principal, number: str,
                              utc_offset: int = 0) -> tuple[str, bytes]:
    """One prior authorization request as the clinic that sent it, or the insurer, sees it on the screen."""
    w = _Writer(utc_offset, member="Member", clinic="Provider")
    request = prior_authorization_service.get_request(db, audit, principal, number)
    return _staff(db, audit, principal, w, "Prior authorization record", "prior_authorization", number,
                  _staff_authorization(w, request))


def build(db: Session, audit: AuditService, principal: Principal, utc_offset: int = 0) -> tuple[str, bytes]:
    """File name and content. `utc_offset`: the reader's minutes ahead of UTC, so that days match the screen."""
    member, w = _member(db, principal), _Writer(utc_offset)
    claims = list(db.scalars(
        select(Claim).options(joinedload(Claim.provider_organization)).where(Claim.member_id == member.id)
        .order_by(Claim.submission_date.desc(), Claim.claim_number.desc())))
    requests = list(db.scalars(
        prior_authorization_service._query().where(PriorAuthorization.member_id == member.id)
        .order_by(PriorAuthorization.created_at.desc(), PriorAuthorization.auth_number.desc())))
    appeals: dict[str, list[AppealDetail]] = {}
    for row in db.scalars(appeal_service._own_claims(appeal_service._query(), principal)
                          .order_by(ClaimAppeal.created_at)):
        appeals.setdefault(row.claim.claim_number, []).append(appeal_service._detail(db, principal, row))
    end = f"to {w.day(member.coverage_end)}" if member.coverage_end else "with no end date"
    blocks = [
        [_head(w, db, principal, "My insurance records") + "<h2>My plan</h2>"
         + w.facts([*_about(member), ("Coverage", f"From {w.day(member.coverage_start)} {end}")])],
        *_titled(f"My claims ({len(claims)})", [_overview(w, claims) or ["<p>There are no claims.</p>"]]),
        *(_titled("Each claim in detail", [_claim(w, db, c, appeals.get(c.claim_number, [])) for c in claims])
          if claims else []),
        *_titled(f"My prior authorizations ({len(requests)})",
                 [_authorization(w, db, r) for r in requests] or [["<p>There are no prior authorizations.</p>"]]),
    ]
    content = _render(blocks, "My insurance records", _FOOTER)
    audit.record("RECORDS_DOWNLOADED", AuditOutcome.SUCCESS, actor=principal, resource_type="member_records",
                 resource_ref=member.member_number, metadata={"result_count": len(claims) + len(requests)})
    return f"my-records-{member.member_number}.pdf", content
