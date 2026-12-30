import hashlib
from datetime import datetime
from typing import Annotated, Literal
from urllib.parse import quote

from fastapi import APIRouter, File, Form, Response, UploadFile
from pydantic import Field
from sqlalchemy import delete, func, or_, select, update
from sqlalchemy.orm import selectinload

from app.agents.supervisor.agent import JOB
from app.compliance.queries import ValueOut, value_out
from app.compliance.service import submittals_using
from app.compliance.values import current_values
from app.core import jobs
from app.core.config import get_settings
from app.core.context import Ctx, CtxDep
from app.core.db import new_id, utcnow
from app.core.errors import ApiError, conflict, invalid
from app.core.permissions import Perm
from app.core.schemas import In, Ok, Out, UserRef
from app.documents.storage import get_storage
from app.documents.validation import check_pdf, clean_filename, scan
from app.models import (
    Comment,
    Document,
    DocumentRevision,
    ExtractedValue,
    ExtractionRun,
    Finding,
    FindingEvidence,
    Markup,
    Page,
    PagePassage,
    Requirement,
    RevisionCheck,
    RfiReference,
    TakeoffChange,
    TakeoffItem,
    TakeoffRun,
    ValueCorrection,
)
from app.revisions.drawing import forget

router = APIRouter(prefix="/documents", tags=["documents"])

Category = Literal["SCHEDULE", "SPECIFICATION", "PRODUCT_DATA", "DRAWING", "OTHER"]
ProcessingStatus = Literal[
    "UPLOADED", "VALIDATING", "PROCESSING", "EXTRACTING", "INDEXING", "READY", "FAILED", "NEEDS_REVIEW"
]


class RevisionOut(Out):
    id: str
    label: str
    sequence: int
    filename: str
    sha256: str
    size_bytes: int
    page_count: int
    status: ProcessingStatus
    status_detail: str
    created_at: datetime
    uploaded_by: UserRef


class DocumentOut(Out):
    id: str
    project_id: str
    project_name: str
    title: str
    number: str
    category: Category
    created_at: datetime
    purged: bool
    latest: RevisionOut
    revision_count: int


class DocumentDetail(DocumentOut):
    revisions: list[RevisionOut]


class PageOut(Out):
    number: int
    width: float
    height: float
    rotation: int
    text_source: Literal["TEXT_LAYER", "OCR", "NONE"]
    included: bool


class RunOut(Out):
    id: str
    status: Literal["RUNNING", "SUCCEEDED", "FAILED"]
    method: str
    method_version: str
    summary: dict
    error: str
    started_at: datetime
    finished_at: datetime | None


class ExtractionOut(Out):
    revision: RevisionOut
    pages: list[PageOut]
    run: RunOut | None
    values: list[ValueOut]


def document_out(document: Document) -> DocumentOut:
    return DocumentOut(
        id=document.id,
        project_id=document.project_id,
        project_name=document.project.name,
        title=document.title,
        number=document.number,
        category=document.category,
        created_at=document.created_at,
        purged=document.purged_at is not None,
        latest=RevisionOut.model_validate(document.revisions[-1]),
        revision_count=len(document.revisions),
    )


@router.get("", response_model=list[DocumentOut])
def list_documents(ctx: CtxDep, project_id: str | None = None, category: Category | None = None):
    query = (
        select(Document)
        .where(Document.project_id.in_(ctx.project_ids(project_id)))
        .options(
            selectinload(Document.revisions).selectinload(DocumentRevision.uploaded_by),
            selectinload(Document.project),
        )
        .order_by(Document.created_at.desc())
    )
    if category:
        query = query.where(Document.category == category)
    return [document_out(d) for d in ctx.db.scalars(query)]


def add_revision(
    ctx: Ctx, document: Document, data: bytes, filename: str | None, label: str, *, notify: bool = True
) -> DocumentRevision:
    """Validate and store an original, then queue it for processing."""
    scan(data)
    pages = check_pdf(data)
    ctx.db.flush()
    sequence = 1 + (
        ctx.db.scalar(select(func.max(DocumentRevision.sequence)).where(DocumentRevision.document_id == document.id))
        or 0
    )
    revision_id = new_id()
    revision = DocumentRevision(
        id=revision_id,
        document_id=document.id,
        sequence=sequence,
        label=label or str(sequence - 1),
        filename=clean_filename(filename),
        sha256=hashlib.sha256(data).hexdigest(),
        size_bytes=len(data),
        page_count=pages,
        storage_key=f"{document.project_id}/{revision_id}.pdf",
        uploaded_by_id=ctx.user.id,
    )
    ctx.db.add(revision)
    get_storage().save(revision.storage_key, data)
    jobs.enqueue(ctx.db, JOB, {"revision_id": revision.id, "notify": notify})
    ctx.audit(
        "document.uploaded", f"Uploaded {document.title}, revision {revision.label}",
        project_id=document.project_id, target=("DOCUMENT", document.id),
    )  # fmt: skip
    return revision


@router.post("", response_model=DocumentDetail, status_code=201)
def upload_document(
    ctx: CtxDep,
    file: Annotated[UploadFile, File()],
    project_id: Annotated[str, Form()],
    category: Annotated[Category, Form()],
    title: Annotated[str, Form(max_length=300)] = "",
    number: Annotated[str, Form(max_length=80)] = "",
    revision_label: Annotated[str, Form(max_length=40)] = "",
    document_id: Annotated[str | None, Form()] = None,
    allow_duplicate: Annotated[bool, Form()] = False,
):
    """Upload a new document, or a new revision when `document_id` is given."""
    project = ctx.project(project_id, Perm.DOCUMENT_UPLOAD)
    limit = get_settings().max_upload_mb * 1024 * 1024
    data = file.file.read(limit + 1)
    digest = hashlib.sha256(data).hexdigest()
    if not allow_duplicate:
        same = ctx.db.scalar(
            select(DocumentRevision)
            .join(Document)
            .where(
                DocumentRevision.sha256 == digest,
                Document.project_id == project.id,
                Document.purged_at.is_(None),
            )
        )
        if same:
            raise conflict(
                f"This file is already in the project as {same.document.title}, revision {same.label}.",
                "duplicate_file",
            )
    if document_id:
        document = ctx.document(document_id, Perm.DOCUMENT_UPLOAD)
        if document.project_id != project.id or document.purged_at:
            raise invalid("That document is not available in this project.")
    else:
        fallback = clean_filename(file.filename).removesuffix(".pdf")
        document = Document(
            project_id=project.id, title=title.strip() or fallback, number=number.strip(),
            category=category, created_by_id=ctx.user.id,
        )  # fmt: skip
        ctx.db.add(document)
    revision = add_revision(ctx, document, data, file.filename, revision_label.strip())
    if document_id:
        _alert_revision(ctx, document, revision)
    try:
        ctx.db.commit()
    except Exception:
        get_storage().delete(revision.storage_key)
        raise
    ctx.db.refresh(document)
    return _detail(document)


def _alert_revision(ctx: Ctx, document: Document, new: DocumentRevision) -> None:
    for old in document.revisions:
        if old.id == new.id:
            continue
        for submittal in submittals_using(ctx.db, old.id):
            for person in {submittal.reviewer_id, submittal.created_by_id}:
                ctx.notify(
                    person, "revision",
                    f"{document.title} has a new revision ({new.label}). {submittal.number} was reviewed against "
                    f"revision {old.label}.",
                    f"/projects/{document.project_id}/revisions?document={document.id}",
                )  # fmt: skip


def _detail(document: Document) -> DocumentDetail:
    revisions = [RevisionOut.model_validate(r) for r in reversed(document.revisions)]
    return DocumentDetail(**document_out(document).model_dump(), revisions=revisions)


@router.get("/{document_id}", response_model=DocumentDetail)
def get_document(document_id: str, ctx: CtxDep):
    return _detail(ctx.document(document_id))


class DocumentPatch(In):
    title: str = Field(min_length=1, max_length=300)
    number: str = Field(default="", max_length=80)


@router.patch("/{document_id}", response_model=DocumentDetail)
def update_document(document_id: str, body: DocumentPatch, ctx: CtxDep):
    document = ctx.document(document_id, Perm.DOCUMENT_UPLOAD)
    document.title, document.number = body.title, body.number
    ctx.audit("document.renamed", "Edited document details", project_id=document.project_id,
              target=("DOCUMENT", document.id))  # fmt: skip
    ctx.db.commit()
    return _detail(document)


@router.get("/{document_id}/revisions", response_model=list[RevisionOut])
def list_revisions(document_id: str, ctx: CtxDep):
    return list(reversed(ctx.document(document_id).revisions))


def _pick(document: Document, revision_id: str | None) -> DocumentRevision:
    if revision_id is None:
        return document.revisions[-1]
    revision = next((r for r in document.revisions if r.id == revision_id), None)
    if revision is None:
        raise ApiError(404, "not_found", "That revision was not found.")
    return revision


@router.get("/{document_id}/extraction", response_model=ExtractionOut)
def get_extraction(document_id: str, ctx: CtxDep, revision_id: str | None = None):
    revision = _pick(ctx.document(document_id), revision_id)
    run = ctx.db.scalar(
        select(ExtractionRun)
        .where(ExtractionRun.revision_id == revision.id)
        .order_by(ExtractionRun.started_at.desc())
        .limit(1)
    )
    return ExtractionOut(
        revision=RevisionOut.model_validate(revision),
        pages=[PageOut.model_validate(p) for p in revision.pages],
        run=RunOut.model_validate(run) if run else None,
        values=[value_out(v) for v in current_values(ctx.db, [revision.id])],
    )


@router.get("/{document_id}/file", response_class=Response, responses={200: {"content": {"application/pdf": {}}}})
def get_file(document_id: str, ctx: CtxDep, revision_id: str | None = None, download: bool = False):
    document = ctx.document(document_id)
    revision = _pick(document, revision_id)
    if document.purged_at:
        raise ApiError(410, "purged", "This document's content was permanently deleted.")
    data = get_storage().load(revision.storage_key)
    ctx.audit(
        "document.downloaded" if download else "document.opened",
        f"{'Downloaded' if download else 'Opened'} {document.title}, revision {revision.label}",
        project_id=document.project_id, target=("DOCUMENT", document.id),
    )  # fmt: skip
    ctx.db.commit()
    disposition = "attachment" if download else "inline"
    return Response(
        data,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f"{disposition}; filename*=UTF-8''{quote(revision.filename)}",
            "Content-Security-Policy": "sandbox; default-src 'none'",
            "Cache-Control": "private, no-store",
        },
    )


class PagesIn(In):
    revision_id: str
    excluded: list[int]


def _requeue(ctx: Ctx, revision: DocumentRevision) -> None:
    if revision.document.purged_at:
        raise conflict("This document's content was permanently deleted.")
    if revision.status not in {"READY", "NEEDS_REVIEW", "FAILED"}:
        raise conflict("This document is still being processed.")
    if any(s.status in {"APPROVED", "APPROVED_AS_NOTED"} for s in submittals_using(ctx.db, revision.id)):
        raise conflict("An approved submittal uses this revision, so its extracted values cannot be changed.")
    revision.status, revision.status_detail = "UPLOADED", ""
    jobs.enqueue(ctx.db, JOB, {"revision_id": revision.id})


@router.put("/{document_id}/pages", response_model=RevisionOut)
def choose_pages(document_id: str, body: PagesIn, ctx: CtxDep):
    """Leave irrelevant pages out of extraction, then process the document again."""
    revision = _pick(ctx.document(document_id, Perm.DOCUMENT_UPLOAD), body.revision_id)
    if len(set(body.excluded)) >= len(revision.pages):
        raise invalid("Keep at least one page.")
    _requeue(ctx, revision)
    ctx.db.execute(
        update(Page).where(Page.revision_id == revision.id).values(included=Page.number.not_in(body.excluded))
    )
    ctx.audit("document.pages_changed", f"Changed the pages used from {revision.document.title}",
              project_id=revision.document.project_id, target=("DOCUMENT", document_id))  # fmt: skip
    ctx.db.commit()
    return revision


@router.post("/{document_id}/reprocess", response_model=RevisionOut)
def reprocess(document_id: str, ctx: CtxDep, revision_id: str | None = None):
    revision = _pick(ctx.document(document_id, Perm.DOCUMENT_UPLOAD), revision_id)
    _requeue(ctx, revision)
    ctx.audit("document.reprocessed", f"Processed {revision.document.title} again",
              project_id=revision.document.project_id, target=("DOCUMENT", document_id))  # fmt: skip
    ctx.db.commit()
    return revision


class PurgeIn(In):
    reason: str = Field(min_length=3, max_length=500)


@router.post("/{document_id}/purge", response_model=Ok)
def purge_document(document_id: str, body: PurgeIn, ctx: CtxDep):
    """Permanently remove a document's content under an approved retention or deletion request.

    The record that the document existed stays, without any of its content.
    """
    document = ctx.document(document_id, Perm.DOCUMENT_PURGE)
    if document.purged_at:
        raise conflict("This document was already deleted.")
    db, ids, removed = ctx.db, [r.id for r in document.revisions], "[deleted]"
    values = select(ExtractedValue.id).where(ExtractedValue.revision_id.in_(ids))
    findings = select(FindingEvidence.finding_id).where(FindingEvidence.value_id.in_(values))
    blank = {"synchronize_session": False}
    db.execute(
        update(Finding)
        .where(Finding.id.in_(findings))
        .values(required_value=removed, submitted_value=removed, reason=removed, conditions={}, variant=""),
        execution_options=blank,
    )
    db.execute(
        update(ValueCorrection)
        .where(ValueCorrection.value_id.in_(values))
        .values(old_value=removed, new_value=removed, old_conditions={}, new_conditions={}, reason=removed),
        execution_options=blank,
    )
    db.execute(
        update(ExtractedValue)
        .where(ExtractedValue.revision_id.in_(ids))
        .values(raw_text=removed, value=removed, conditions={}, verification_detail=""),
        execution_options=blank,
    )
    db.execute(update(Page).where(Page.revision_id.in_(ids)).values(text=""))
    db.execute(delete(PagePassage).where(PagePassage.revision_id.in_(ids)), execution_options=blank)
    db.execute(update(ExtractionRun).where(ExtractionRun.revision_id.in_(ids)).values(summary={}))
    db.execute(update(RfiReference).where(RfiReference.revision_id.in_(ids)).values(excerpt=removed, bbox=None))
    db.execute(
        update(Comment).where(Comment.target_type == "DOCUMENT", Comment.target_id == document.id).values(body=removed)
    )
    marks = select(Markup.id).where(Markup.revision_id.in_(ids))
    db.execute(
        update(Comment).where(Comment.target_type == "MARKUP", Comment.target_id.in_(marks)).values(body=removed),
        execution_options=blank,
    )
    db.execute(update(Markup).where(Markup.revision_id.in_(ids)).values(body=removed), execution_options=blank)
    db.execute(
        update(RevisionCheck)
        .where(or_(RevisionCheck.old_revision_id.in_(ids), RevisionCheck.new_revision_id.in_(ids)))
        .values(summary=removed, note=""),
        execution_options=blank,
    )
    db.execute(delete(Requirement).where(Requirement.revision_id.in_(ids)), execution_options=blank)
    counts = select(TakeoffItem.id).where(TakeoffItem.revision_id.in_(ids))
    db.execute(
        update(TakeoffChange).where(TakeoffChange.item_id.in_(counts)).values(before={}, after={}, note=""),
        execution_options=blank,
    )
    db.execute(
        update(TakeoffItem)
        .where(TakeoffItem.revision_id.in_(ids))
        .values(tag="", room="", sheet="", level="", doubt="", also_at=[]),
        execution_options=blank,
    )
    db.execute(update(TakeoffRun).where(TakeoffRun.revision_id.in_(ids)).values(sheets=[], listed={}))
    document.purged_at = utcnow()
    ctx.audit("document.purged", f"Permanently deleted a document's content. Reason: {body.reason}",
              project_id=document.project_id, target=("DOCUMENT", document.id))  # fmt: skip
    keys = [r.storage_key for r in document.revisions]
    db.commit()
    for key in keys:
        get_storage().delete(key)
    forget(ids)
    return Ok()
