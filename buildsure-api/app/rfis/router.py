import io
from datetime import date, datetime
from typing import Literal

from fastapi import APIRouter, Response
from pydantic import Field, model_validator
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.assistant.model import write_from_sources
from app.compliance.queries import SourceRef, source_ref
from app.compliance.service import property_label
from app.compliance.values import effective
from app.core.config import get_settings
from app.core.context import Ctx, CtxDep
from app.core.db import utcnow
from app.core.errors import conflict, invalid, not_found
from app.core.permissions import Perm
from app.core.schemas import In, Out, UserRef
from app.models import Finding, Rfi, RfiReference, RfiResponse
from app.search.service import search_pages, similarity

router = APIRouter(prefix="/rfis", tags=["rfis"])

RfiStatus = Literal["DRAFT", "OPEN", "ANSWERED", "CLOSED"]
Priority = Literal["LOW", "NORMAL", "HIGH"]
Impact = Literal["UNKNOWN", "NONE", "YES"]


class ReferenceIn(In):
    revision_id: str
    page_number: int = Field(ge=1)
    excerpt: str = Field(default="", max_length=2000)
    bbox: list[float] | None = Field(default=None, min_length=4, max_length=4)


class RfiIn(In):
    subject: str = Field(min_length=3, max_length=300)
    question: str = Field(min_length=3, max_length=10000)
    priority: Priority = "NORMAL"
    equipment_tags: list[str] = []
    assignee_id: str | None = None
    due_date: date | None = None
    proposed_answer: str = Field(default="", max_length=10000)
    cost_impact: Impact = "UNKNOWN"
    schedule_impact: Impact = "UNKNOWN"
    schedule_days: int | None = Field(default=None, ge=1, le=1000)
    references: list[ReferenceIn] = []


class RfiCreate(RfiIn):
    project_id: str


class DraftIn(In):
    """Draft from a compliance finding, or from a question about the project documents."""

    project_id: str
    finding_id: str | None = None
    question: str = Field(default="", max_length=2000)

    @model_validator(mode="after")
    def one_source(self) -> "DraftIn":
        if bool(self.finding_id) == bool(self.question):
            raise ValueError("Give either a finding or a question.")
        return self


class ReferenceOut(Out):
    id: str
    source: SourceRef
    excerpt: str
    bbox: list[float] | None
    superseded: bool


class ResponseOut(Out):
    id: str
    body: str
    official: bool
    created_at: datetime
    user: UserRef


class RfiOut(Out):
    id: str
    project_id: str
    project_name: str
    number: str
    subject: str
    status: RfiStatus
    priority: Priority
    draft_source: str
    machine_drafted: bool
    reviewed_by: UserRef | None
    equipment_tags: list[str]
    assignee: UserRef | None
    due_date: date | None
    overdue: bool
    created_by: UserRef
    created_at: datetime
    submitted_at: datetime | None
    response_count: int
    cost_impact: Impact
    schedule_impact: Impact
    schedule_days: int | None
    waiting_on: UserRef | None  # whose turn it is
    days_open: int | None  # from submission to the official answer, or to today


class SimilarOut(Out):
    id: str
    number: str
    subject: str
    status: RfiStatus
    similarity: float


class RfiDetail(RfiOut):
    question: str
    proposed_answer: str
    finding_id: str | None
    submittal_id: str | None
    references: list[ReferenceOut]
    responses: list[ResponseOut]
    similar: list[SimilarOut]


def _days_open(rfi: Rfi) -> int | None:
    if rfi.submitted_at is None:
        return None
    answers = [r.created_at for r in rfi.responses if r.official]
    end = answers[-1] if answers and rfi.status in {"ANSWERED", "CLOSED"} else utcnow()
    return max(0, (end - rfi.submitted_at).days)


def rfi_out(rfi: Rfi) -> RfiOut:
    # The sender writes the question and accepts the answer. In between it is the assignee's turn.
    turn = {"DRAFT": rfi.created_by, "OPEN": rfi.assignee, "ANSWERED": rfi.created_by}.get(rfi.status)
    return RfiOut(
        **{k: getattr(rfi, k) for k in (
            "id", "project_id", "number", "subject", "status", "priority", "draft_source", "equipment_tags",
            "due_date", "created_at", "submitted_at", "cost_impact", "schedule_impact", "schedule_days")},
        project_name=rfi.project.name,
        machine_drafted=rfi.draft_source != "HUMAN",
        reviewed_by=UserRef.model_validate(rfi.reviewed_by) if rfi.reviewed_by else None,
        assignee=UserRef.model_validate(rfi.assignee) if rfi.assignee else None,
        overdue=bool(rfi.due_date and rfi.due_date < utcnow().date() and rfi.status in {"DRAFT", "OPEN"}),
        created_by=UserRef.model_validate(rfi.created_by),
        response_count=len(rfi.responses),
        waiting_on=UserRef.model_validate(turn) if turn else None,
        days_open=_days_open(rfi),
    )  # fmt: skip


def similar_rfis(ctx: Ctx, rfi: Rfi) -> list[SimilarOut]:
    others = ctx.db.scalars(select(Rfi).where(Rfi.project_id == rfi.project_id, Rfi.id != rfi.id))
    text = f"{rfi.subject} {rfi.question}"
    scored = [(similarity(text, f"{o.subject} {o.question}"), o) for o in others]
    scored = sorted((s for s in scored if s[0] >= 0.25), key=lambda s: -s[0])[:5]
    return [
        SimilarOut(id=o.id, number=o.number, subject=o.subject, status=o.status, similarity=round(score, 2))
        for score, o in scored
    ]


def _detail(ctx: Ctx, rfi: Rfi) -> RfiDetail:
    finding = ctx.db.get(Finding, rfi.finding_id) if rfi.finding_id else None
    return RfiDetail(
        **rfi_out(rfi).model_dump(),
        question=rfi.question,
        proposed_answer=rfi.proposed_answer,
        finding_id=rfi.finding_id,
        submittal_id=finding.submittal_id if finding else None,
        references=[
            ReferenceOut(
                id=r.id, source=source_ref(r.revision, r.page_number), excerpt=r.excerpt, bbox=r.bbox,
                superseded=r.revision.document.revisions[-1].id != r.revision_id,
            )
            for r in rfi.references
        ],
        responses=[ResponseOut.model_validate(r) for r in rfi.responses],
        similar=similar_rfis(ctx, rfi),
    )  # fmt: skip


def _next_number(ctx: Ctx, project_id: str) -> str:
    used = ctx.db.scalars(select(Rfi.number).where(Rfi.project_id == project_id))
    highest = max((int(n.rsplit("-", 1)[-1]) for n in used if n.rsplit("-", 1)[-1].isdigit()), default=0)
    return f"RFI-{highest + 1:03d}"


def _references(ctx: Ctx, project_id: str, items: list[ReferenceIn]) -> list[RfiReference]:
    references = []
    for item in items:
        revision = ctx.revision(item.revision_id)
        if revision.document.project_id != project_id or item.page_number > revision.page_count:
            raise invalid("A reference points outside this project's documents.")
        references.append(RfiReference(**item.model_dump()))
    return references


def _apply(ctx: Ctx, rfi: Rfi, body: RfiIn) -> None:
    for key in ("subject", "question", "priority", "due_date", "proposed_answer", "cost_impact", "schedule_impact"):
        setattr(rfi, key, getattr(body, key))
    rfi.schedule_days = body.schedule_days if body.schedule_impact == "YES" else None
    rfi.equipment_tags = list(dict.fromkeys(t.strip().upper() for t in body.equipment_tags if t.strip()))
    rfi.assignee_id = ctx.member(rfi.project_id, body.assignee_id)
    rfi.references = _references(ctx, rfi.project_id, body.references)


def _record(ctx: Ctx, rfi: Rfi, action: str, words: str) -> None:
    ctx.audit(action, f"{words} {rfi.number}", project_id=rfi.project_id, target=("RFI", rfi.id))
    ctx.db.commit()
    ctx.db.refresh(rfi)


@router.get("", response_model=list[RfiOut])
def list_rfis(ctx: CtxDep, project_id: str | None = None, submittal_id: str | None = None):
    query = select(Rfi)
    if submittal_id:
        query = query.where(Rfi.finding_id.in_(select(Finding.id).where(Finding.submittal_id == submittal_id)))
    rows = ctx.db.scalars(
        query
        .where(Rfi.project_id.in_(ctx.project_ids(project_id)))
        .options(
            selectinload(Rfi.project), selectinload(Rfi.assignee), selectinload(Rfi.created_by),
            selectinload(Rfi.reviewed_by), selectinload(Rfi.responses),
        )
        .order_by(Rfi.created_at.desc())
    )  # fmt: skip
    return [rfi_out(r) for r in rows]


@router.post("", response_model=RfiDetail, status_code=201)
def create_rfi(body: RfiCreate, ctx: CtxDep):
    ctx.project(body.project_id, Perm.RFI_EDIT)
    rfi = Rfi(project_id=body.project_id, number=_next_number(ctx, body.project_id), created_by_id=ctx.user.id)
    _apply(ctx, rfi, body)
    ctx.db.add(rfi)
    ctx.db.flush()
    _record(ctx, rfi, "rfi.created", "Created")
    return _detail(ctx, rfi)


@router.post("/draft", response_model=RfiDetail, status_code=201)
def draft_rfi(body: DraftIn, ctx: CtxDep):
    """Save a machine-prepared draft. It is labelled as such and cannot be sent until a person reviews it."""
    ctx.project(body.project_id, Perm.RFI_EDIT)
    rfi = draft(ctx, body.project_id, body.finding_id, body.question)
    _record(ctx, rfi, "rfi.drafted", "Prepared a draft for")
    return _detail(ctx, rfi)


def draft(ctx: Ctx, project_id: str, finding_id: str | None, question: str) -> Rfi:
    rfi = Rfi(
        project_id=project_id, number=_next_number(ctx, project_id), created_by_id=ctx.user.id,
        draft_source="TEMPLATE",
    )  # fmt: skip
    if finding_id:
        _draft_from_finding(ctx, rfi, finding_id)
    else:
        _draft_from_question(ctx, rfi, question)
    ctx.db.add(rfi)
    ctx.db.flush()
    return rfi


def _draft_from_finding(ctx: Ctx, rfi: Rfi, finding_id: str) -> None:
    finding = ctx.db.get(Finding, finding_id)
    if finding is None or finding.submittal.project_id != rfi.project_id:
        raise not_found("Finding")
    label = property_label(finding.property, finding.variant)
    unit = finding.equipment_tag
    rfi.finding_id = finding.id
    rfi.equipment_tags = [unit] if unit else []
    rfi.subject = f"{unit}: {label}"[:300] if unit else label[:300]
    lines = [f"Submittal {finding.submittal.number} was compared with the project requirements."]
    if finding.required_value:
        lines.append(f"Required: {finding.required_value}")
    lines.append(f"Submitted: {finding.submitted_value or 'not stated'}")
    lines.append(f"Observation: {finding.reason}")
    lines.append("Please confirm the requirement and whether the submitted value is acceptable.")
    rfi.question = "\n\n".join(lines)
    seen = set()
    for item in sorted(finding.evidence, key=lambda e: e.side):
        value = item.value
        spot = (value.revision_id, value.page_number, tuple(value.bbox))
        if spot in seen:
            continue
        seen.add(spot)
        shown = effective(value).reading.display()
        rfi.references.append(
            RfiReference(
                revision_id=value.revision_id, page_number=value.page_number, bbox=value.bbox,
                excerpt=f"{property_label(value.property, value.conditions.get('metric', ''))}: {shown}",
            )
        )  # fmt: skip


def _draft_from_question(ctx: Ctx, rfi: Rfi, question: str) -> None:
    hits = search_pages(ctx, [rfi.project_id], question, limit=4)
    rfi.subject = question if len(question) <= 120 else question[:117].rstrip() + "…"
    answer = write_from_sources(
        f"Write a short, neutral request for information about: {question}", [h.excerpt for h in hits]
    )
    if answer:
        rfi.draft_source, rfi.question = get_settings().ollama_model, answer.text
        hits = [hits[i - 1] for i in dict.fromkeys(answer.sources)]
    else:
        found = "The project documents below mention this subject." if hits else (
            "No related text was found in the project documents."
        )  # fmt: skip
        rfi.question = f"{question}\n\n{found}\n\nPlease clarify."
    rfi.references = [
        RfiReference(revision_id=h.source.revision_id, page_number=h.source.page_number, excerpt=h.excerpt)
        for h in hits
    ]


@router.get("/{rfi_id}", response_model=RfiDetail)
def get_rfi(rfi_id: str, ctx: CtxDep):
    return _detail(ctx, ctx.rfi(rfi_id))


@router.put("/{rfi_id}", response_model=RfiDetail)
def update_rfi(rfi_id: str, body: RfiIn, ctx: CtxDep):
    rfi = ctx.rfi(rfi_id, Perm.RFI_EDIT)
    if rfi.status != "DRAFT":
        raise conflict("Only a draft can be edited. Add a response instead.")
    _apply(ctx, rfi, body)
    _record(ctx, rfi, "rfi.updated", "Edited")
    return _detail(ctx, rfi)


class SubmitIn(In):
    reviewed: bool = False


@router.post("/{rfi_id}/submit", response_model=RfiDetail)
def submit_rfi(rfi_id: str, body: SubmitIn, ctx: CtxDep):
    rfi = ctx.rfi(rfi_id, Perm.RFI_EDIT)
    if rfi.status != "DRAFT":
        raise conflict("This RFI was already submitted.")
    if rfi.draft_source != "HUMAN":
        if not body.reviewed:
            raise invalid("Confirm that you have reviewed this machine-prepared draft.", {"reviewed": "Required"})
        rfi.reviewed_by_id = ctx.user.id
    rfi.status, rfi.submitted_at = "OPEN", utcnow()
    ctx.notify(rfi.assignee_id, "rfi", f"{rfi.number} is assigned to you: {rfi.subject}", f"/rfis/{rfi.id}")
    _record(ctx, rfi, "rfi.submitted", "Submitted")
    return _detail(ctx, rfi)


class AssignIn(In):
    assignee_id: str
    due_date: date | None = None


@router.post("/{rfi_id}/assign", response_model=RfiDetail)
def assign_rfi(rfi_id: str, body: AssignIn, ctx: CtxDep):
    """Pass an unanswered RFI to another person. The question itself stays as it was sent."""
    rfi = ctx.rfi(rfi_id, Perm.RFI_EDIT)
    if rfi.status != "OPEN":
        raise conflict("Only an open RFI can be passed to another person.")
    before = rfi.assignee_id
    rfi.assignee_id, rfi.due_date = ctx.member(rfi.project_id, body.assignee_id), body.due_date
    if rfi.assignee_id != before:
        ctx.notify(rfi.assignee_id, "rfi", f"{rfi.number} is assigned to you: {rfi.subject}", f"/rfis/{rfi.id}")
    _record(ctx, rfi, "rfi.assigned", f"Assigned to {rfi.assignee.name if rfi.assignee else 'nobody'}:")
    return _detail(ctx, rfi)


class ResponseIn(In):
    body: str = Field(min_length=1, max_length=10000)
    official: bool = True


@router.post("/{rfi_id}/responses", response_model=RfiDetail)
def respond(rfi_id: str, body: ResponseIn, ctx: CtxDep):
    """Give the official answer, or add to the discussion without answering."""
    rfi = ctx.rfi(rfi_id, Perm.RFI_RESPOND if body.official else Perm.COMMENT)
    if rfi.status not in {"OPEN", "ANSWERED"}:
        raise conflict("Only an open RFI can receive a response.")
    ctx.db.add(RfiResponse(rfi_id=rfi.id, user_id=ctx.user.id, body=body.body, official=body.official))
    if body.official:
        rfi.status = "ANSWERED"
    text = f"{rfi.number} has {'an official answer' if body.official else 'a new message'}"
    for person in {rfi.created_by_id, None if body.official else rfi.assignee_id} - {ctx.user.id, None}:
        ctx.notify(person, "rfi", text, f"/rfis/{rfi.id}")
    _record(ctx, rfi, "rfi.answered" if body.official else "rfi.discussed",
            "Answered" if body.official else "Added a message to")  # fmt: skip
    return _detail(ctx, rfi)


class StatusIn(In):
    status: Literal["OPEN", "CLOSED"]


@router.post("/{rfi_id}/status", response_model=RfiDetail)
def set_status(rfi_id: str, body: StatusIn, ctx: CtxDep):
    rfi = ctx.rfi(rfi_id, Perm.RFI_EDIT)
    allowed = {"CLOSED": {"OPEN", "ANSWERED"}, "OPEN": {"ANSWERED", "CLOSED"}}
    if rfi.status not in allowed[body.status]:
        raise conflict(f"An RFI that is {rfi.status.lower()} cannot be set to {body.status.lower()}.")
    rfi.status = body.status
    _record(ctx, rfi, "rfi.status", "Closed" if body.status == "CLOSED" else "Reopened")
    return _detail(ctx, rfi)


@router.get("/{rfi_id}/export", response_class=Response)
def export_rfi(rfi_id: str, ctx: CtxDep):
    """The RFI as a Word file, to send to people outside this program."""
    from app.reports.builder import generated_line, words
    from app.reports.render import DOCX, plain, word_file, word_table

    rfi = _detail(ctx, ctx.rfi(rfi_id, Perm.REPORT_EXPORT))
    document = word_file(f"{rfi.number}: {rfi.subject}", wide=False)
    if rfi.status == "DRAFT":
        document.add_paragraph().add_run("DRAFT: not sent. A person must review it first.").bold = True
    schedule = f"{rfi.schedule_days} days" if rfi.schedule_days else words(rfi.schedule_impact)
    facts = [
        ["Project", rfi.project_name], ["Status", words(rfi.status)], ["Priority", words(rfi.priority)],
        ["Written by", rfi.created_by.name], ["Assigned to", rfi.assignee.name if rfi.assignee else "Nobody"],
        ["Sent", f"{rfi.submitted_at:%Y-%m-%d}" if rfi.submitted_at else ""],
        ["Answer due", str(rfi.due_date) if rfi.due_date else ""], ["Equipment", ", ".join(rfi.equipment_tags)],
        ["Cost impact", words(rfi.cost_impact)], ["Schedule impact", schedule],
    ]  # fmt: skip
    word_table(document, ["Item", "Value"], facts)
    for title, text in (("Question", rfi.question), ("Proposed answer", rfi.proposed_answer)):
        if text:
            document.add_heading(title, 1)
            for part in text.split("\n\n"):
                document.add_paragraph(plain(part))
    if rfi.references:
        document.add_heading("References", 1)
        rows = [[f"{r.source.document_title} rev {r.source.revision_label}, p. {r.source.page_number}", r.excerpt,
                 "A newer revision exists" if r.superseded else ""] for r in rfi.references]  # fmt: skip
        word_table(document, ["Source", "Text", "Note"], rows)
    if answers := [r for r in rfi.responses if r.official]:
        document.add_heading("Official answers", 1)
        for r in answers:
            document.add_paragraph(plain(f"{r.user.name}, {r.created_at:%Y-%m-%d}: {r.body}"))
    document.add_paragraph(generated_line(ctx))
    out = io.BytesIO()
    document.save(out)
    ctx.audit("rfi.exported", f"Exported {rfi.number} as DOCX", project_id=rfi.project_id, target=("RFI", rfi.id))
    ctx.db.commit()
    return Response(out.getvalue(), media_type=DOCX,
                    headers={"Content-Disposition": f'attachment; filename="{rfi.number}.docx"'})  # fmt: skip
