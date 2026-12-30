import re
from datetime import date, datetime, timedelta
from typing import Annotated, Literal

from fastapi import APIRouter
from pydantic import Field, StringConstraints
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.agents.hvac_compliance_agent.agent import review_submittal
from app.compliance.queries import current_findings, finding_counts, unresolved
from app.compliance.service import (
    APPROVED,
    OFFICIAL,
    check_ready,
    load_sources,
    notify_review_ready,
    tags_in,
)
from app.core.context import Ctx, CtxDep
from app.core.db import utcnow
from app.core.errors import conflict, invalid
from app.core.permissions import Perm
from app.core.schemas import In, Ok, Out, UserRef
from app.models import (
    ComplianceRun,
    DocumentRevision,
    EquipmentMatch,
    ReviewTime,
    Submittal,
    SubmittalDecision,
    SubmittalDocument,
)
from app.rules.engine import Status, overall

router = APIRouter(prefix="/submittals", tags=["submittals"])

SubmittalStatus = Literal[
    "DRAFT", "SUBMITTED", "PROCESSING", "AI_REVIEW_COMPLETE", "PENDING_HUMAN_REVIEW",
    "APPROVED", "APPROVED_AS_NOTED", "REJECTED", "RESUBMISSION_REQUIRED",
]  # fmt: skip
Role = Literal["PRODUCT_DATA", "SCHEDULE", "SPECIFICATION", "DRAWING"]
Priority = Literal["LOW", "NORMAL", "HIGH"]
Tag = Annotated[str, StringConstraints(strip_whitespace=True, to_upper=True, min_length=1, max_length=80)]


class AttachmentIn(In):
    revision_id: str
    role: Role


class SubmittalIn(In):
    number: str = Field(min_length=1, max_length=50)
    title: str = Field(min_length=1, max_length=300)
    spec_section: str = Field(default="", max_length=80)
    manufacturer: str = Field(default="", max_length=120)
    equipment_tags: list[Tag] = []
    due_date: date | None = None
    priority: Priority = "NORMAL"
    needed_on_site: date | None = None
    lead_time_weeks: int | None = Field(default=None, ge=0, le=156)
    reviewer_id: str | None = None
    documents: list[AttachmentIn] = []


class SubmittalCreate(SubmittalIn):
    project_id: str


class AttachmentOut(Out):
    revision_id: str
    role: Role
    document_id: str
    document_title: str
    revision_label: str
    status: str
    latest_revision_id: str
    latest_revision_label: str


class OfficialDecisionOut(Out):
    id: str
    status: SubmittalStatus
    comment: str
    created_at: datetime
    user: UserRef


class MatchOut(Out):
    scheduled_tag: str
    submitted_tag: str | None
    status: Literal["EXACT", "SUGGESTED", "CONFIRMED", "UNMATCHED"]
    confirmed_by: UserRef | None
    confirmed_at: datetime | None


class RunRef(Out):
    id: str
    trigger: str
    overall: str
    counts: dict[str, int]
    created_at: datetime
    created_by: UserRef


class SubmittalOut(Out):
    id: str
    project_id: str
    project_name: str
    number: str
    title: str
    spec_section: str
    manufacturer: str
    status: SubmittalStatus
    equipment_tags: list[str]
    due_date: date | None
    overdue: bool
    priority: Priority
    reviewer: UserRef | None
    created_by: UserRef
    created_at: datetime
    counts: dict[str, int]
    overall: Literal["PASS", "FAIL", "NEEDS_REVIEW"] | None
    revision: int
    supersedes_id: str | None
    superseded_by_id: str | None
    needed_on_site: date | None
    lead_time_weeks: int | None
    approve_by: date | None  # the last day an approval still allows delivery in time
    delivery_at_risk: bool
    waiting_on: UserRef | None  # whose turn it is


class SubmittalDetail(SubmittalOut):
    documents: list[AttachmentOut]
    matches: list[MatchOut]
    submitted_tags: list[str]
    runs: list[RunRef]
    official_decisions: list[OfficialDecisionOut]
    unresolved_count: int


SENT_BACK = {"REJECTED", "RESUBMISSION_REQUIRED"}
IN_REVIEW = {"AI_REVIEW_COMPLETE", "PENDING_HUMAN_REVIEW"}


def _turn(s: Submittal, replaced: bool) -> UserRef | None:
    if s.status in IN_REVIEW:
        person = s.reviewer
    elif s.status in {"DRAFT", "SUBMITTED"} or (s.status in SENT_BACK and not replaced):
        person = s.created_by
    else:
        person = None
    return UserRef.model_validate(person) if person else None


def _successors(ctx: Ctx, ids: list[str]) -> dict[str, str]:
    rows = ctx.db.execute(select(Submittal.supersedes_id, Submittal.id).where(Submittal.supersedes_id.in_(ids)))
    return dict(rows.all())


def submittal_outs(ctx: Ctx, submittals: list[Submittal]) -> list[SubmittalOut]:
    counts = finding_counts(ctx.db, [s.id for s in submittals], by="submittal")
    newer = _successors(ctx, [s.id for s in submittals])
    today = utcnow().date()
    results = []
    for s in submittals:
        own = counts.get(s.id, {})
        approve_by = s.needed_on_site - timedelta(weeks=s.lead_time_weeks or 0) if s.needed_on_site else None
        results.append(
            SubmittalOut(
                **{k: getattr(s, k) for k in (
                    "id", "project_id", "number", "title", "spec_section", "manufacturer", "status",
                    "equipment_tags", "due_date", "priority", "created_at", "revision", "supersedes_id",
                    "needed_on_site", "lead_time_weeks")},
                project_name=s.project.name,
                overdue=bool(s.due_date and s.due_date < today and s.status not in OFFICIAL),
                reviewer=UserRef.model_validate(s.reviewer) if s.reviewer else None,
                created_by=UserRef.model_validate(s.created_by),
                counts=own,
                overall=overall([Status(k) for k in own]) if own else None,
                superseded_by_id=newer.get(s.id),
                approve_by=approve_by,
                delivery_at_risk=bool(
                    approve_by and approve_by < today and s.status not in APPROVED and s.id not in newer
                ),
                waiting_on=_turn(s, s.id in newer),
            )
        )  # fmt: skip
    return results


def _attachment(link: SubmittalDocument) -> AttachmentOut:
    document = link.revision.document
    latest = document.revisions[-1]
    return AttachmentOut(
        revision_id=link.revision_id, role=link.role, document_id=document.id, document_title=document.title,
        revision_label=link.revision.label, status=link.revision.status,
        latest_revision_id=latest.id, latest_revision_label=latest.label,
    )  # fmt: skip


def _detail(ctx: Ctx, submittal: Submittal) -> SubmittalDetail:
    db = ctx.db
    matches = db.scalars(
        select(EquipmentMatch).where(EquipmentMatch.submittal_id == submittal.id).order_by(EquipmentMatch.scheduled_tag)
    )
    runs = db.scalars(
        select(ComplianceRun)
        .where(ComplianceRun.submittal_id == submittal.id)
        .order_by(ComplianceRun.created_at.desc())
    )
    return SubmittalDetail(
        **submittal_outs(ctx, [submittal])[0].model_dump(),
        documents=[_attachment(d) for d in submittal.documents],
        matches=[MatchOut.model_validate(m) for m in matches],
        submitted_tags=tags_in(load_sources(db, submittal).submitted),
        runs=[RunRef.model_validate(r) for r in runs],
        official_decisions=[OfficialDecisionOut.model_validate(d) for d in submittal.official_decisions],
        unresolved_count=len(unresolved(current_findings(db, [submittal.id]))),
    )


@router.get("", response_model=list[SubmittalOut])
def list_submittals(ctx: CtxDep, project_id: str | None = None):
    query = (
        select(Submittal)
        .where(Submittal.project_id.in_(ctx.project_ids(project_id)))
        .options(selectinload(Submittal.project), selectinload(Submittal.reviewer), selectinload(Submittal.created_by))
        .order_by(Submittal.created_at.desc())
    )
    return submittal_outs(ctx, list(ctx.db.scalars(query)))


def _apply(ctx: Ctx, submittal: Submittal, body: SubmittalIn) -> None:
    taken = ctx.db.scalar(
        select(Submittal.id).where(Submittal.project_id == submittal.project_id, Submittal.number == body.number)
    )
    if taken and taken != submittal.id:
        raise conflict(f"Submittal number {body.number} is already in use on this project.", "duplicate")
    wanted = {d.revision_id: d.role for d in body.documents}
    if len(wanted) != len(body.documents):
        raise invalid("A document can be attached only once.")
    for revision_id in wanted:
        revision: DocumentRevision = ctx.revision(revision_id)
        if revision.document.project_id != submittal.project_id:
            raise invalid("An attached document belongs to another project.")
    for key in ("number", "title", "spec_section", "manufacturer", "due_date", "priority", "needed_on_site",
                "lead_time_weeks"):  # fmt: skip
        setattr(submittal, key, getattr(body, key))
    submittal.equipment_tags = list(dict.fromkeys(body.equipment_tags))
    submittal.reviewer_id = ctx.member(submittal.project_id, body.reviewer_id)
    kept = [d for d in submittal.documents if d.revision_id in wanted]
    for link in kept:
        link.role = wanted.pop(link.revision_id)
    submittal.documents = kept + [SubmittalDocument(revision_id=r, role=role) for r, role in wanted.items()]


@router.post("", response_model=SubmittalDetail, status_code=201)
def create_submittal(body: SubmittalCreate, ctx: CtxDep):
    ctx.project(body.project_id, Perm.SUBMITTAL_EDIT)
    submittal = Submittal(project_id=body.project_id, created_by_id=ctx.user.id, documents=[])
    _apply(ctx, submittal, body)
    ctx.db.add(submittal)
    ctx.db.flush()
    ctx.audit("submittal.created", f"Created submittal {submittal.number}", project_id=submittal.project_id,
              target=("SUBMITTAL", submittal.id))  # fmt: skip
    ctx.db.commit()
    ctx.db.refresh(submittal)
    return _detail(ctx, submittal)


@router.get("/{submittal_id}", response_model=SubmittalDetail)
def get_submittal(submittal_id: str, ctx: CtxDep):
    return _detail(ctx, ctx.submittal(submittal_id))


@router.put("/{submittal_id}", response_model=SubmittalDetail)
def update_submittal(submittal_id: str, body: SubmittalIn, ctx: CtxDep):
    """Edit details or attachments. Changed attachments need a new review; it never starts by itself."""
    submittal = ctx.submittal(submittal_id, Perm.SUBMITTAL_EDIT)
    if submittal.status in APPROVED:
        raise conflict("This submittal is approved. Create a new submittal for changes.", "already_approved")
    if _successors(ctx, [submittal.id]):
        raise conflict("A newer revision replaced this submittal. Edit that one instead.", "superseded")
    old_reviewer = submittal.reviewer_id
    before = {(d.revision_id, d.role) for d in submittal.documents}, list(submittal.equipment_tags)
    _apply(ctx, submittal, body)
    after = {(d.revision_id, d.role) for d in submittal.documents}, list(submittal.equipment_tags)
    if before != after and submittal.status != "DRAFT":
        submittal.status = "SUBMITTED"
    elif submittal.status in {"AI_REVIEW_COMPLETE", "PENDING_HUMAN_REVIEW"}:
        submittal.status = "PENDING_HUMAN_REVIEW" if submittal.reviewer_id else "AI_REVIEW_COMPLETE"
        if submittal.reviewer_id != old_reviewer:
            ctx.notify(submittal.reviewer_id, "review_assigned", f"{submittal.number} is assigned to you",
                       f"/submittals/{submittal.id}/review")  # fmt: skip
    ctx.audit("submittal.updated", f"Edited submittal {submittal.number}", project_id=submittal.project_id,
              target=("SUBMITTAL", submittal.id))  # fmt: skip
    ctx.db.commit()
    ctx.db.refresh(submittal)
    return _detail(ctx, submittal)


@router.post("/{submittal_id}/submit", response_model=SubmittalDetail)
def submit(submittal_id: str, ctx: CtxDep):
    """Send a draft for review. The review runs now, or as soon as its documents finish processing."""
    submittal = ctx.submittal(submittal_id, Perm.SUBMITTAL_EDIT)
    if submittal.status not in {"DRAFT", "SUBMITTED"}:
        raise conflict("This submittal has already been sent for review.")
    if check_ready(submittal):
        review_submittal(ctx.db, submittal, ctx.user.id, "EVALUATE")
        notify_review_ready(ctx.db, submittal)
    else:
        submittal.status = "PROCESSING"
    ctx.audit("submittal.submitted", f"Sent {submittal.number} for review", project_id=submittal.project_id,
              target=("SUBMITTAL", submittal.id))  # fmt: skip
    ctx.db.commit()
    return _detail(ctx, submittal)


@router.post("/{submittal_id}/resubmit", response_model=SubmittalDetail, status_code=201)
def resubmit(submittal_id: str, ctx: CtxDep):
    """Start the next revision of a submittal that was sent back.

    The old one keeps its findings and decisions. The new draft uses the latest revision of each document.
    """
    old = ctx.submittal(submittal_id, Perm.SUBMITTAL_EDIT)
    if old.status not in SENT_BACK:
        raise conflict("Only a submittal that was sent back needs a new revision.")
    if _successors(ctx, [old.id]):
        raise conflict("This submittal already has a newer revision.", "superseded")
    base = re.sub(r"-R\d+$", "", old.number) if old.revision else old.number
    number = f"{base}-R{old.revision + 1}"
    taken = select(Submittal.id).where(Submittal.project_id == old.project_id, Submittal.number == number)
    if len(number) > 50 or ctx.db.scalar(taken):
        raise conflict(f"The number {number} cannot be used. Create a new submittal instead.", "duplicate")
    copied = ("project_id", "title", "spec_section", "manufacturer", "equipment_tags", "priority", "reviewer_id",
              "needed_on_site", "lead_time_weeks")  # fmt: skip
    roles = {
        d.revision.document.revisions[-1].id: d.role for d in old.documents if d.revision.document.purged_at is None
    }
    new = Submittal(
        **{key: getattr(old, key) for key in copied}, number=number, revision=old.revision + 1, supersedes_id=old.id,
        created_by_id=ctx.user.id,
        documents=[SubmittalDocument(revision_id=r, role=role) for r, role in roles.items()],
    )  # fmt: skip
    ctx.db.add(new)
    ctx.db.flush()
    ctx.audit("submittal.created", f"Created {number} to replace {old.number}", project_id=new.project_id,
              target=("SUBMITTAL", new.id))  # fmt: skip
    ctx.db.commit()
    ctx.db.refresh(new)
    return _detail(ctx, new)


class ReviewTimeIn(In):
    seconds: int = Field(ge=1, le=60)


@router.post("/{submittal_id}/review-time", response_model=Ok)
def add_review_time(submittal_id: str, body: ReviewTimeIn, ctx: CtxDep):
    """Counts active minutes in the review workspace, so a pilot can show whether reviews get faster."""
    submittal = ctx.submittal(submittal_id, Perm.FINDING_DECIDE)
    if submittal.status not in {"AI_REVIEW_COMPLETE", "PENDING_HUMAN_REVIEW"}:
        return Ok()
    now = utcnow()
    row = ctx.db.scalar(
        select(ReviewTime).where(ReviewTime.submittal_id == submittal.id, ReviewTime.user_id == ctx.user.id)
    )
    if row is None:
        ctx.db.add(ReviewTime(submittal_id=submittal.id, user_id=ctx.user.id, seconds=body.seconds, updated_at=now))
    else:
        # Two open tabs must not count the same minute twice.
        row.seconds += min(body.seconds, max(0, round((now - row.updated_at).total_seconds())))
        row.updated_at = now
    ctx.db.commit()
    return Ok()


class MatchIn(In):
    scheduled_tag: str
    submitted_tag: str


@router.post("/{submittal_id}/matches", response_model=SubmittalDetail)
def confirm_match(submittal_id: str, body: MatchIn, ctx: CtxDep):
    submittal = ctx.submittal(submittal_id, Perm.VALUE_CORRECT)
    match = ctx.db.scalar(
        select(EquipmentMatch).where(
            EquipmentMatch.submittal_id == submittal.id, EquipmentMatch.scheduled_tag == body.scheduled_tag
        )
    )
    if match is None or body.submitted_tag not in tags_in(load_sources(ctx.db, submittal).submitted):
        raise invalid("Choose a scheduled unit and a unit found in the submittal.")
    match.submitted_tag, match.status = body.submitted_tag, "CONFIRMED"
    match.confirmed_by_id, match.confirmed_at = ctx.user.id, utcnow()
    review_submittal(ctx.db, submittal, ctx.user.id, "MATCH_CONFIRMED")
    ctx.audit("match.confirmed", f"Matched {body.submitted_tag} to {body.scheduled_tag} on {submittal.number}",
              project_id=submittal.project_id, target=("SUBMITTAL", submittal.id))  # fmt: skip
    ctx.db.commit()
    return _detail(ctx, submittal)


class OfficialDecisionIn(In):
    status: Literal["APPROVED", "APPROVED_AS_NOTED", "REJECTED", "RESUBMISSION_REQUIRED"]
    comment: str = Field(default="", max_length=5000)


@router.post("/{submittal_id}/decision", response_model=SubmittalDetail)
def record_official_decision(submittal_id: str, body: OfficialDecisionIn, ctx: CtxDep):
    """Record the official outcome. Only a person with permission can do this; no software path calls it."""
    submittal = ctx.submittal(submittal_id, Perm.SUBMITTAL_DECIDE)
    if submittal.status not in {"AI_REVIEW_COMPLETE", "PENDING_HUMAN_REVIEW"}:
        raise conflict("Run the compliance review before recording an official decision.")
    if body.status != "APPROVED" and not body.comment:
        raise invalid("Explain this decision.", {"comment": "Required"})
    if body.status in APPROVED:
        findings = current_findings(ctx.db, [submittal.id])
        if open_items := len(unresolved(findings)):
            raise conflict(
                f"{open_items} failed or uncertain findings still need a reviewer's decision.", "unresolved_findings"
            )
        confirmed = any(f.status == "FAIL" and f.decisions[-1].action == "ACCEPT" for f in findings)
        if body.status == "APPROVED" and confirmed:
            raise conflict(
                "A reviewer confirmed at least one failure. Use Approved as noted, Rejected or Resubmission required.",
                "confirmed_failure",
            )
    submittal.status = body.status
    ctx.db.add(
        SubmittalDecision(submittal_id=submittal.id, user_id=ctx.user.id, status=body.status, comment=body.comment)
    )
    label = body.status.replace("_", " ").lower()
    ctx.notify(submittal.created_by_id, "submittal_decided", f"{submittal.number}: {label}",
               f"/submittals/{submittal.id}")  # fmt: skip
    ctx.audit("submittal.decided", f"Recorded official decision on {submittal.number}: {label}",
              project_id=submittal.project_id, target=("SUBMITTAL", submittal.id))  # fmt: skip
    ctx.db.commit()
    ctx.db.refresh(submittal)
    return _detail(ctx, submittal)
