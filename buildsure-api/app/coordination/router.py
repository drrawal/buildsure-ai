"""Clashes and issues from BIM programs, and a read-only parts list from IFC files.

Nothing here writes to a model. Files come in by upload; decisions stay in this program.
"""

import hashlib
import os
import tempfile
from typing import Annotated, Literal

from fastapi import APIRouter, File, Form, Response, UploadFile
from pydantic import Field
from sqlalchemy import func, insert, select
from sqlalchemy.orm import Session, selectinload

from app.coordination.ifc import read
from app.coordination.issues import Issue, read_bcf, read_navisworks
from app.core import jobs
from app.core.config import get_settings
from app.core.context import Ctx, CtxDep, notify
from app.core.db import new_id, utcnow
from app.core.errors import ApiError, conflict, invalid, not_found
from app.core.permissions import Perm
from app.core.schemas import In, Out, UserRef, datetime
from app.documents.storage import get_storage
from app.documents.validation import clean_filename, scan
from app.models import CoordinationIssue, ModelElement, ModelImport, Project, Rfi

router = APIRouter(prefix="/coordination", tags=["coordination"])
JOB = "read_model"
Status = Literal["OPEN", "IN_PROGRESS", "RESOLVED", "ACCEPTED"]
SETTLED = {"RESOLVED", "ACCEPTED"}
# What the other program already decided. Everything else starts as open.
STARTS = {"resolved": "RESOLVED", "closed": "RESOLVED", "approved": "ACCEPTED"}


class ImportOut(Out):
    id: str
    kind: Literal["BCF", "NAVISWORKS", "IFC"]
    filename: str
    summary: dict
    created_by: UserRef
    created_at: datetime


class ElementRef(Out):
    guid: str
    name: str
    system: str
    file: str


class IssueOut(Out):
    id: str
    number: int
    title: str
    description: str
    location: str
    distance_mm: float | None
    point: list[float] | None
    elements: list[ElementRef]
    source_status: str
    status: Status
    priority: Literal["LOW", "NORMAL", "HIGH"]
    note: str
    assignee: UserRef | None
    rfi_id: str | None
    resolved_by: UserRef | None
    resolved_at: datetime | None
    source_file: str
    gone: bool  # not in the newest file of the same kind
    returned: bool  # settled here, but the newest file, made later, still reports it as open


class CoordinationOut(Out):
    imports: list[ImportOut]
    issues: list[IssueOut]


def issues_of(ctx: Ctx, project_id: str) -> tuple[list[ModelImport], list[IssueOut]]:
    imports = list(
        ctx.db.scalars(
            select(ModelImport).where(ModelImport.project_id == project_id).order_by(ModelImport.created_at.desc())
        )
    )
    newest = {}
    for item in imports:
        newest.setdefault(item.kind, item)
    rows = ctx.db.scalars(
        select(CoordinationIssue)
        .where(CoordinationIssue.project_id == project_id)
        .options(selectinload(CoordinationIssue.source))
        .order_by(CoordinationIssue.number)
    )
    return imports, [_issue_out(i, newest) for i in rows]


def _issue_out(issue: CoordinationIssue, newest: dict[str, ModelImport]) -> IssueOut:
    last = newest.get(issue.source.kind)
    gone = last is not None and last.id != issue.import_id
    returned = bool(
        issue.status == "RESOLVED"
        and issue.resolved_at
        and not gone
        and issue.source.created_at > issue.resolved_at
        and issue.source_status.lower() not in STARTS
    )
    fields = (
        "id",
        "number",
        "title",
        "description",
        "location",
        "distance_mm",
        "point",
        "source_status",
        "status",
        "priority",
        "note",
        "rfi_id",
        "resolved_at",
    )
    return IssueOut(
        **{k: getattr(issue, k) for k in fields},
        elements=[ElementRef(**e) for e in issue.elements],
        assignee=UserRef.model_validate(issue.assignee) if issue.assignee else None,
        resolved_by=UserRef.model_validate(issue.resolved_by) if issue.resolved_by else None,
        source_file=issue.source.filename,
        gone=gone,
        returned=returned,
    )


@router.get("", response_model=CoordinationOut)
def coordination(project_id: str, ctx: CtxDep):
    project = ctx.project(project_id)
    imports, issues = issues_of(ctx, project.id)
    return CoordinationOut(imports=[ImportOut.model_validate(i) for i in imports], issues=issues)


@router.post("/import", response_model=CoordinationOut, status_code=201)
def import_file(ctx: CtxDep, project_id: Annotated[str, Form()], file: Annotated[UploadFile, File()]):
    """A BCF file, a Navisworks clash report in XML, or an IFC model. The original is stored unchanged."""
    project = ctx.project(project_id, Perm.COORDINATION_EDIT)
    limit = get_settings().max_upload_mb * 1024 * 1024
    data = file.file.read(limit + 1)
    if len(data) > limit:
        raise ApiError(413, "too_large", f"The file is larger than {get_settings().max_upload_mb} MB.")
    scan(data)
    start = data[:200].lstrip(b"\xef\xbb\xbf \r\n\t")
    if data.startswith(b"PK"):
        kind, found, ending = "BCF", read_bcf(data), "bcf"
    elif start.startswith(b"ISO-10303-21"):
        if not data.rstrip(b"\x00 \r\n\t").endswith(b"END-ISO-10303-21;"):
            raise invalid("The IFC file is not complete. Export or copy it again.")
        kind, found, ending = "IFC", [], "ifc"
    elif start.startswith(b"<") or data.startswith((b"\xff\xfe", b"\xfe\xff")):
        kind, found, ending = "NAVISWORKS", read_navisworks(data), "xml"
    else:
        raise ApiError(415, "not_supported", "Send a BCF file, a Navisworks clash report (XML) or an IFC file.")
    if kind == "BCF" and not found:
        raise invalid("The file holds no issues.")
    digest = hashlib.sha256(data).hexdigest()
    last = ctx.db.scalar(
        select(ModelImport)
        .where(ModelImport.project_id == project.id, ModelImport.kind == kind)
        .order_by(ModelImport.created_at.desc())
        .limit(1)
    )
    if last and last.sha256 == digest and last.summary.get("state") != "FAILED":
        raise conflict("This is the same file as the last one.", "duplicate_file")
    import_id = new_id()
    record = ModelImport(
        id=import_id,
        project_id=project.id,
        kind=kind,
        filename=clean_filename(file.filename),
        sha256=digest,
        storage_key=f"{project.id}/models/{import_id}.{ending}",
        created_by_id=ctx.user.id,
    )
    ctx.db.add(record)
    ctx.db.flush()
    if kind == "IFC":
        record.summary = {"state": "QUEUED"}
        jobs.enqueue(ctx.db, JOB, {"import_id": import_id})
    else:
        record.summary = _merge(ctx, project, record, found)
    ctx.audit(
        "coordination.imported", f"Imported {record.filename}", project_id=project.id, target=("MODEL", import_id)
    )
    get_storage().save(record.storage_key, data)
    try:
        ctx.db.commit()
    except Exception:
        get_storage().delete(record.storage_key)
        raise
    return coordination(project.id, ctx)


def _merge(ctx: Ctx, project: Project, record: ModelImport, found: list[Issue]) -> dict:
    """Known issues get the new facts from the file. What people decided here is never overwritten."""
    known = {
        i.external_id: i
        for i in ctx.db.scalars(select(CoordinationIssue).where(CoordinationIssue.project_id == project.id))
    }
    before = len(known)
    number = max((i.number for i in known.values()), default=0)
    for issue in found:
        row = known.get(issue.external_id)
        if row is None:
            number += 1
            status = STARTS.get(issue.status.lower(), "OPEN")
            row = known[issue.external_id] = CoordinationIssue(
                project_id=project.id,
                external_id=issue.external_id,
                number=number,
                status=status,
                priority=issue.priority,
            )
            ctx.db.add(row)
        row.import_id = record.id
        row.title, row.description, row.location = issue.title[:300], issue.description, issue.location[:200]
        row.distance_mm, row.point, row.elements = issue.distance_mm, issue.point, issue.elements
        row.source_status = issue.status[:60]
    unique = len({i.external_id for i in found})
    return {"state": "DONE", "issues": unique, "new": len(known) - before}


class IssueEdit(In):
    status: Status | None = None
    priority: Literal["LOW", "NORMAL", "HIGH"] | None = None
    assignee_id: str | None = None
    note: str | None = Field(default=None, max_length=2000)


def _issue(ctx: Ctx, issue_id: str, perm: Perm) -> CoordinationIssue:
    issue = ctx.db.get(CoordinationIssue, issue_id)
    if issue is None:
        raise not_found("Issue")
    try:
        ctx.project(issue.project_id, perm)
    except ApiError as exc:
        raise not_found("Issue") if exc.status == 404 else exc from None
    return issue


def _one(ctx: Ctx, issue: CoordinationIssue) -> IssueOut:
    return next(i for i in issues_of(ctx, issue.project_id)[1] if i.id == issue.id)


@router.patch("/issues/{issue_id}", response_model=IssueOut)
def edit_issue(issue_id: str, body: IssueEdit, ctx: CtxDep):
    issue = _issue(ctx, issue_id, Perm.COORDINATION_EDIT)
    if body.note is not None:
        issue.note = body.note
    if body.status in SETTLED and body.status != issue.status and len(issue.note) < 3:
        raise invalid("Say how this was settled.", {"note": "Enter how it was settled."})
    if body.status and body.status != issue.status:
        issue.status = body.status
        settled = body.status in SETTLED
        issue.resolved_by_id, issue.resolved_at = (ctx.user.id, utcnow()) if settled else (None, None)
    if body.priority:
        issue.priority = body.priority
    if "assignee_id" in body.model_fields_set and body.assignee_id != issue.assignee_id:
        issue.assignee_id = ctx.member(issue.project_id, body.assignee_id)
        ctx.notify(
            issue.assignee_id,
            "coordination",
            f"Coordination issue {issue.number} is assigned to you",
            f"/projects/{issue.project_id}/coordination?issue={issue.id}",
        )
    ctx.audit(
        "coordination.changed",
        f"Changed coordination issue {issue.number}: {issue.status.lower().replace('_', ' ')}",
        project_id=issue.project_id,
        target=("ISSUE", issue.id),
    )
    ctx.db.commit()
    ctx.db.refresh(issue)
    return _one(ctx, issue)


@router.post("/issues/{issue_id}/rfi", response_model=IssueOut, status_code=201)
def rfi_from_issue(issue_id: str, ctx: CtxDep):
    """Prepare a draft RFI from the facts in the file. A person reviews it before it is sent."""
    from app.rfis.router import _next_number

    issue = _issue(ctx, issue_id, Perm.RFI_EDIT)
    if issue.rfi_id:
        raise conflict("This issue already has an RFI.")
    lines = [f"Coordination issue {issue.number}: {issue.title}"]
    if issue.location:
        lines.append(f"Location: {issue.location}")
    if issue.distance_mm is not None:
        size = abs(issue.distance_mm)
        word = "The parts overlap by" if issue.distance_mm < 0 else "Distance reported"
        lines.append(f"{word} {size:.0f} mm ({size / 25.4:.2f} in).")
    if issue.elements:
        names = [" / ".join(filter(None, [e["name"], e["system"], e["guid"]])) for e in issue.elements[:6]]
        lines.append("Parts in the model:\n" + "\n".join(f"- {n}" for n in names))
    lines.append("Please confirm which part should move, or provide direction.")
    rfi = Rfi(
        project_id=issue.project_id,
        number=_next_number(ctx, issue.project_id),
        created_by_id=ctx.user.id,
        draft_source="TEMPLATE",
        subject=f"Coordination: {issue.title}"[:300],
        question="\n\n".join(lines),
    )
    ctx.db.add(rfi)
    ctx.db.flush()
    issue.rfi_id = rfi.id
    ctx.audit("rfi.drafted", f"Prepared a draft for {rfi.number}", project_id=issue.project_id, target=("RFI", rfi.id))
    ctx.db.commit()
    return _one(ctx, issue)


# --- parts list from IFC --------------------------------------------------------------------------


def _read_model(db: Session, payload: dict) -> None:
    record = db.get(ModelImport, payload["import_id"])
    if record is None or record.summary.get("state") == "DONE":
        return
    handle, path = tempfile.mkstemp(suffix=".ifc")
    try:
        with os.fdopen(handle, "wb") as file:
            file.write(get_storage().load(record.storage_key))
        rows = read(path)
    except ValueError:
        # Trying again cannot help a damaged file.
        record.summary = {"state": "FAILED", "error": "The IFC file is damaged or too large, and could not be read."}
        return
    finally:
        os.unlink(path)
    if rows:
        db.execute(insert(ModelElement), [{"id": new_id(), "import_id": record.id, **r} for r in rows])
    record.summary = {"state": "DONE", "elements": len(rows)}
    project = db.get(Project, record.project_id)
    notify(
        db,
        project.organization_id,
        record.created_by_id,
        "processing",
        f"{record.filename}: {len(rows)} parts listed",
        f"/projects/{project.id}/coordination?view=parts",
    )


def _model_failed(db: Session, payload: dict, error: str) -> None:
    if record := db.get(ModelImport, payload["import_id"]):
        record.summary = {"state": "FAILED", "error": "The IFC file could not be read. Try again."}


jobs.register(JOB, _read_model, _model_failed)


class PartOut(Out):
    kind: str
    description: str
    size: str
    system: str
    level: str
    count: int
    length_m: float | None
    count_before: int | None
    length_before_m: float | None


class CutOut(Out):
    guid: str
    kind: str
    description: str
    size: str
    system: str
    level: str
    length_mm: float


class PartsOut(Out):
    file: ImportOut
    compared_with: ImportOut | None
    parts: list[PartOut]
    cuts: list[CutOut]  # at most the first 2,000; the export holds all
    cut_count: int


def _words(ifc_class: str) -> str:
    text = "".join(f" {c}" if c.isupper() else c for c in ifc_class.removeprefix("Ifc")).strip()
    return text.capitalize()


def _model(ctx: Ctx, import_id: str) -> ModelImport:
    record = ctx.db.get(ModelImport, import_id)
    if record is None or record.kind != "IFC":
        raise not_found("Model")
    try:
        ctx.project(record.project_id)
    except ApiError as exc:
        raise not_found("Model") if exc.status == 404 else exc from None
    return record


def _groups(db: Session, import_id: str) -> dict[tuple, tuple[int, float | None]]:
    e = ModelElement
    kind = func.coalesce(func.nullif(e.type_name, ""), e.name)
    rows = db.execute(
        select(e.ifc_class, kind, e.size, e.system, e.level, func.count(), func.sum(e.length_mm))
        .where(e.import_id == import_id)
        .group_by(e.ifc_class, kind, e.size, e.system, e.level)
    )
    return {tuple(r[:5]): (r[5], round(r[6] / 1000, 2) if r[6] else None) for r in rows}


def parts_of(ctx: Ctx, record: ModelImport, before: ModelImport | None) -> list[PartOut]:
    new, old = _groups(ctx.db, record.id), _groups(ctx.db, before.id) if before else {}
    empty = (0, None)
    return [
        PartOut(
            kind=_words(k[0]),
            description=k[1],
            size=k[2],
            system=k[3],
            level=k[4],
            count=new.get(k, empty)[0],
            length_m=new.get(k, empty)[1],
            count_before=old.get(k, empty)[0] if before else None,
            length_before_m=old.get(k, empty)[1] if before else None,
        )
        for k in sorted({*new, *old})
    ]


def cuts_of(ctx: Ctx, record: ModelImport, limit: int | None = None) -> list[CutOut]:
    e = ModelElement
    rows = ctx.db.scalars(
        select(e)
        .where(e.import_id == record.id, e.length_mm.is_not(None), e.ifc_class.contains("Segment"))
        .order_by(e.system, e.size, e.length_mm.desc(), e.guid)
        .limit(limit)
    )
    return [
        CutOut(
            guid=r.guid,
            kind=_words(r.ifc_class),
            description=r.type_name or r.name,
            size=r.size,
            system=r.system,
            level=r.level,
            length_mm=r.length_mm,
        )
        for r in rows
    ]


def _ready(ctx: Ctx, import_id: str, compare_to: str | None) -> tuple[ModelImport, ModelImport | None]:
    record, before = _model(ctx, import_id), _model(ctx, compare_to) if compare_to else None
    for item in filter(None, (record, before)):
        if item.summary.get("state") != "DONE":
            raise conflict("This model has not been read yet.", "processing")
    if before and before.project_id != record.project_id:
        raise not_found("Model")
    return record, before


@router.get("/models/{import_id}/parts", response_model=PartsOut)
def model_parts(import_id: str, ctx: CtxDep, compare_to: str | None = None):
    record, before = _ready(ctx, import_id, compare_to)
    e = ModelElement
    total = ctx.db.scalar(
        select(func.count()).where(e.import_id == record.id, e.length_mm.is_not(None), e.ifc_class.contains("Segment"))
    )
    return PartsOut(
        file=ImportOut.model_validate(record),
        compared_with=ImportOut.model_validate(before) if before else None,
        parts=parts_of(ctx, record, before),
        cuts=cuts_of(ctx, record, 2000),
        cut_count=total,
    )


@router.get("/models/{import_id}/parts/export", response_class=Response)
def export_parts(import_id: str, ctx: CtxDep, compare_to: str | None = None):
    from app.reports.builder import Report, Section, generated_line
    from app.reports.render import XLSX, to_xlsx

    record, before = _ready(ctx, import_id, compare_to)
    project = ctx.project(record.project_id, Perm.REPORT_EXPORT)

    def show(value: float | None) -> str:
        return "" if value is None else f"{value:g}"

    columns = ["Kind", "Type", "Size", "System", "Level", "Count", "Total length (m)"]
    rows = []
    for p in parts_of(ctx, record, before):
        row = [p.kind, p.description, p.size, p.system, p.level, str(p.count), show(p.length_m)]
        if before:
            row += [str(p.count_before), show(p.length_before_m), str(p.count - (p.count_before or 0))]
        rows.append(row)
    numbers = {5, 6}
    if before:
        columns += ["Count before", "Length before (m)", "Change in count"]
        numbers |= {7, 8, 9}
    cuts = [
        [c.guid, c.kind, c.description, c.size, c.system, c.level, f"{c.length_mm:g}", f"{c.length_mm / 25.4:.2f}"]
        for c in cuts_of(ctx, record)
    ]
    report = Report(
        "Parts and cut list: preview for shop review",
        f"{project.number} {project.name}, {record.filename}",
        [
            Section("Parts", columns, rows, numbers),
            Section(
                "Cut list",
                ["Model ID", "Kind", "Type", "Size", "System", "Level", "Length (mm)", "Length (in)"],
                cuts,
                {6, 7},
            ),
        ],
        [
            "DRAFT for review by the fabrication shop. Lengths are as written in the model, without joint allowances. "
            "Not approved for fabrication."
        ],
    )
    ctx.audit(
        "coordination.exported",
        f"Exported the parts list of {record.filename}",
        project_id=project.id,
        target=("MODEL", record.id),
    )
    ctx.db.commit()
    return Response(
        to_xlsx(report, generated_line(ctx)),
        media_type=XLSX,
        headers={"Content-Disposition": 'attachment; filename="parts-list.xlsx"'},
    )
