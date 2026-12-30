"""Denial notices: intake, extracted details, corrections and confirmation (Denial Explanation Assistant, Phase 2),
the reason categories and evidence prepared from them (Phase 3), and the explanation, follow-up questions and hand-off
to a person that rest on that evidence (Phase 4). Upload the file with POST /documents (declared_purpose=DENIAL_NOTICE)
first. No endpoint decides whether a denial is right, and none contacts an insurer."""

from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends, Query, Response
from sqlalchemy.orm import Session

from app.authz.dependencies import Principal, require_any_permission
from app.authz.permissions import Permission
from app.core.config import Settings, get_settings
from app.db.session import get_db
from app.documents.ocr import OcrEngine, get_ocr_engine
from app.documents.storage import FileStorage, get_storage
from app.jobs.worker import run_job_now
from app.rag.embeddings import Embedder, get_embedder
from app.rag.generation import Generator, get_generator
from app.schemas.common import ErrorResponse
from app.schemas.denial import (
    CaseLink,
    CreateDenialRequest,
    DenialDetail,
    DenialPage,
    DetailsRequest,
    RelatedDocumentRequest,
    ReprocessRequest,
    SupportRequest,
)
from app.schemas.denial_evidence import ClassificationOut, EvidenceKind, EvidencePackage
from app.schemas.denial_explanation import (
    CitedDocument,
    DenialExplanation,
    EscalationRequest,
    EscalationResult,
    ExplanationRequest,
    Language,
    NoticeAnswer,
    NoticeConversation,
    QuestionRequest,
)
from app.services import denial_evidence_service, denial_explanation_service, denial_service
from app.services.audit_service import AuditService, get_audit_service

router = APIRouter(prefix="/denials", tags=["denials"])

Db = Annotated[Session, Depends(get_db)]
Audit = Annotated[AuditService, Depends(get_audit_service)]
Config = Annotated[Settings, Depends(get_settings)]
Storage = Annotated[FileStorage, Depends(get_storage)]
Ocr = Annotated[OcrEngine, Depends(get_ocr_engine)]
Embed = Annotated[Embedder, Depends(get_embedder)]
Writer = Annotated[Generator, Depends(get_generator)]
Owner = Annotated[Principal, Depends(require_any_permission(Permission.DOCUMENTS_UPLOAD))]
Requester = Annotated[Principal, Depends(require_any_permission(Permission.CASES_CREATE))]
Reader = Annotated[Principal, Depends(require_any_permission(
    Permission.DOCUMENTS_READ_OWN, Permission.DOCUMENTS_READ_CASE_LINKED))]
_ERRORS: dict[int | str, dict[str, Any]] = {
    s: {"model": ErrorResponse} for s in (401, 403, 404, 409, 422, 429, 500)}


def _start(background: BackgroundTasks, settings: Settings, storage: FileStorage, ocr: OcrEngine,
           job_id: UUID | None) -> None:
    if job_id is not None and settings.job_runner == "in_process":
        background.add_task(run_job_now, job_id, storage=storage, ocr=ocr, settings=settings)


@router.post("", response_model=DenialDetail, status_code=201, responses={**_ERRORS, 200: {"model": DenialDetail}},
             summary="Start with one of my uploaded documents; it is read in the background")
def create_denial(body: CreateDenialRequest, response: Response, background: BackgroundTasks, db: Db, audit: Audit,
                  settings: Config, storage: Storage, ocr: Ocr, principal: Owner) -> DenialDetail:
    detail, created, job_id = denial_service.create(db, audit, settings, principal, body)
    _start(background, settings, storage, ocr, job_id)
    if not created:
        response.status_code = 200
    return detail


@router.get("", response_model=DenialPage, responses=_ERRORS, summary="My denial notices, newest first")
def list_denials(db: Db, principal: Owner, limit: Annotated[int, Query(ge=1, le=50)] = 20,
                 cursor: Annotated[str | None, Query(max_length=200)] = None) -> DenialPage:
    return denial_service.history(db, principal, limit, cursor)


@router.get("/{denial_id}", response_model=DenialDetail, responses=_ERRORS,
            summary="One notice: status, extracted details with their sources, conflicts, corrections and past runs")
def get_denial(denial_id: UUID, db: Db, audit: Audit, principal: Reader) -> DenialDetail:
    return denial_service.get(db, audit, principal, denial_id)


@router.post("/{denial_id}/details", response_model=DenialDetail, responses=_ERRORS,
             summary="Correct details and/or confirm them; the extracted values are kept unchanged")
def save_details(denial_id: UUID, body: DetailsRequest, db: Db, audit: Audit, principal: Owner) -> DenialDetail:
    return denial_service.save_details(db, audit, principal, denial_id, body)


@router.post("/{denial_id}/reprocess", response_model=DenialDetail, status_code=202, responses=_ERRORS,
             summary="Read the document again; earlier runs are kept in the history")
def reprocess(denial_id: UUID, body: ReprocessRequest, background: BackgroundTasks, db: Db, audit: Audit,
              settings: Config, storage: Storage, ocr: Ocr, principal: Owner) -> DenialDetail:
    detail, job_id = denial_service.reprocess(db, audit, settings, principal, denial_id, body.treat_as_denial)
    _start(background, settings, storage, ocr, job_id)
    return detail


@router.post("/{denial_id}/evidence", response_model=EvidencePackage, status_code=201,
             responses={**_ERRORS, 200: {"model": EvidencePackage}},
             summary="Sort the stated reasons and gather the applicable policy text; 200 when nothing changed")
def prepare_evidence(denial_id: UUID, response: Response, db: Db, audit: Audit, settings: Config, embedder: Embed,
                     principal: Owner) -> EvidencePackage:
    package, created = denial_evidence_service.prepare(db, audit, settings, embedder, principal, denial_id)
    if not created:
        response.status_code = 200
    return package


@router.get("/{denial_id}/evidence", response_model=EvidencePackage, responses=_ERRORS,
            summary="The latest evidence package, with the ranking behind every passage")
def get_evidence(denial_id: UUID, db: Db, audit: Audit, principal: Reader,
                 kind: Annotated[list[EvidenceKind] | None, Query(
                     description="Only these kinds, for example POLICY, BENEFIT or AUTHORIZATION_REQUIREMENT")] = None,
                 ) -> EvidencePackage:
    package = denial_evidence_service.get(db, audit, principal, denial_id)
    if kind:
        package.evidence = [e for e in package.evidence if e.kind in kind]
    return package


@router.get("/{denial_id}/classification", response_model=ClassificationOut, responses=_ERRORS,
            summary="The reason categories of the latest evidence package, with the words they rest on")
def get_classification(denial_id: UUID, db: Db, audit: Audit, principal: Reader) -> ClassificationOut:
    return denial_evidence_service.get(db, audit, principal, denial_id).classification


@router.post("/{denial_id}/explanation", response_model=DenialExplanation, status_code=201,
             responses={**_ERRORS, 200: {"model": DenialExplanation}},
             summary="Explain my notice in English, Telugu or Hindi; 200 when the stored explanation is still current")
def explain_denial(denial_id: UUID, body: ExplanationRequest, response: Response, db: Db, audit: Audit,
                   settings: Config, embedder: Embed, generator: Writer, storage: Storage,
                   principal: Owner) -> DenialExplanation:
    result, created = denial_explanation_service.explain(
        db, audit, settings, embedder, generator, storage, principal, denial_id, body)
    if not created:
        response.status_code = 200
    return result


@router.get("/{denial_id}/explanation", response_model=DenialExplanation, responses=_ERRORS,
            summary="The latest explanation, and whether anything it rests on has changed since")
def get_explanation(denial_id: UUID, db: Db, audit: Audit, principal: Reader,
                    language: Language | None = None) -> DenialExplanation:
    return denial_explanation_service.get(db, audit, principal, denial_id, language)


@router.post("/{denial_id}/explanation/questions", response_model=NoticeAnswer, responses=_ERRORS,
             summary="Ask about this notice; answered from the notice and its evidence only")
def ask_about_denial(denial_id: UUID, body: QuestionRequest, db: Db, audit: Audit, settings: Config, embedder: Embed,
                     generator: Writer, storage: Storage, principal: Owner) -> NoticeAnswer:
    return denial_explanation_service.ask(
        db, audit, settings, embedder, generator, storage, principal, denial_id, body)


@router.get("/{denial_id}/explanation/questions", response_model=NoticeConversation, responses=_ERRORS,
            summary="My earlier questions about this notice with their answers")
def denial_conversation(denial_id: UUID, db: Db, audit: Audit, principal: Owner) -> NoticeConversation:
    return denial_explanation_service.conversation(db, audit, principal, denial_id)


@router.post("/{denial_id}/explanation/escalate", response_model=EscalationResult, status_code=201,
             responses={**_ERRORS, 200: {"model": EscalationResult}},
             summary="Send the notice, what is unclear and (if I agree) my questions to a support person")
def escalate_denial(denial_id: UUID, body: EscalationRequest, response: Response, db: Db, audit: Audit,
                    principal: Requester) -> EscalationResult:
    result = denial_explanation_service.escalate(db, audit, principal, denial_id, body)
    if result.already_open:
        response.status_code = 200
    return result


@router.get("/{denial_id}/cited-documents/{document_id}", response_model=CitedDocument, responses=_ERRORS,
            summary="A plan document that this notice's explanation or answers cite, to open a citation in context")
def get_cited_document(denial_id: UUID, document_id: UUID, db: Db, audit: Audit, principal: Reader) -> CitedDocument:
    return denial_explanation_service.cited_document(db, audit, principal, denial_id, document_id)


@router.post("/{denial_id}/related-documents", response_model=DenialDetail, responses=_ERRORS,
             summary="Compare another of my documents with the notice; differences are shown, never resolved")
def add_related(denial_id: UUID, body: RelatedDocumentRequest, db: Db, audit: Audit, settings: Config,
                storage: Storage, ocr: Ocr, principal: Owner) -> DenialDetail:
    return denial_service.add_related(db, audit, settings, storage, ocr, principal, denial_id, body.document_id)


@router.delete("/{denial_id}/related-documents/{document_id}", response_model=DenialDetail, responses=_ERRORS,
               summary="Stop comparing a document with the notice (the document itself stays)")
def remove_related(denial_id: UUID, document_id: UUID, db: Db, audit: Audit, principal: Owner) -> DenialDetail:
    return denial_service.remove_related(db, audit, principal, denial_id, document_id)


@router.post("/{denial_id}/support-case", response_model=CaseLink, status_code=201,
             responses={**_ERRORS, 200: {"model": CaseLink}},
             summary="Ask a person for help; returns the open case if there already is one")
def request_support(denial_id: UUID, body: SupportRequest, response: Response, db: Db, audit: Audit,
                    principal: Requester) -> CaseLink:
    link = denial_service.request_support(db, audit, principal, denial_id, body)
    if link.already_open:
        response.status_code = 200
    return link


@router.delete("/{denial_id}", status_code=204, responses=_ERRORS,
               summary="Remove the notice and its document (refused while a support case uses it)")
def remove_denial(denial_id: UUID, db: Db, audit: Audit, storage: Storage, principal: Owner) -> Response:
    denial_service.remove(db, audit, storage, principal, denial_id)
    return Response(status_code=204)
