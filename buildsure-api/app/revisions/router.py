"""Compares two revisions of a document and lists what the change may affect.

Nothing here changes a submittal, RFI or decision. People decide whether a review needs to run again.
"""

import difflib
from typing import Literal

from fastapi import APIRouter, Response
from pydantic import Field
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.compliance.queries import FindingOut, ValueOut, current_findings, finding_out, outdated_links, value_out
from app.compliance.service import property_label
from app.compliance.values import Effective, current_values
from app.core.context import Ctx, CtxDep
from app.core.errors import conflict, invalid
from app.core.permissions import Perm
from app.core.schemas import In, Ok, Out, UserRef, datetime
from app.documents.router import RevisionOut
from app.documents.storage import get_storage
from app.models import DocumentRevision, Page, RevisionCheck, Rfi, RfiReference, SubmittalDocument
from app.revisions.drawing import PageDiff, cached, change_key, pair_pages
from app.rfis.router import RfiOut, rfi_out
from app.rules.engine import distinct
from app.submittals.router import SubmittalOut, submittal_outs

router = APIRouter(prefix="/revisions", tags=["revisions"])


class TextChange(Out):
    kind: Literal["ADDED", "REMOVED", "CHANGED"]
    old_page: int | None
    new_page: int | None
    old_text: str
    new_text: str


class ValueChange(Out):
    kind: Literal["ADDED", "REMOVED", "CHANGED"]
    equipment_tag: str | None
    property_label: str
    old: ValueOut | None
    new: ValueOut | None


class AffectedSubmittal(Out):
    submittal: SubmittalOut
    findings: list[FindingOut]  # recorded results that used a value which changed
    recommendation: str


class ComparisonOut(Out):
    document_id: str
    document_title: str
    project_id: str
    old: RevisionOut
    new: RevisionOut
    text_changes: list[TextChange]
    value_changes: list[ValueChange]
    equipment_added: list[str]
    equipment_removed: list[str]
    equipment_changed: list[str]
    affected_submittals: list[AffectedSubmittal]
    affected_rfis: list[RfiOut]


class ImpactOut(Out):
    submittal: SubmittalOut
    document_id: str
    document_title: str
    reviewed_revision_id: str
    reviewed_revision_label: str
    latest_revision_id: str
    latest_revision_label: str


def _lines(db: Session, revision_id: str) -> list[tuple[int, str]]:
    pages = db.scalars(select(Page).where(Page.revision_id == revision_id).order_by(Page.number))
    return [(p.number, line.strip()) for p in pages for line in p.text.splitlines() if line.strip()]


def text_changes(old: list[tuple[int, str]], new: list[tuple[int, str]]) -> list[TextChange]:
    matcher = difflib.SequenceMatcher(None, [t for _, t in old], [t for _, t in new], autojunk=False)
    changes = []
    for op, a0, a1, b0, b1 in matcher.get_opcodes():
        if op == "equal":
            continue
        kind = {"insert": "ADDED", "delete": "REMOVED", "replace": "CHANGED"}[op]
        before, after = old[a0:a1], new[b0:b1]
        paired = kind == "CHANGED" and len(before) == len(after)
        groups = [([x], [y]) for x, y in zip(before, after, strict=True)] if paired else [(before, after)]
        for left, right in groups:
            changes.append(
                TextChange(
                    kind=kind,
                    old_page=left[0][0] if left else None,
                    new_page=right[0][0] if right else None,
                    old_text="\n".join(t for _, t in left),
                    new_text="\n".join(t for _, t in right),
                )
            )
    return changes


def _group(values: list[Effective]) -> dict[tuple, list[Effective]]:
    groups: dict[tuple, list[Effective]] = {}
    for v in values:
        if v.source.property in {"DOCUMENT_HEADING", "EQUIPMENT_TAG"}:
            continue
        name = v.value if v.source.property == "REQUIRED_DOCUMENT" else ""
        kind = v.conditions.get("metric") or v.conditions.get("basis") or ""
        groups.setdefault((v.source.equipment_tag, v.source.property, kind, name), []).append(v)
    return groups


def value_changes(old: list[Effective], new: list[Effective]) -> list[ValueChange]:
    before, after = _group(old), _group(new)
    changes = []
    for key in sorted(before.keys() | after.keys(), key=lambda k: tuple(p or "" for p in k)):
        left, right = before.get(key, []), after.get(key, [])
        if left and right and len(distinct([v.reading for v in left + right])) == 1:
            continue
        first_left = left[0] if left else None
        # When a value is printed more than once, show one that actually differs.
        first_right = next(
            (r for r in right if not first_left or len(distinct([first_left.reading, r.reading])) > 1),
            right[0] if right else None,
        )
        kind = "CHANGED" if left and right else "ADDED" if right else "REMOVED"
        changes.append(
            ValueChange(
                kind=kind,
                equipment_tag=key[0],
                property_label=property_label(key[1], key[3] or key[2]),
                old=value_out(first_left) if first_left else None,
                new=value_out(first_right) if first_right else None,
            )
        )
    return changes


def _tags(values: list[Effective]) -> set[str]:
    return {v.source.equipment_tag for v in values if v.source.equipment_tag}


def _both(ctx: Ctx, old_id: str, new_id: str, perm: Perm | None = None) -> tuple[DocumentRevision, DocumentRevision]:
    old, new = ctx.revision(old_id, perm), ctx.revision(new_id, perm)
    if old.document_id != new.document_id:
        raise invalid("Choose two revisions of the same document.")
    if old.document.purged_at:
        raise conflict("This document's content was permanently deleted.")
    if any(r.status not in {"READY", "NEEDS_REVIEW"} for r in (old, new)):
        raise conflict("Both revisions must finish processing first.", "processing")
    return old, new


@router.get("/compare", response_model=ComparisonOut)
def compare(old_id: str, new_id: str, ctx: CtxDep):
    old, new = _both(ctx, old_id, new_id)
    db = ctx.db
    old_values, new_values = current_values(db, [old.id]), current_values(db, [new.id])
    values = value_changes(old_values, new_values)
    old_tags, new_tags = _tags(old_values), _tags(new_values)
    return ComparisonOut(
        document_id=old.document_id,
        document_title=old.document.title,
        project_id=old.document.project_id,
        old=RevisionOut.model_validate(old),
        new=RevisionOut.model_validate(new),
        text_changes=text_changes(_lines(db, old.id), _lines(db, new.id)),
        value_changes=values,
        equipment_added=sorted(new_tags - old_tags),
        equipment_removed=sorted(old_tags - new_tags),
        equipment_changed=sorted({c.equipment_tag for c in values if c.equipment_tag} & old_tags & new_tags),
        affected_submittals=_affected_submittals(ctx, old, values),
        affected_rfis=_affected_rfis(ctx, old),
    )


def _affected_submittals(ctx: Ctx, old: DocumentRevision, changes: list[ValueChange]) -> list[AffectedSubmittal]:
    changed_ids = {c.old.id for c in changes if c.old}
    links = ctx.db.scalars(select(SubmittalDocument).where(SubmittalDocument.revision_id == old.id))
    ids = {link.submittal_id for link in links}
    results = []
    for out in submittal_outs(ctx, [ctx.submittal(i) for i in sorted(ids)]):
        findings = [f for f in current_findings(ctx.db, [out.id]) if any(e.value_id in changed_ids for e in f.evidence)]
        if findings:
            advice = (
                f"{len(findings)} recorded results used a value that changed. "
                "Attach the new revision and run the review again."
            )
        elif changes:
            advice = "The values that changed were not used in its recorded results. Check any added values."
        else:
            advice = "No extracted values changed. Read the text changes to decide."
        if out.status in {"APPROVED", "APPROVED_AS_NOTED"}:
            advice += " Its approval still stands until an authorised person decides otherwise."
        results.append(
            AffectedSubmittal(submittal=out, findings=[finding_out(f) for f in findings], recommendation=advice)
        )
    return results


def _affected_rfis(ctx: Ctx, old: DocumentRevision) -> list[RfiOut]:
    rows = ctx.db.scalars(
        select(Rfi)
        .where(Rfi.id.in_(select(RfiReference.rfi_id).where(RfiReference.revision_id == old.id)))
        .options(selectinload(Rfi.responses))
        .order_by(Rfi.number)
    )
    return [rfi_out(r) for r in rows]


def impacts(ctx: Ctx, project_ids: list[str]) -> list[ImpactOut]:
    links = outdated_links(ctx.db, project_ids)
    outs = {s.id: s for s in submittal_outs(ctx, list({s.id: s for s, _ in links}.values()))}
    results = []
    for submittal, link in links:
        document = link.revision.document
        latest = document.revisions[-1]
        results.append(
            ImpactOut(
                submittal=outs[submittal.id], document_id=document.id, document_title=document.title,
                reviewed_revision_id=link.revision_id, reviewed_revision_label=link.revision.label,
                latest_revision_id=latest.id, latest_revision_label=latest.label,
            )
        )  # fmt: skip
    return results


# --- Page by page: what a person sees on the sheet -------------------------------------------------

Verdict = Literal["OK", "REJECTED", "FOLLOW_UP", "OPEN"]


class PagePair(Out):
    old_page: int | None  # None: the page exists only in the other revision
    new_page: int | None
    text_changed: bool


class CheckOut(Out):
    verdict: Verdict
    note: str
    user: UserRef
    created_at: datetime


class PageChange(Out):
    key: str
    group: Literal["VALUE", "TEXT", "DRAWING", "MOVED"]
    kind: Literal["ADDED", "REMOVED", "CHANGED", "MOVED"]
    label: str  # equipment and property, when the text is an extracted value
    old_text: str
    new_text: str
    old_box: list[float] | None
    new_box: list[float] | None
    check: CheckOut | None


class PageChangesOut(Out):
    old_page: int
    new_page: int
    changes: list[PageChange]
    left_out: int
    old_has_text: bool
    new_has_text: bool
    same_size: bool


class CheckIn(In):
    old_id: str
    new_id: str
    old_page: int
    new_page: int
    key: str
    verdict: Verdict
    note: str = Field(default="", max_length=2000)


@router.get("/pages", response_model=list[PagePair])
def page_pairs(old_id: str, new_id: str, ctx: CtxDep):
    """Which page of the later revision belongs to which page of the earlier one."""
    old, new = _both(ctx, old_id, new_id)
    before, after = [p.text for p in old.pages], [p.text for p in new.pages]
    return [
        PagePair(old_page=a, new_page=b, text_changed=not a or not b or before[a - 1].split() != after[b - 1].split())
        for a, b in pair_pages(before, after)
    ]


def _diff(old: DocumentRevision, new: DocumentRevision, old_page: int, new_page: int) -> PageDiff:
    if not (1 <= old_page <= old.page_count and 1 <= new_page <= new.page_count):
        raise invalid("That page does not exist.")
    files = {r.id: r.storage_key for r in (old, new)}
    return cached(old.id, new.id, old_page, new_page, lambda revision_id: get_storage().load(files[revision_id]))


def _touches(box: tuple | None, value: ValueOut | None, revision_id: str, page: int) -> bool:
    if box is None or value is None or value.source.revision_id != revision_id or value.source.page_number != page:
        return False
    other = value.bbox
    across = min(box[2], other[2]) - max(box[0], other[0])
    return across > 0 and min(box[3], other[3]) - max(box[1], other[1]) > 0


@router.get("/page-changes", response_model=PageChangesOut)
def page_changes(old_id: str, new_id: str, old_page: int, new_page: int, ctx: CtxDep):
    old, new = _both(ctx, old_id, new_id)
    diff = _diff(old, new, old_page, new_page)
    values = value_changes(current_values(ctx.db, [old.id]), current_values(ctx.db, [new.id]))
    rows = ctx.db.scalars(
        select(RevisionCheck)
        .where(RevisionCheck.old_revision_id == old.id, RevisionCheck.new_revision_id == new.id)
        .options(selectinload(RevisionCheck.user))
        .order_by(RevisionCheck.created_at)
    )
    checks = {c.change_key: c for c in rows}
    out = []
    for change in diff.changes:
        about = [
            f"{v.equipment_tag or ''} {v.property_label}".strip()
            for v in values
            if change.group == "TEXT"
            and (_touches(change.old_box, v.old, old.id, old_page) or _touches(change.new_box, v.new, new.id, new_page))
        ]
        key = change_key(change, old_page, new_page)
        check = checks.get(key)
        out.append(
            PageChange(
                key=key, kind=change.kind, label=", ".join(dict.fromkeys(about)),
                group="VALUE" if about else "MOVED" if change.kind == "MOVED" else change.group,
                old_text=change.old_text, new_text=change.new_text,
                old_box=change.old_box, new_box=change.new_box,
                check=CheckOut.model_validate(check) if check and check.verdict != "OPEN" else None,
            )
        )  # fmt: skip
    order = ["VALUE", "TEXT", "DRAWING", "MOVED"]
    out.sort(key=lambda c: order.index(c.group))
    return PageChangesOut(
        old_page=old_page, new_page=new_page, changes=out, left_out=diff.left_out,
        old_has_text=diff.has_text[0], new_has_text=diff.has_text[1], same_size=diff.same_size,
    )  # fmt: skip


@router.get("/page-marks", response_class=Response, responses={200: {"content": {"image/png": {}}}})
def page_marks(
    old_id: str, new_id: str, old_page: int, new_page: int, view: Literal["old", "new", "overlay"], ctx: CtxDep
):
    """The changed lines and text in colour: transparent for one side, or both revisions on top of each other."""
    diff = _diff(*_both(ctx, old_id, new_id), old_page, new_page)
    return Response(diff.marks[view], media_type="image/png", headers={"Cache-Control": "private, no-store"})


@router.post("/checks", response_model=CheckOut, status_code=201)
def check_change(body: CheckIn, ctx: CtxDep):
    """Records that a person looked at one change. It never changes a submittal, a result or an approval."""
    old, new = _both(ctx, body.old_id, body.new_id, Perm.FINDING_DECIDE)
    diff = _diff(old, new, body.old_page, body.new_page)
    change = next((c for c in diff.changes if change_key(c, body.old_page, body.new_page) == body.key), None)
    if change is None:
        raise invalid("That change is not in this comparison. Reload the page.")
    if body.verdict in {"FOLLOW_UP", "REJECTED"} and not body.note:
        asked = "Say what needs a follow-up." if body.verdict == "FOLLOW_UP" else "Say why the change is rejected."
        raise invalid(asked, {"note": "Required."})
    if change.group == "TEXT":
        what = " to ".join(f"“{t[:80]}”" for t in (change.old_text, change.new_text) if t)
    else:
        what = "lines or symbols"
    check = RevisionCheck(
        old_revision_id=old.id, new_revision_id=new.id, old_page=body.old_page, new_page=body.new_page,
        change_key=body.key, summary=f"{change.kind.capitalize()}: {what}", verdict=body.verdict, note=body.note,
        user_id=ctx.user.id,
    )  # fmt: skip
    ctx.db.add(check)
    said = {"OK": "Checked", "REJECTED": "Rejected", "FOLLOW_UP": "Asked for a follow-up on", "OPEN": "Reopened"}[
        body.verdict
    ]
    ctx.audit(
        "revision.change_checked",
        f"{said} a change in {old.document.title}, revision {old.label} to {new.label}, page {body.new_page}",
        project_id=old.document.project_id, target=("DOCUMENT", old.document_id),
    )  # fmt: skip
    ctx.db.commit()
    return check


class ReviewRequestIn(In):
    old_id: str
    new_id: str
    reviewer_id: str
    message: str = Field(default="", max_length=500)


@router.post("/review-request", response_model=Ok)
def request_review(body: ReviewRequestIn, ctx: CtxDep):
    """Asks someone on the project to check the changes. The request is sent as a notification."""
    old, new = _both(ctx, body.old_id, body.new_id, Perm.COMMENT)
    document = old.document
    if body.reviewer_id == ctx.user.id:
        raise invalid("Choose another person.", {"reviewer_id": "Choose another person."})
    reviewer = ctx.member(document.project_id, body.reviewer_id)
    title = f"{ctx.user.name} asks you to check {document.title}, revision {old.label} to {new.label}"
    if body.message:
        title += f": {body.message}"
    link = f"/revisions?document={document.id}&old={old.id}&new={new.id}"
    ctx.notify(reviewer, "revision", title[:300], link)
    ctx.audit(
        "revision.review_requested", f"Asked for a check of {document.title}, revision {old.label} to {new.label}",
        project_id=document.project_id, target=("DOCUMENT", document.id),
    )  # fmt: skip
    ctx.db.commit()
    return Ok()


@router.get("/impacts", response_model=list[ImpactOut])
def list_impacts(ctx: CtxDep, project_id: str | None = None):
    """Submittals that were reviewed against a revision that is no longer the latest."""
    return impacts(ctx, ctx.project_ids(project_id))
