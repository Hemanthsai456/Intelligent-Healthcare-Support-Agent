"""Documentation-requirement lookups (FR-016). The structured requirement set is the source of truth;
each requirement is linked to the passage of the ACTIVE source document that states it, and that link
is verified (the stored phrase must appear in the passage) every time it is served."""

from __future__ import annotations

import re
from dataclasses import dataclass

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.authz.dependencies import Principal
from app.core.exceptions import AppError, NotFoundError
from app.models import DocumentChunk, KnowledgeDocument, PaRequirement, PaRequirementSet
from app.models.enums import AuditOutcome
from app.rag.retrieval import ROLE_AUDIENCES
from app.schemas.requirements import RequirementItem, RequirementSetResponse, RequirementSource
from app.services.audit_service import AuditService

PROCEDURE_CODE = re.compile(r"\bSYN-PROC-[A-Z0-9-]{2,30}\b", re.I)


class AmbiguousProcedureError(AppError):
    status_code = 422
    code = "AMBIGUOUS_PROCEDURE"
    message = "More than one configured procedure matches. Please choose one."

    def __init__(self, candidates: list[str]) -> None:
        super().__init__(details=[{"field": "procedure", "issue": "ambiguous", "allowed": candidates}])
        self.candidates = candidates


class RequirementSetNotFoundError(NotFoundError):
    code = "REQUIREMENT_SET_NOT_FOUND"
    message = "No configured documentation requirements were found for that procedure."


class RequirementsSourceUnavailableError(NotFoundError):
    code = "REQUIREMENTS_SOURCE_UNAVAILABLE"
    message = "The requirement set's source document isn't available, so its requirements can't be used."


@dataclass(frozen=True)
class VerifiedSet:
    """A requirement set plus, per requirement, its verified source passage (None if not found)."""

    req_set: PaRequirementSet
    source_doc: KnowledgeDocument
    items: list[tuple[PaRequirement, RequirementSource | None]]


@dataclass(frozen=True)
class Match:
    procedure_code: str
    display_name: str


def _active_sets(db: Session) -> list[PaRequirementSet]:
    return list(db.scalars(select(PaRequirementSet).where(PaRequirementSet.is_active)))


def match_procedures(db: Session, text: str) -> list[Match]:
    """Deterministic matching: an explicit procedure code, else configured aliases contained in the
    text (case-insensitive, longest alias wins per set). Never guesses beyond the configured aliases."""
    sets = _active_sets(db)
    code = PROCEDURE_CODE.search(text)
    if code:
        wanted = code.group(0).upper()
        return [Match(s.procedure_code, s.display_name) for s in sets if s.procedure_code == wanted]
    words = procedure_words(text)
    return [Match(s.procedure_code, s.display_name) for s in sets
            if any(_alias_in(procedure_words(alias), words) for alias in s.aliases)]


# Everyday words for the same procedure, mapped to one form before aliases are compared (IHSA 2.0 Phase 8):
# "extra PT sessions" and "additional physical therapy visits" then match the same configured alias. Only
# words that mean the same thing belong here.
_PROCEDURE_SYNONYMS: tuple[tuple[re.Pattern[str], str], ...] = tuple(
    (re.compile(pattern, re.I), plain) for pattern, plain in (
        (r"\b(pt|physio|physiotherapy|rehab(ilitation)?\s+therapy)\b", "physical therapy"),
        (r"\b(extra|additional|more|further|extended|extension)\b", "additional"),
        (r"\b(sessions?|visits?|appointments?)\b", "visits"),
        (r"\b(lower|low)\s+back\b|\blumbar\s+spine\b", "lumbar"),
        (r"\bmagnetic\s+resonance\s+imaging\b", "mri"),
        (r"\bcoronary\s+artery\s+bypass(\s+graft(ing)?)?\b|\bcabg\b", "heart bypass"),
    )
)
_ALIAS_WINDOW = 7  # an alias's words must all appear within this many words of each other


def procedure_words(text: str) -> list[str]:
    text = " ".join(text.lower().split())
    for pattern, plain in _PROCEDURE_SYNONYMS:
        text = pattern.sub(plain, text)
    return re.findall(r"[a-z0-9]+", text)


def _alias_in(alias: list[str], words: list[str]) -> bool:
    """Every alias word appears in the text, either as the same phrase or close together in any order
    ("MRI of the lumbar spine" matches "lumbar mri"). Single-word aliases must appear as a word."""
    if not alias:
        return False
    n = len(alias)
    if any(words[i:i + n] == alias for i in range(len(words) - n + 1)):
        return True
    if n == 1:
        return False
    needed = set(alias)
    return any(needed <= set(words[i:i + _ALIAS_WINDOW]) for i in range(max(1, len(words) - _ALIAS_WINDOW + 1)))


def load_verified_set(db: Session, audit: AuditService, principal: Principal, procedure_code: str) -> VerifiedSet:
    """The single source of requirements for both the lookup tool/endpoint and readiness checklists."""
    req_set = db.scalars(
        select(PaRequirementSet)
        .options(selectinload(PaRequirementSet.requirements))
        .where(PaRequirementSet.procedure_code == procedure_code.upper(), PaRequirementSet.is_active)
    ).first()
    if req_set is None:
        audit.record("REQUIREMENTS_LOOKUP", AuditOutcome.FAILURE, actor=principal, resource_type="requirement_set",
                     resource_ref=procedure_code[:80] or None, reason_code="NOT_FOUND")
        raise RequirementSetNotFoundError()
    source_doc = db.scalars(
        select(KnowledgeDocument).where(
            KnowledgeDocument.document_key == req_set.source_document_key,
            KnowledgeDocument.lifecycle_status == "ACTIVE",
            KnowledgeDocument.ingestion_status == "INGESTED",
            KnowledgeDocument.audience.overlap(ROLE_AUDIENCES.get(principal.role, [])),
        )
    ).first()
    if source_doc is None:
        # Doc 05 §2.12: a set whose source document isn't available (or permitted) is not served.
        audit.record("REQUIREMENTS_LOOKUP", AuditOutcome.FAILURE, actor=principal, resource_type="requirement_set",
                     resource_ref=req_set.procedure_code, reason_code="SOURCE_UNAVAILABLE")
        raise RequirementsSourceUnavailableError()
    sources = locate_many(db, source_doc, [r.source_phrase for r in req_set.requirements])
    items = [(r, sources.get(r.source_phrase)) for r in req_set.requirements]
    return VerifiedSet(req_set, source_doc, items)


def get_requirements(
    db: Session, audit: AuditService, principal: Principal, *, procedure_code: str | None, procedure_text: str | None
) -> RequirementSetResponse:
    if procedure_code:
        matches = [m for m in match_procedures(db, procedure_code) if m.procedure_code == procedure_code.upper()]
    else:
        matches = match_procedures(db, procedure_text or "")
    if len(matches) > 1:
        raise AmbiguousProcedureError([m.procedure_code for m in matches])
    if not matches:
        audit.record("REQUIREMENTS_LOOKUP", AuditOutcome.FAILURE, actor=principal, resource_type="requirement_set",
                     resource_ref=(procedure_code or "")[:80] or None, reason_code="NOT_FOUND")
        raise RequirementSetNotFoundError()

    verified = load_verified_set(db, audit, principal, matches[0].procedure_code)
    items = [
        RequirementItem(requirement_code=r.requirement_code, description=r.description, is_mandatory=r.is_mandatory,
                        rule_type=r.rule_type, source=source)
        for r, source in verified.items
    ]
    audit.record("REQUIREMENTS_LOOKUP", AuditOutcome.SUCCESS, actor=principal, resource_type="requirement_set",
                 resource_ref=verified.req_set.procedure_code, metadata={"result_count": len(items)})
    return RequirementSetResponse(
        procedure_code=verified.req_set.procedure_code,
        display_name=verified.req_set.display_name,
        version=verified.req_set.version,
        source_document_title=verified.source_doc.title,
        source_document_version=verified.source_doc.version,
        evidence_status="SUPPORTED" if all(i.source is not None for i in items) else "PARTIALLY_SUPPORTED",
        requirements=items,
    )


def active_sets(db: Session) -> list[PaRequirementSet]:
    return sorted(_active_sets(db), key=lambda s: s.procedure_code)

def _locate(db: Session, doc: KnowledgeDocument, phrase: str) -> RequirementSource | None:
    """The chunk of `doc` that literally contains `phrase`, or None (never a nearest guess)."""
    chunk = db.scalars(
        select(DocumentChunk)
        .where(DocumentChunk.document_id == doc.id, func.strpos(func.lower(DocumentChunk.content), phrase.lower()) > 0)
        .order_by(DocumentChunk.chunk_index)
        .limit(1)
    ).first()
    if chunk is None:
        return None
    return RequirementSource(
        document_id=doc.id,
        document_title=doc.title,
        document_version=doc.version,
        effective_date=doc.effective_date,
        section_heading=chunk.section_heading,
        page_start=chunk.page_start,
        chunk_id=chunk.id,
        excerpt=phrase,
    )


def locate_many(db: Session, doc: KnowledgeDocument, phrases: list[str]) -> dict[str, RequirementSource | None]:
    """Locate all `phrases` in `doc` with a single chunk query (avoids per-requirement N+1 queries)."""
    if not phrases:
        return {}
    chunks = db.scalars(
        select(DocumentChunk).where(DocumentChunk.document_id == doc.id).order_by(DocumentChunk.chunk_index)
    ).all()
    lowered_chunks = [(c, c.content.lower()) for c in chunks]
    results: dict[str, RequirementSource | None] = {}
    for phrase in phrases:
        if phrase in results:
            continue
        needle = phrase.lower()
        match = next((c for c, text in lowered_chunks if needle in text), None)
        results[phrase] = (
            RequirementSource(
                document_id=doc.id,
                document_title=doc.title,
                document_version=doc.version,
                effective_date=doc.effective_date,
                section_heading=match.section_heading,
                page_start=match.page_start,
                chunk_id=match.id,
                excerpt=phrase,
            )
            if match is not None
            else None
        )
    return results


locate = _locate  # public name for readiness_service (re-locates a source in a recorded document version)
