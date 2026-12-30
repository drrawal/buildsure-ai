"""Equipment counts: propose, review, correct, compare with the schedules."""

from collections import Counter
from typing import Literal

from fastapi import APIRouter, Response
from pydantic import Field, field_validator
from sqlalchemy import select

from app.core import jobs
from app.core.context import Ctx, CtxDep
from app.core.errors import ApiError, conflict, invalid, not_found
from app.core.permissions import Perm
from app.core.schemas import In, Out, UserRef, datetime
from app.documents.storage import get_storage
from app.models import Markup, Page, TakeoffItem, TakeoffRun
from app.takeoff.detect import CLASSES
from app.takeoff.marked import Mark, add_marks
from app.takeoff.service import JOB, class_title, current, natural, next_count_ids, record, scheduled_tags

router = APIRouter(prefix="/takeoff", tags=["takeoff"])

State = Literal["PROPOSED", "ACCEPTED", "REJECTED"]
Reason = Literal[
    "MISSED_SYMBOL", "DUPLICATE", "WRONG_CLASS", "WRONG_LOCATION", "WRONG_REVISION", "NOT_IN_SCOPE", "OTHER"
]


class Place(Out):
    page: int
    sheet: str
    bbox: list[float]


class ChangeOut(Out):
    id: str
    user: UserRef
    before: dict
    after: dict
    reason: str
    note: str
    created_at: datetime


class TakeoffItemOut(Out):
    id: str
    count_id: str
    symbol_class: str
    class_title: str
    tag: str
    document_id: str
    document_title: str
    revision_id: str
    revision_label: str
    page_number: int
    sheet: str
    level: str
    room: str
    bbox: list[float]
    also_at: list[Place]
    method: Literal["TAG", "STACKED_TAG", "MANUAL"]
    doubt: str
    state: State
    reviewed_by: UserRef | None
    reviewed_at: datetime | None
    changes: list[ChangeOut]


class SheetOut(Out):
    page: int
    number: str
    title: str
    kind: Literal["PLAN", "ENLARGED", "OTHER", "UNKNOWN", "SCAN"]
    level: str


class RunOut(Out):
    id: str
    document_id: str
    document_title: str
    revision_id: str
    revision_label: str
    is_latest: bool
    status: Literal["QUEUED", "DONE", "FAILED"]
    error: str
    sheets: list[SheetOut]
    created_at: datetime


class TotalOut(Out):
    symbol_class: str
    title: str
    level: str
    accepted: int
    proposed: int


class ScheduledOut(Out):
    tag: str
    document_id: str
    revision_id: str
    page_number: int


class ClassOut(Out):
    key: str
    title: str
    prefixes: list[str]


class TakeoffOut(Out):
    items: list[TakeoffItemOut]
    runs: list[RunOut]
    totals: list[TotalOut]
    outdated: list[str]  # drawings with a newer revision that has not been counted
    scheduled_not_counted: list[ScheduledOut]
    counted_not_scheduled: list[str]
    has_schedule: bool
    classes: list[ClassOut]


def item_out(item: TakeoffItem) -> TakeoffItemOut:
    fields = {
        name: getattr(item, name)
        for name in (
            "id",
            "count_id",
            "symbol_class",
            "tag",
            "revision_id",
            "page_number",
            "sheet",
            "level",
            "room",
            "bbox",
            "method",
            "doubt",
            "state",
            "reviewed_at",
        )
    }
    return TakeoffItemOut(
        **fields,
        class_title=class_title(item.symbol_class),
        document_id=item.revision.document_id,
        document_title=item.revision.document.title,
        revision_label=item.revision.label,
        also_at=[Place(**p) for p in item.also_at],
        reviewed_by=UserRef.model_validate(item.reviewed_by) if item.reviewed_by else None,
        changes=[ChangeOut.model_validate(c) for c in item.changes],
    )


@router.get("", response_model=TakeoffOut)
def takeoff(project_id: str, ctx: CtxDep):
    project = ctx.project(project_id)
    now = current(ctx.db, project.id)
    accepted, proposed = Counter(), Counter()
    for item in now.items:
        if item.state != "REJECTED":
            (accepted if item.state == "ACCEPTED" else proposed)[(item.symbol_class, item.level)] += 1
    scheduled = scheduled_tags(ctx.db, project.id, now)
    counted = {i.tag for i in now.items if i.tag and i.state != "REJECTED"}
    known = tuple(f"{p}-" for _, prefixes in CLASSES.values() for p in prefixes)
    missing = [t for t in scheduled if t not in counted and t.startswith(known)]
    done = any(r.status == "DONE" for r in now.runs)
    return TakeoffOut(
        items=[item_out(i) for i in now.items],
        runs=[
            RunOut(
                id=r.id,
                document_id=r.revision.document_id,
                document_title=r.revision.document.title,
                revision_id=r.revision_id,
                revision_label=r.revision.label,
                status=r.status,
                error=r.error,
                is_latest=r.revision_id == r.revision.document.revisions[-1].id,
                sheets=r.sheets,
                created_at=r.created_at,
            )
            for r in now.runs
        ],
        totals=[
            TotalOut(
                symbol_class=c,
                title=class_title(c),
                level=level,
                accepted=accepted[c, level],
                proposed=proposed[c, level],
            )
            for c, level in sorted({*accepted, *proposed}, key=lambda k: (k[0], natural(k[1])))
        ],
        outdated=[d.title for d in now.outdated],
        scheduled_not_counted=[
            ScheduledOut(tag=t, document_id=scheduled[t][0], revision_id=scheduled[t][1], page_number=scheduled[t][2])
            for t in sorted(missing, key=natural)
        ]
        if done
        else [],
        counted_not_scheduled=sorted(counted - set(scheduled), key=natural) if scheduled else [],
        has_schedule=bool(scheduled),
        classes=[ClassOut(key=k, title=title, prefixes=list(p)) for k, (title, p) in CLASSES.items()],
    )


class CountIn(In):
    revision_id: str


@router.post("/count", response_model=TakeoffOut, status_code=202)
def count(body: CountIn, ctx: CtxDep):
    """Look for tagged equipment on a drawing. Runs in the background; decisions already made are kept."""
    revision = ctx.revision(body.revision_id, Perm.TAKEOFF_EDIT)
    document = revision.document
    if document.purged_at:
        raise conflict("This document's content was permanently deleted.")
    if document.category != "DRAWING":
        raise invalid("Only drawings can be counted.")
    if revision.status not in {"READY", "NEEDS_REVIEW"}:
        raise conflict("This drawing is still being processed, or could not be read.", "processing")
    waiting = ctx.db.scalar(
        select(TakeoffRun).where(TakeoffRun.revision_id == revision.id, TakeoffRun.status == "QUEUED")
    )
    if waiting is None:
        run = TakeoffRun(revision_id=revision.id, created_by_id=ctx.user.id)
        ctx.db.add(run)
        ctx.db.flush()
        jobs.enqueue(ctx.db, JOB, {"run_id": run.id})
        ctx.audit(
            "takeoff.started",
            f"Started counting equipment on {document.title}, revision {revision.label}",
            project_id=document.project_id,
            target=("DOCUMENT", document.id),
        )
        ctx.db.commit()
    return takeoff(document.project_id, ctx)


class ItemIn(In):
    revision_id: str
    page_number: int = Field(ge=1)
    bbox: list[float] = Field(min_length=4, max_length=4)
    symbol_class: str
    tag: str = Field(default="", max_length=80)
    level: str = Field(default="", max_length=60)
    room: str = Field(default="", max_length=60)
    note: str = Field(default="", max_length=500)

    @field_validator("bbox")
    @classmethod
    def finite(cls, box: list[float]) -> list[float]:
        if any(abs(p) > 100_000 or p != p for p in box):
            raise ValueError("The position is not valid.")
        return [
            round(p, 2) for p in (min(box[0], box[2]), min(box[1], box[3]), max(box[0], box[2]), max(box[1], box[3]))
        ]


def _known_class(symbol_class: str) -> str:
    if symbol_class not in CLASSES:
        raise invalid("Choose a kind of equipment.", {"symbol_class": "Choose a kind of equipment."})
    return symbol_class


@router.post("/items", response_model=TakeoffItemOut, status_code=201)
def add_item(body: ItemIn, ctx: CtxDep):
    """A unit the software missed, marked on the drawing by a person. It is accepted at once."""
    revision = ctx.revision(body.revision_id, Perm.TAKEOFF_EDIT)
    document = revision.document
    if document.purged_at or document.category != "DRAWING":
        raise invalid("Units can only be added on a drawing.")
    page = ctx.db.scalar(select(Page).where(Page.revision_id == revision.id, Page.number == body.page_number))
    if page is None:
        raise invalid("That page does not exist.")
    if not (0 <= body.bbox[0] < body.bbox[2] <= page.width + 1 and 0 <= body.bbox[1] < body.bbox[3] <= page.height + 1):
        raise invalid("Mark the unit on the sheet.")
    now = current(ctx.db, document.project_id)
    _refuse_twice(now.items, body.tag, None)
    run = next((r for r in now.runs if r.revision_id == revision.id and r.status == "DONE"), None)
    sheet = next((s for s in run.sheets if s["page"] == body.page_number), {}) if run else {}
    item = TakeoffItem(
        project_id=document.project_id,
        revision_id=revision.id,
        page_number=body.page_number,
        bbox=body.bbox,
        count_id=next_count_ids(ctx.db, document.project_id, _known_class(body.symbol_class))[0],
        symbol_class=body.symbol_class,
        tag=body.tag,
        level=body.level or sheet.get("level", ""),
        room=body.room,
        sheet=sheet.get("number", ""),
        method="MANUAL",
        created_by_id=ctx.user.id,
    )
    ctx.db.add(item)
    ctx.db.flush()
    record(ctx.db, item, ctx.user.id, {"state": "ACCEPTED"}, "MISSED_SYMBOL", body.note)
    ctx.audit(
        "takeoff.added",
        f"Added {item.count_id} on {document.title}, page {item.page_number}",
        project_id=document.project_id,
        target=("TAKEOFF", item.id),
    )
    ctx.db.commit()
    ctx.db.refresh(item)
    return item_out(item)


def _refuse_twice(items: list[TakeoffItem], tag: str, own_id: str | None) -> None:
    twin = next((i for i in items if tag and i.tag == tag and i.id != own_id and i.state == "ACCEPTED"), None)
    if twin:
        raise conflict(
            f"{tag} is already accepted as {twin.count_id} on {twin.revision.document.title}. "
            "Reject one of them as a duplicate.",
            "counted_twice",
        )


class ItemEdit(In):
    state: State | None = None
    symbol_class: str | None = None
    tag: str | None = Field(default=None, max_length=80)
    level: str | None = Field(default=None, max_length=60)
    room: str | None = Field(default=None, max_length=60)
    reason: Reason | None = None
    note: str = Field(default="", max_length=500)


@router.patch("/items/{item_id}", response_model=TakeoffItemOut)
def edit_item(item_id: str, body: ItemEdit, ctx: CtxDep):
    item = _item(ctx, item_id, Perm.TAKEOFF_EDIT)
    changes = {
        key: value
        for key in ("state", "symbol_class", "tag", "level", "room")
        if (value := getattr(body, key)) is not None and value != getattr(item, key)
    }
    if not changes:
        return item_out(item)
    if "symbol_class" in changes:
        _known_class(changes["symbol_class"])
    if changes.get("state") == "REJECTED" and body.reason is None:
        raise invalid("Say why this count is rejected.", {"reason": "Choose a reason."})
    if changes.get("state", item.state) == "ACCEPTED":
        _refuse_twice(current(ctx.db, item.project_id).items, changes.get("tag", item.tag), item.id)
    record(ctx.db, item, ctx.user.id, changes, body.reason or "", body.note)
    word = {"ACCEPTED": "Accepted", "REJECTED": "Rejected", "PROPOSED": "Reopened"}.get(
        changes.get("state"), "Corrected"
    )
    ctx.audit("takeoff.reviewed", f"{word} {item.count_id}", project_id=item.project_id, target=("TAKEOFF", item.id))
    ctx.db.commit()
    ctx.db.refresh(item)
    return item_out(item)


class AcceptIn(In):
    ids: list[str] = Field(min_length=1, max_length=2000)


class AcceptOut(Out):
    accepted: int
    skipped: list[str]  # count IDs left for a person to look at one by one, because the unit is already counted


@router.post("/accept", response_model=AcceptOut)
def accept(body: AcceptIn, ctx: CtxDep):
    """Accept several counts that a person has looked at."""
    items = [_item(ctx, i, Perm.TAKEOFF_EDIT) for i in dict.fromkeys(body.ids)]
    if len({i.project_id for i in items}) > 1:
        raise invalid("Choose counts of one project.")
    now = current(ctx.db, items[0].project_id).items
    done, skipped = 0, []
    for item in items:
        if item.state == "ACCEPTED":
            continue
        try:
            _refuse_twice(now, item.tag, item.id)
        except ApiError:
            skipped.append(item.count_id)
            continue
        record(ctx.db, item, ctx.user.id, {"state": "ACCEPTED"})
        done += 1
    ctx.audit("takeoff.reviewed", f"Accepted {done} counts", project_id=items[0].project_id, target=("TAKEOFF", ""))
    ctx.db.commit()
    return AcceptOut(accepted=done, skipped=skipped)


@router.get("/marked/{revision_id}", response_class=Response)
def marked_drawing(revision_id: str, ctx: CtxDep):
    """The original drawing with the counts and the reviewers' marks on top, as ordinary PDF comments."""
    revision = ctx.revision(revision_id, Perm.REPORT_EXPORT)
    document = revision.document
    if document.purged_at:
        raise conflict("This document's content was permanently deleted.")
    items = ctx.db.scalars(
        select(TakeoffItem)
        .where(TakeoffItem.revision_id == revision.id, TakeoffItem.state != "REJECTED")
        .order_by(TakeoffItem.count_id)
    )
    marks = [
        Mark(
            i.count_id,
            i.page_number,
            i.bbox,
            f"{i.count_id} {i.tag}".strip(),
            "\n".join(
                filter(
                    None,
                    [
                        f"{class_title(i.symbol_class)} {i.tag}".strip(),
                        f"Level: {i.level}" if i.level else "",
                        f"Room: {i.room}" if i.room else "",
                        f"Accepted by {i.reviewed_by.name}"
                        if i.state == "ACCEPTED" and i.reviewed_by
                        else "Proposed by software, not reviewed",
                        i.doubt,
                    ],
                )
            ),
            i.state,
            i.reviewed_by.name if i.reviewed_by else "BuildSure AI",
        )
        for i in items
    ]
    notes = ctx.db.scalars(
        select(Markup).where(Markup.revision_id == revision.id, Markup.removed_at.is_(None)).order_by(Markup.number)
    )
    marks += [
        Mark(
            f"MARK-{m.number}",
            m.page_number,
            m.points,
            f"Note {m.number}",
            f"{m.body}\n{'Resolved' if m.resolved_at else 'Open'}",
            m.severity,
            m.created_by.name,
        )
        for m in notes
    ]
    if not marks:
        raise invalid("There are no counts or notes on this drawing yet.")
    body = add_marks(get_storage().load(revision.storage_key), marks)
    ctx.audit(
        "takeoff.exported",
        f"Exported {document.title}, revision {revision.label}, with {len(marks)} marks",
        project_id=document.project_id,
        target=("DOCUMENT", document.id),
    )
    ctx.db.commit()
    return Response(
        body, media_type="application/pdf", headers={"Content-Disposition": 'attachment; filename="marked-drawing.pdf"'}
    )


def _item(ctx: Ctx, item_id: str, perm: Perm | None = None) -> TakeoffItem:
    item = ctx.db.get(TakeoffItem, item_id)
    if item is None:
        raise not_found("Count")
    try:
        revision = ctx.revision(item.revision_id, perm)
    except ApiError as exc:
        raise not_found("Count") if exc.status == 404 else exc from None
    if revision.document.purged_at:
        raise conflict("This document's content was permanently deleted.")
    return item
