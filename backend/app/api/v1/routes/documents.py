from typing import Annotated
from urllib.parse import quote
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, Response, UploadFile
from fastapi import Path as PathParam
from sqlalchemy.orm import Session

from app.authz.dependencies import Principal, require_any_permission
from app.authz.permissions import Permission
from app.core.config import Settings, get_settings
from app.db.session import get_db
from app.documents.ocr import OcrEngine, get_ocr_engine
from app.documents.storage import FileStorage, get_storage
from app.jobs.worker import run_job_now
from app.schemas.common import ErrorResponse
from app.schemas.document import (
    AnalyzeResponse,
    DeclaredPurpose,
    DocumentDetail,
    DocumentPage,
    DocumentSummary,
    DocumentText,
    DownloadLink,
    UploadOptions,
)
from app.services import document_service
from app.services.audit_service import AuditService, get_audit_service

router = APIRouter(prefix="/documents", tags=["documents"])

Db = Annotated[Session, Depends(get_db)]
Audit = Annotated[AuditService, Depends(get_audit_service)]
Config = Annotated[Settings, Depends(get_settings)]
Storage = Annotated[FileStorage, Depends(get_storage)]
Uploader = Annotated[Principal, Depends(require_any_permission(Permission.DOCUMENTS_UPLOAD))]
Reader = Annotated[Principal, Depends(require_any_permission(Permission.DOCUMENTS_READ_OWN))]
LinkedReader = Annotated[Principal, Depends(require_any_permission(
    Permission.DOCUMENTS_READ_OWN, Permission.DOCUMENTS_READ_CASE_LINKED))]
Downloader = Annotated[Principal, Depends(require_any_permission(
    Permission.DOCUMENTS_READ_OWN, Permission.DOCUMENTS_READ_CASE_LINKED, Permission.DOCUMENTS_READ_ATTACHED))]
_ERRORS = {s: {"model": ErrorResponse} for s in (401, 403, 404, 409, 411, 413, 415, 422, 429, 500)}


@router.post(
    "",
    response_model=DocumentSummary,
    status_code=201,
    responses={**_ERRORS, 200: {"model": DocumentSummary}},
    summary="Upload a synthetic PDF/PNG/JPEG document (stored privately; not analyzed yet)",
)
def upload_document(
    response: Response,
    db: Db,
    audit: Audit,
    settings: Config,
    storage: Storage,
    principal: Uploader,
    file: Annotated[UploadFile, File()],
    declared_purpose: Annotated[DeclaredPurpose | None, Form()] = None,
) -> DocumentSummary:
    data = file.file.read(settings.max_upload_bytes + 1)  # bounded: one byte over the limit is enough
    doc, created = document_service.upload(
        db, audit, settings, storage, principal,
        filename=file.filename, content_type=file.content_type, data=data, declared_purpose=declared_purpose,
    )
    if not created:
        response.status_code = 200  # the same file was already uploaded by this user; nothing new stored
    return doc


@router.get("", response_model=DocumentPage, responses=_ERRORS, summary="My uploaded documents")
def list_documents(db: Db, principal: Reader) -> DocumentPage:
    return document_service.list_documents(db, principal)


@router.get("/upload-options", response_model=UploadOptions, responses=_ERRORS,
            summary="Which files can be uploaded: the types and limits this server enforces")
def upload_options(settings: Config, ocr: Annotated[OcrEngine, Depends(get_ocr_engine)],
                   principal: Uploader) -> UploadOptions:
    return document_service.upload_options(settings, ocr)


@router.get(
    "/{document_id}", response_model=DocumentDetail, responses=_ERRORS,
    summary="One of my documents, with its latest analysis job, page details and extracted fields",
)
def get_document(document_id: UUID, db: Db, audit: Audit, principal: LinkedReader) -> DocumentDetail:
    return document_service.get_document(db, audit, principal, document_id)


@router.get(
    "/{document_id}/text", response_model=DocumentText, responses=_ERRORS,
    summary="The text read from my document, so I can check it; read on request and never stored",
)
def get_document_text(
    document_id: UUID,
    db: Db,
    audit: Audit,
    settings: Config,
    storage: Storage,
    ocr: Annotated[OcrEngine, Depends(get_ocr_engine)],
    principal: LinkedReader,
) -> DocumentText:
    return document_service.read_text(db, audit, settings, storage, ocr, principal, document_id)


@router.post(
    "/{document_id}/download-link", response_model=DownloadLink, responses=_ERRORS,
    summary="A short-lived signed link to download my document (expires in minutes; each use is checked and logged)",
)
def create_download_link(document_id: UUID, db: Db, audit: Audit, settings: Config,
                         principal: Downloader) -> DownloadLink:
    return document_service.create_download_link(db, audit, settings, principal, document_id)


@router.get(
    "/download/{token}", response_class=Response, include_in_schema=True,
    responses={200: {"content": {"application/pdf": {}, "image/png": {}, "image/jpeg": {}}},
               410: {"model": ErrorResponse}},
    summary="Download a document with a signed link from POST /documents/{id}/download-link",
)
def download_document(
    token: Annotated[str, PathParam(min_length=20, max_length=512, pattern=r"^[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+$")],
    db: Db,
    audit: Audit,
    settings: Config,
    storage: Storage,
) -> Response:
    doc, data = document_service.download_by_link(db, audit, settings, storage, token)
    filename = doc.original_filename.encode("ascii", "replace").decode().replace('"', "")
    return Response(content=data, media_type=doc.mime_type, headers={
        "Content-Disposition": f'attachment; filename="{filename}"; filename*=UTF-8\'\'{quote(doc.original_filename)}',
        "Cache-Control": "no-store, private",
        "X-Content-Type-Options": "nosniff",
        "Content-Security-Policy": "default-src 'none'; sandbox",
        "Referrer-Policy": "no-referrer",
    })


@router.post(
    "/{document_id}/analyze",
    response_model=AnalyzeResponse,
    status_code=202,
    responses=_ERRORS,
    summary="Start text extraction/OCR and field extraction; poll GET /documents/{id} for the result",
)
def analyze_document(
    document_id: UUID,
    background: BackgroundTasks,
    db: Db,
    audit: Audit,
    settings: Config,
    storage: Storage,
    ocr: Annotated[OcrEngine, Depends(get_ocr_engine)],
    principal: Uploader,
) -> AnalyzeResponse:
    job, background_job_id = document_service.request_analysis(db, audit, settings, principal, document_id)
    if settings.job_runner == "in_process":  # otherwise the separate worker process picks it up
        background.add_task(run_job_now, background_job_id, storage=storage, ocr=ocr, settings=settings)
    return job
