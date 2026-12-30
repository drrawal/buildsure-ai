"""Marks that people put on a drawing: numbered notes that stay with one revision until someone resolves them.

A mark is an opinion of a person. It never changes a finding, a submittal or an approval.
"""

from typing import Literal

from fastapi import APIRouter
from pydantic import Field, field_validator
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import selectinload

from app.core.context import Ctx, CtxDep
from app.core.db import utcnow
from app.core.errors import ApiError, conflict, invalid, not_found
from app.core.permissions import ROLE_PERMISSIONS, Perm
from app.core.schemas import In, Ok, Out, UserRef, datetime
from app.models import Comment, DocumentRevision, Markup, Page, SubmittalDocument

router = APIRouter(prefix="/markups", tags=["markups"])

Kind = Literal["BOX", "CLOUD", "ARROW", "TEXT", "HIGHLIGHT"]
Severity = Literal["MUST_RESOLVE", "ADVISORY"]


class MarkupIn(In):
    revision_id: str
    page_number: int = Field(ge=1)
    kind: Kind
    points: list[float] = Field(min_length=4, max_length=4)
    body: str = Field(min_length=1, max_length=2000)
    severity: Severity

    @field_validator("points")
    @classmethod
    def finite(cls, points: list[float]) -> list[float]:
        if any(abs(p) > 100_000 or p != p for p in points):
            raise ValueError("The position is not valid.")
        return [round(p, 2) for p in points]


class MarkupEdit(In):
    body: str | None = Field(default=None, min_length=1, max_length=2000)
    severity: Severity | None = None
    resolved: bool | None = None


class MarkupOut(Out):
    id: str
    number: int
    document_id: str
    document_title: str
    revision_id: str
    page_number: int
    kind: Kind
    points: list[float]
    body: str
    severity: Severity
    replies: int
    created_by: UserRef
    created_at: datetime
    resolved_by: UserRef | None
    resolved_at: datetime | None
    can_edit: bool  # change the text or remove the mark
    can_resolve: bool


def load_markup(ctx: Ctx, markup_id: str, perm: Perm | None = None) -> Markup:
    markup = ctx.db.get(Markup, markup_id)
    if markup is None or markup.removed_at:
        raise not_found("Markup")
    try:
        revision = ctx.revision(markup.revision_id, perm)
    except ApiError as exc:
        raise not_found("Markup") if exc.status == 404 else exc from None
    if perm and revision.document.purged_at:
        raise conflict("This document's content was permanently deleted.")
    return markup


def _outs(ctx: Ctx, markups: list[Markup]) -> list[MarkupOut]:
    ids = [m.id for m in markups]
    replies = dict(
        ctx.db.execute(
            select(Comment.target_id, func.count())
            .where(Comment.target_type == "MARKUP", Comment.target_id.in_(ids))
            .group_by(Comment.target_id)
        ).all()
    )
    allowed = {}
    for project_id in {m.revision.document.project_id for m in markups}:
        role = ctx.project_role(project_id)
        allowed[project_id] = ROLE_PERMISSIONS[role] if role else frozenset()
    outs = []
    for m in markups:
        document = m.revision.document
        perms = allowed[document.project_id]
        mine = m.created_by_id == ctx.user.id and Perm.COMMENT in perms
        outs.append(
            MarkupOut(
                id=m.id, number=m.number, document_id=document.id, document_title=document.title,
                revision_id=m.revision_id, page_number=m.page_number, kind=m.kind, points=m.points, body=m.body,
                severity=m.severity, replies=replies.get(m.id, 0), created_by=UserRef.model_validate(m.created_by),
                created_at=m.created_at, resolved_at=m.resolved_at,
                resolved_by=UserRef.model_validate(m.resolved_by) if m.resolved_by else None,
                can_edit=mine, can_resolve=mine or Perm.FINDING_DECIDE in perms,
            )
        )  # fmt: skip
    return outs


@router.get("", response_model=list[MarkupOut])
def list_markups(ctx: CtxDep, revision_id: str | None = None, submittal_id: str | None = None):
    """The marks on one revision, or on every document of a submittal."""
    if (revision_id is None) == (submittal_id is None):
        raise invalid("Choose a revision or a submittal.")
    if revision_id:
        revisions = [ctx.revision(revision_id).id]
    else:
        submittal = ctx.submittal(submittal_id)
        links = select(SubmittalDocument.revision_id).where(SubmittalDocument.submittal_id == submittal.id)
        revisions = list(ctx.db.scalars(links))
    rows = ctx.db.scalars(
        select(Markup)
        .where(Markup.revision_id.in_(revisions), Markup.removed_at.is_(None))
        .options(selectinload(Markup.revision).selectinload(DocumentRevision.document))
        .order_by(Markup.revision_id, Markup.number)
    )
    return _outs(ctx, list(rows))


@router.post("", response_model=MarkupOut, status_code=201)
def add_markup(body: MarkupIn, ctx: CtxDep):
    revision = ctx.revision(body.revision_id, Perm.COMMENT)
    if revision.document.purged_at:
        raise conflict("This document's content was permanently deleted.")
    page = ctx.db.scalar(select(Page).where(Page.revision_id == revision.id, Page.number == body.page_number))
    if page is None:
        raise invalid("That page does not exist, or the document is still being processed.")
    # A little outside the sheet is a hand slipping; the mark is kept on the page.
    limits = page.width, page.height, page.width, page.height
    points = [min(max(p, 0), limit) for p, limit in zip(body.points, limits, strict=True)]
    if body.kind != "ARROW":
        points = [min(points[0], points[2]), min(points[1], points[3]),
                  max(points[0], points[2]), max(points[1], points[3])]  # fmt: skip
    if max(abs(points[2] - points[0]), abs(points[3] - points[1])) < 2:
        raise invalid("The mark is too small to see. Draw it larger.")
    last = ctx.db.scalar(select(func.max(Markup.number)).where(Markup.revision_id == revision.id)) or 0
    markup = Markup(**body.model_dump(exclude={"points"}), points=points, number=last + 1, created_by_id=ctx.user.id)
    ctx.db.add(markup)
    try:
        ctx.db.flush()
    except IntegrityError:
        ctx.db.rollback()
        raise conflict("Someone else added a mark at the same moment. Try again.") from None
    ctx.audit("markup.added", f"Marked up {revision.document.title}, revision {revision.label}, page {page.number}",
              project_id=revision.document.project_id, target=("DOCUMENT", revision.document_id))  # fmt: skip
    ctx.db.commit()
    return _outs(ctx, [markup])[0]


def _record(ctx: Ctx, markup: Markup, action: str, verb: str) -> None:
    document = markup.revision.document
    ctx.audit(f"markup.{action}", f"{verb} mark {markup.number} on {document.title}, revision {markup.revision.label}",
              project_id=document.project_id, target=("DOCUMENT", document.id))  # fmt: skip


@router.patch("/{markup_id}", response_model=MarkupOut)
def edit_markup(markup_id: str, body: MarkupEdit, ctx: CtxDep):
    markup = load_markup(ctx, markup_id, Perm.COMMENT)
    may = _outs(ctx, [markup])[0]
    if (body.body is not None or body.severity is not None) and not may.can_edit:
        raise ApiError(403, "forbidden", "Only the person who made this mark can change it.")
    if body.resolved is not None and not may.can_resolve:
        raise ApiError(403, "forbidden", "Only the person who made this mark or a reviewer can resolve it.")
    if body.body is not None or body.severity is not None:
        markup.body = body.body or markup.body
        markup.severity = body.severity or markup.severity
        _record(ctx, markup, "edited", "Changed")
    if body.resolved is not None and body.resolved != bool(markup.resolved_at):
        markup.resolved_at = utcnow() if body.resolved else None
        markup.resolved_by_id = ctx.user.id if body.resolved else None
        _record(ctx, markup, "resolved" if body.resolved else "reopened", "Resolved" if body.resolved else "Reopened")
    ctx.db.commit()
    ctx.db.refresh(markup)
    return _outs(ctx, [markup])[0]


@router.delete("/{markup_id}", response_model=Ok)
def remove_markup(markup_id: str, ctx: CtxDep):
    markup = load_markup(ctx, markup_id, Perm.COMMENT)
    if not _outs(ctx, [markup])[0].can_edit:
        raise ApiError(403, "forbidden", "Only the person who made this mark can remove it.")
    markup.removed_at = utcnow()
    _record(ctx, markup, "removed", "Removed")
    ctx.db.commit()
    return Ok()
