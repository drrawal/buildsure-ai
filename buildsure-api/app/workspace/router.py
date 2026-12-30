"""Dashboard, activity, comments, notifications, saved filters and processing runs."""

from bisect import bisect_left
from datetime import date, datetime, timedelta
from typing import Literal

from fastapi import APIRouter, Query
from pydantic import Field
from sqlalchemy import func, select, update
from sqlalchemy.orm import selectinload

from app.admin.router import AuditOut
from app.agents.catalog import agents, skills
from app.compliance.queries import finding_counts
from app.compliance.router import QueueItem, review_queue
from app.core.context import Ctx, CtxDep
from app.core.db import utcnow
from app.core.errors import conflict, not_found
from app.core.permissions import Perm
from app.core.schemas import In, Ok, Out, UserRef
from app.documents.router import RunOut
from app.markups.router import load_markup
from app.models import (
    AuditEvent,
    Comment,
    ComplianceRun,
    Decision,
    Document,
    DocumentRevision,
    ExtractionRun,
    Finding,
    Notification,
    Project,
    Rfi,
    SavedFilter,
    Submittal,
)
from app.projects.router import ProjectOut, _counted
from app.revisions.router import ImpactOut, impacts
from app.submittals.router import SubmittalOut, submittal_outs

router = APIRouter(tags=["workspace"])


class AgentRunOut(RunOut):
    document_id: str
    document_title: str
    revision_id: str
    revision_label: str
    project_id: str
    progress: str


def _runs(ctx: Ctx, project_ids: list[str], limit: int) -> list[AgentRunOut]:
    rows = ctx.db.scalars(
        select(ExtractionRun)
        .join(DocumentRevision, DocumentRevision.id == ExtractionRun.revision_id)
        .join(Document)
        .where(Document.project_id.in_(project_ids))
        .options(selectinload(ExtractionRun.revision).selectinload(DocumentRevision.document))
        .order_by(ExtractionRun.started_at.desc())
        .limit(limit)
    )
    return [
        AgentRunOut(
            **RunOut.model_validate(r).model_dump(), document_id=r.revision.document_id,
            document_title=r.revision.document.title, revision_id=r.revision_id,
            revision_label=r.revision.label, project_id=r.revision.document.project_id,
            progress=r.revision.status_detail if r.status == "RUNNING" else "",
        )
        for r in rows
    ]  # fmt: skip


@router.get("/agent-runs", response_model=list[AgentRunOut])
def agent_runs(ctx: CtxDep, project_id: str | None = None, limit: int = Query(default=50, ge=1, le=200)):
    """Document processing runs."""
    return _runs(ctx, ctx.project_ids(project_id), limit)


class AgentSkillOut(Out):
    name: str
    description: str
    instructions: str


class AgentOut(Out):
    name: str
    title: str
    description: str
    instructions: str
    skills: list[AgentSkillOut]


@router.get("/agents", response_model=list[AgentOut])
def list_agents(_: CtxDep):
    """Who does what in the review pipeline, from the AGENT.md and SKILL.md files, in the order they run."""
    known = skills()
    return [
        AgentOut(name=a.name, title=a.title, description=a.description, instructions=a.instructions,
                 skills=[AgentSkillOut.model_validate(known[s]) for s in a.skills])
        for a in agents().values()
    ]  # fmt: skip


def _activity(ctx: Ctx, project_ids: list[str], limit: int) -> list[AuditEvent]:
    return list(
        ctx.db.scalars(
            select(AuditEvent)
            .where(AuditEvent.project_id.in_(project_ids), AuditEvent.action != "document.opened")
            .order_by(AuditEvent.created_at.desc())
            .limit(limit)
        )
    )


@router.get("/activity", response_model=list[AuditOut])
def activity(ctx: CtxDep, project_id: str | None = None, limit: int = Query(default=50, ge=1, le=200)):
    return _activity(ctx, ctx.project_ids(project_id), limit)


class WeekOut(Out):
    week_start: str
    decisions: int
    documents: int


class ReviewProgress(Out):
    submittal: SubmittalOut
    to_decide: int
    decided: int
    units_to_match: int


def _review_progress(ctx: Ctx, project_ids: list[str], queue: list[QueueItem]) -> list[ReviewProgress]:
    """Open reviews: the signed-in person's own first, then the most urgent."""
    waiting: dict[str, list[QueueItem]] = {}
    for item in queue:
        waiting.setdefault(item.submittal_id, []).append(item)
    rows = ctx.db.scalars(
        select(Submittal).where(
            Submittal.project_id.in_(project_ids),
            Submittal.status.in_(["AI_REVIEW_COMPLETE", "PENDING_HUMAN_REVIEW"]),
        )
    )
    result = []
    for s in submittal_outs(ctx, list(rows)):
        left = waiting.get(s.id, [])
        total = s.counts.get("FAIL", 0) + s.counts.get("NEEDS_REVIEW", 0)
        units = {i.finding.equipment_tag for i in left if i.finding.issue == "MATCH"}
        result.append(
            ReviewProgress(submittal=s, to_decide=len(left), decided=total - len(left), units_to_match=len(units))
        )
    rank = {"HIGH": 0, "NORMAL": 1, "LOW": 2}
    return sorted(
        result,
        key=lambda r: (
            not (r.submittal.reviewer and r.submittal.reviewer.id == ctx.user.id),
            r.submittal.due_date or date.max,
            rank[r.submittal.priority],
        ),
    )


class DayOut(Out):
    """Totals at the end of one day (UTC)."""

    day: date
    projects: int
    documents: int
    pending_submittals: int
    reviews: int
    rfis: int
    open_rfis: int


PENDING = ("DRAFT", "SUBMITTED", "PROCESSING")


def _trend(ctx: Ctx, ids: list[str], count: int = 366) -> list[DayOut]:
    """How the dashboard totals grew, worked out from the dates already on each record."""
    db = ctx.db
    projects = db.scalars(select(Project.created_at).where(Project.id.in_(ids))).all()
    documents = db.scalars(
        select(Document.created_at).where(Document.project_id.in_(ids), Document.purged_at.is_(None))
    ).all()
    reviewed = dict(
        db.execute(
            select(ComplianceRun.submittal_id, func.min(ComplianceRun.created_at))
            .join(Submittal, Submittal.id == ComplianceRun.submittal_id)
            .where(Submittal.project_id.in_(ids))
            .group_by(ComplianceRun.submittal_id)
        ).all()
    )
    submittals = db.execute(
        select(Submittal.id, Submittal.status, Submittal.created_at).where(Submittal.project_id.in_(ids))
    ).all()
    closed = dict(
        db.execute(
            select(AuditEvent.target_id, func.max(AuditEvent.created_at))
            .where(AuditEvent.project_id.in_(ids), AuditEvent.action == "rfi.status")
            .group_by(AuditEvent.target_id)
        ).all()
    )
    rfis = db.execute(select(Rfi.id, Rfi.status, Rfi.created_at, Rfi.submitted_at).where(Rfi.project_id.in_(ids))).all()
    sent = [(r.id, r.status, r.submitted_at or r.created_at) for r in rfis if r.status != "DRAFT"]

    series = {
        "projects": (projects, []),
        "documents": (documents, []),
        # A submittal stops waiting when its first review ran, unless it was sent back since.
        "pending_submittals": (
            [s.created_at for s in submittals],
            [reviewed.get(s.id, s.created_at) for s in submittals if s.status not in PENDING],
        ),
        "reviews": (list(reviewed.values()), []),
        "rfis": ([r.created_at for r in rfis], []),
        "open_rfis": ([at for _, _, at in sent], [closed.get(i, at) for i, status, at in sent if status == "CLOSED"]),
    }
    days = {key: (sorted(t.date() for t in on), sorted(t.date() for t in off)) for key, (on, off) in series.items()}
    today = utcnow().date()
    result = []
    for n in range(count - 1, -1, -1):
        day = today - timedelta(days=n)
        after = day + timedelta(days=1)
        totals = {key: bisect_left(on, after) - bisect_left(off, after) for key, (on, off) in days.items()}
        result.append(DayOut(day=day, **totals))
    return result


class DashboardOut(Out):
    active_projects: int
    total_documents: int
    pending_submittals: int
    compliance_reviews: int
    open_rfis: int
    needs_attention: int
    findings: dict[str, int]
    projects: list[ProjectOut]
    reviews: list[ReviewProgress]
    queue: list[QueueItem]
    revision_alerts: list[ImpactOut]
    activity: list[AuditOut]
    runs: list[AgentRunOut]
    weeks: list[WeekOut]
    trend: list[DayOut]


def _weeks(ctx: Ctx, ids: list[str], count: int = 8) -> list[WeekOut]:
    today = utcnow().date()
    monday = today - timedelta(days=today.weekday())
    starts = [monday - timedelta(weeks=n) for n in range(count - 1, -1, -1)]
    decided = ctx.db.scalars(
        select(Decision.created_at)
        .join(Finding, Finding.id == Decision.finding_id)
        .join(Submittal, Submittal.id == Finding.submittal_id)
        .where(Submittal.project_id.in_(ids))
    ).all()
    uploaded = ctx.db.scalars(
        select(DocumentRevision.created_at).join(Document).where(Document.project_id.in_(ids))
    ).all()

    def within(times: list[datetime], start) -> int:  # noqa: ANN001
        return sum(start <= t.date() < start + timedelta(days=7) for t in times)

    return [
        WeekOut(week_start=s.isoformat(), decisions=within(decided, s), documents=within(uploaded, s)) for s in starts
    ]


@router.get("/dashboard", response_model=DashboardOut)
def dashboard(ctx: CtxDep, project_id: str | None = None):
    db, ids = ctx.db, ctx.project_ids(project_id)

    def count(model, *where) -> int:  # noqa: ANN001
        return db.scalar(select(func.count()).select_from(model).where(model.project_id.in_(ids), *where))

    projects = list(db.scalars(select(Project).where(Project.id.in_(ids)).order_by(Project.name)))
    queue = review_queue(ctx, project_id)
    alerts = impacts(ctx, ids)
    findings: dict[str, int] = {}
    for counts in finding_counts(db, ids, by="project").values():
        for status, n in counts.items():
            findings[status] = findings.get(status, 0) + n
    failed = db.scalar(
        select(func.count())
        .select_from(DocumentRevision)
        .join(Document)
        .where(Document.project_id.in_(ids), DocumentRevision.status == "FAILED")
    )
    return DashboardOut(
        active_projects=sum(p.status == "ACTIVE" for p in projects),
        total_documents=count(Document, Document.purged_at.is_(None)),
        pending_submittals=count(Submittal, Submittal.status.in_(PENDING)),
        compliance_reviews=count(Submittal, Submittal.status.in_(["AI_REVIEW_COMPLETE", "PENDING_HUMAN_REVIEW"])),
        open_rfis=count(Rfi, Rfi.status.in_(["OPEN", "ANSWERED"])),
        needs_attention=len(queue) + len(alerts) + failed,
        findings=findings,
        projects=_counted(ctx, projects),
        reviews=_review_progress(ctx, ids, queue),
        # Unconfirmed matches are shown with their review: one answer settles a dozen of these.
        queue=[q for q in queue if q.finding.issue != "MATCH"][:6],
        revision_alerts=alerts[:8],
        activity=_activity(ctx, ids, 10),
        runs=_runs(ctx, ids, 6),
        weeks=_weeks(ctx, ids),
        trend=_trend(ctx, ids),
    )  # fmt: skip


# --- Comments -------------------------------------------------------------------------------------


class CommentIn(In):
    target_type: Literal["DOCUMENT", "FINDING", "SUBMITTAL", "MARKUP"]
    target_id: str
    body: str = Field(min_length=1, max_length=5000)


class CommentOut(Out):
    id: str
    body: str
    created_at: datetime
    user: UserRef


def _target_project(ctx: Ctx, kind: str, target_id: str, perm: Perm | None = None) -> str:
    if kind == "DOCUMENT":
        document = ctx.document(target_id, perm)
        if perm and document.purged_at:
            raise conflict("This document's content was permanently deleted.")
        return document.project_id
    if kind == "SUBMITTAL":
        return ctx.submittal(target_id, perm).project_id
    if kind == "MARKUP":
        return load_markup(ctx, target_id, perm).revision.document.project_id
    finding = ctx.db.get(Finding, target_id)
    if finding is None:
        raise not_found("Finding")
    return ctx.submittal(finding.submittal_id, perm).project_id


@router.get("/comments", response_model=list[CommentOut])
def comments(target_type: Literal["DOCUMENT", "FINDING", "SUBMITTAL", "MARKUP"], target_id: str, ctx: CtxDep):
    _target_project(ctx, target_type, target_id)
    return ctx.db.scalars(
        select(Comment)
        .where(Comment.target_type == target_type, Comment.target_id == target_id)
        .order_by(Comment.created_at)
    )


@router.post("/comments", response_model=CommentOut, status_code=201)
def add_comment(body: CommentIn, ctx: CtxDep):
    project_id = _target_project(ctx, body.target_type, body.target_id, Perm.COMMENT)
    comment = Comment(project_id=project_id, user_id=ctx.user.id, **body.model_dump())
    ctx.db.add(comment)
    ctx.audit("comment.added", f"Commented on a {body.target_type.lower()}", project_id=project_id,
              target=(body.target_type, body.target_id))  # fmt: skip
    ctx.db.commit()
    return comment


# --- Notifications --------------------------------------------------------------------------------


class NotificationOut(Out):
    id: str
    kind: str
    title: str
    link: str
    read_at: datetime | None
    created_at: datetime


class NotificationsOut(Out):
    unread: int
    items: list[NotificationOut]


@router.get("/notifications", response_model=NotificationsOut)
def notifications(ctx: CtxDep):
    mine = (Notification.user_id == ctx.user.id, Notification.organization_id == ctx.org.id)
    return NotificationsOut(
        unread=ctx.db.scalar(select(func.count()).where(*mine, Notification.read_at.is_(None))),
        items=list(
            ctx.db.scalars(select(Notification).where(*mine).order_by(Notification.created_at.desc()).limit(50))
        ),
    )


class ReadIn(In):
    ids: list[str] | None = None  # None marks everything as read


@router.post("/notifications/read", response_model=Ok)
def mark_read(body: ReadIn, ctx: CtxDep):
    query = update(Notification).where(
        Notification.user_id == ctx.user.id,
        Notification.organization_id == ctx.org.id,
        Notification.read_at.is_(None),
    )
    if body.ids is not None:
        query = query.where(Notification.id.in_(body.ids))
    ctx.db.execute(query.values(read_at=utcnow()))
    ctx.db.commit()
    return Ok()


# --- Saved filters --------------------------------------------------------------------------------


class FilterIn(In):
    scope: Literal["REVIEW_QUEUE"]
    name: str = Field(min_length=1, max_length=80)
    filters: dict[str, str]


class FilterOut(Out):
    id: str
    name: str
    filters: dict[str, str]


@router.get("/saved-filters", response_model=list[FilterOut])
def saved_filters(scope: Literal["REVIEW_QUEUE"], ctx: CtxDep):
    return ctx.db.scalars(
        select(SavedFilter)
        .where(
            SavedFilter.user_id == ctx.user.id, SavedFilter.organization_id == ctx.org.id, SavedFilter.scope == scope
        )
        .order_by(SavedFilter.name)
    )


@router.post("/saved-filters", response_model=FilterOut, status_code=201)
def save_filter(body: FilterIn, ctx: CtxDep):
    row = SavedFilter(user_id=ctx.user.id, organization_id=ctx.org.id, **body.model_dump())
    ctx.db.add(row)
    ctx.db.commit()
    return row


@router.delete("/saved-filters/{filter_id}", response_model=Ok)
def delete_filter(filter_id: str, ctx: CtxDep):
    row = ctx.db.get(SavedFilter, filter_id)
    if row is None or row.user_id != ctx.user.id:
        raise not_found("Saved filter")
    ctx.db.delete(row)
    ctx.db.commit()
    return Ok()
