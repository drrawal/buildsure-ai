"""The requirement register: what the specifications ask for, clause by clause, and what people decided about it."""

from typing import Literal

from fastapi import APIRouter
from pydantic import Field
from sqlalchemy import delete, select
from sqlalchemy.orm import Session, selectinload

from app.core import jobs
from app.core.context import CtxDep
from app.core.db import utcnow
from app.core.errors import ApiError, conflict, invalid, not_found
from app.core.permissions import Perm
from app.core.schemas import In, Out, UserRef, datetime
from app.documents.storage import get_storage
from app.extraction.reader import PageContent, Word
from app.extraction.sheets import read_sheets
from app.models import Document, DocumentRevision, Page, Requirement
from app.requirements.clauses import TOPIC_TITLES, find_clauses

router = APIRouter(prefix="/requirements", tags=["requirements"])
JOB = "read_requirements"
Status = Literal["OPEN", "CONFIRMED", "NOT_APPLICABLE"]


def build_register(db: Session, revision: DocumentRevision) -> int:
    """Read the clauses again. A decision stays with a clause whose place and words are unchanged."""
    rows = list(db.scalars(select(Page).where(Page.revision_id == revision.id, Page.included).order_by(Page.number)))
    printed = [p for p in rows if p.text_source == "TEXT_LAYER"]
    pages = {p.number: p for p in read_sheets(get_storage().load(revision.storage_key), printed)}
    for row in rows:
        if row.text_source == "OCR":  # the words are kept, their places are not
            lines = [[Word(t, (0, 0, 0, 0)) for t in line.split()] for line in row.text.splitlines() if line.split()]
            pages[row.number] = PageContent(row.number, row.width, row.height, row.rotation, "OCR", lines)
    clauses = find_clauses(pages[n] for n in sorted(pages))
    earlier = [r.id for r in revision.document.revisions if r.sequence <= revision.sequence]
    decided = {
        (r.section, r.clause, r.text): r
        for r in db.scalars(
            select(Requirement)
            .where(Requirement.revision_id.in_(earlier), Requirement.status != "OPEN")
            .order_by(Requirement.reviewed_at)
        )
    }
    kept = {
        k: {"status": r.status, "note": r.note, "reviewed_by_id": r.reviewed_by_id, "reviewed_at": r.reviewed_at}
        for k, r in decided.items()
    }
    db.execute(delete(Requirement).where(Requirement.revision_id == revision.id))
    db.add_all(
        Requirement(
            revision_id=revision.id,
            position=n,
            section=c.section,
            clause=c.path[:40],
            heading=c.heading,
            topic=c.topic,
            text=c.text,
            page_number=c.page,
            bbox=c.bbox,
            equipment_tags=c.tags,
            **kept.get((c.section, c.path[:40], c.text), {}),
        )
        for n, c in enumerate(clauses)
    )
    return len(clauses)


def _run(db: Session, payload: dict) -> None:
    revision = db.get(DocumentRevision, payload["revision_id"])
    if revision and not revision.document.purged_at and revision.status in {"READY", "NEEDS_REVIEW"}:
        build_register(db, revision)


jobs.register(JOB, _run, lambda db, payload, error: None)


class RequirementOut(Out):
    id: str
    document_id: str
    document_title: str
    revision_id: str
    revision_label: str
    section: str
    clause: str
    heading: str
    topic: str
    topic_title: str
    text: str
    page_number: int
    bbox: list[float] | None
    equipment_tags: list[str]
    status: Status
    note: str
    reviewed_by: UserRef | None
    reviewed_at: datetime | None


def requirement_out(r: Requirement) -> RequirementOut:
    fields = (
        "id",
        "revision_id",
        "section",
        "clause",
        "heading",
        "topic",
        "text",
        "page_number",
        "bbox",
        "equipment_tags",
        "status",
        "note",
        "reviewed_at",
    )
    return RequirementOut(
        **{k: getattr(r, k) for k in fields},
        document_id=r.revision.document_id,
        document_title=r.revision.document.title,
        revision_label=r.revision.label,
        topic_title=TOPIC_TITLES.get(r.topic, r.topic),
        reviewed_by=UserRef.model_validate(r.reviewed_by) if r.reviewed_by else None,
    )


def register(db: Session, project_ids: list[str]) -> list[Requirement]:
    """Clauses of the newest revision of each specification. Older revisions no longer apply."""
    documents = db.scalars(
        select(Document)
        .where(Document.project_id.in_(project_ids), Document.category == "SPECIFICATION", Document.purged_at.is_(None))
        .options(selectinload(Document.revisions))
    )
    latest = [d.revisions[-1].id for d in documents if d.revisions]
    return list(
        db.scalars(
            select(Requirement)
            .where(Requirement.revision_id.in_(latest))
            .options(selectinload(Requirement.revision).selectinload(DocumentRevision.document))
            .order_by(Requirement.section, Requirement.revision_id, Requirement.position)
        )
    )


@router.get("", response_model=list[RequirementOut])
def requirements(ctx: CtxDep, project_id: str | None = None):
    return [requirement_out(r) for r in register(ctx.db, ctx.project_ids(project_id))]


class ReadIn(In):
    revision_id: str


@router.post("/read", response_model=list[RequirementOut])
def read_again(body: ReadIn, ctx: CtxDep):
    """Read the clauses of one specification now. Newly processed specifications are read without being asked."""
    revision = ctx.revision(body.revision_id, Perm.TAKEOFF_EDIT)
    document = revision.document
    if document.purged_at:
        raise conflict("This document's content was permanently deleted.")
    if document.category != "SPECIFICATION":
        raise invalid("Only specifications have a requirement register.")
    if revision.status not in {"READY", "NEEDS_REVIEW"}:
        raise conflict("This specification is still being processed, or could not be read.", "processing")
    found = build_register(ctx.db, revision)
    ctx.audit(
        "requirements.read",
        f"Read {found} clauses of {document.title}, revision {revision.label}",
        project_id=document.project_id,
        target=("DOCUMENT", document.id),
    )
    ctx.db.commit()
    return [requirement_out(r) for r in register(ctx.db, [document.project_id])]


class DecideIn(In):
    status: Status
    note: str = Field(default="", max_length=1000)


@router.patch("/{requirement_id}", response_model=RequirementOut)
def review_requirement(requirement_id: str, body: DecideIn, ctx: CtxDep):
    row = ctx.db.get(Requirement, requirement_id)
    if row is None:
        raise not_found("Requirement")
    try:
        revision = ctx.revision(row.revision_id, Perm.TAKEOFF_EDIT)
    except ApiError as exc:
        raise not_found("Requirement") if exc.status == 404 else exc from None
    if body.status == "NOT_APPLICABLE" and len(body.note) < 3:
        raise invalid("Say why this requirement does not apply.", {"note": "Enter a reason."})
    row.status, row.note = body.status, body.note
    row.reviewed_by_id, row.reviewed_at = (None, None) if body.status == "OPEN" else (ctx.user.id, utcnow())
    word = {"OPEN": "Reopened", "CONFIRMED": "Confirmed", "NOT_APPLICABLE": "Marked as not applicable"}[body.status]
    ctx.audit(
        "requirements.reviewed",
        f"{word}: {row.section} {row.clause}",
        project_id=revision.document.project_id,
        target=("REQUIREMENT", row.id),
    )
    ctx.db.commit()
    ctx.db.refresh(row)
    return requirement_out(row)
