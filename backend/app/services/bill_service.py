"""Reads a clinic's bill to fill in the claim form. It never submits anything."""

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.authz.dependencies import Principal
from app.core.config import Settings
from app.documents import bill
from app.documents.ocr import OcrEngine
from app.documents.storage import FileStorage
from app.models import Member
from app.schemas.claim_operations import BillReading
from app.services import document_service
from app.services.audit_service import AuditService
from app.services.claim_operations_service import plan_benefits


def read_bill(db: Session, audit: AuditService, settings: Settings, storage: FileStorage, ocr: OcrEngine,
              principal: Principal, document_id: UUID) -> BillReading:
    """Access, the hourly limit and the audit entry are those of reading a document's text."""
    pages = document_service.read_text(db, audit, settings, storage, ocr, principal, document_id).pages
    text = "\n".join(p.text for p in pages)
    facts = bill.read(text)
    plan_id = db.scalar(select(Member.plan_id).where(Member.member_number == facts.member_number))
    services = [b.service_name for b in plan_benefits(db, plan_id)] if plan_id else []
    return BillReading(
        member_number=facts.member_number, service_date=facts.service_date,
        service_name=bill.find_service(text, services), billed_amount=facts.billed_amount,
        prior_auth_number=facts.prior_auth_number, readable=bool(text.strip()))
