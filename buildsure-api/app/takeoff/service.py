"""Counts of equipment on drawings. Software proposes; only a person's acceptance makes a count usable."""

import re
from collections import Counter
from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.core import jobs
from app.core.context import notify
from app.core.db import utcnow
from app.documents.storage import get_storage
from app.extraction.sheets import read_sheets
from app.models import (
    Document,
    DocumentRevision,
    ExtractedValue,
    ExtractionRun,
    Page,
    TakeoffChange,
    TakeoffItem,
    TakeoffRun,
)
from app.takeoff.detect import CLASSES, doubt, find_units

JOB = "count_takeoff"


def class_title(key: str) -> str:
    return CLASSES[key][0] if key in CLASSES else key.capitalize()


def next_count_ids(db: Session, project_id: str, symbol_class: str, many: int = 1) -> list[str]:
    """Numbers go up and are never used twice, so a count ID in an old export always means the same unit."""
    prefix = f"ME-{symbol_class}-"
    used = db.scalars(
        select(TakeoffItem.count_id).where(
            TakeoffItem.project_id == project_id, TakeoffItem.count_id.startswith(prefix, autoescape=True)
        )
    )
    last = max((int(c.removeprefix(prefix)) for c in used), default=0)
    return [f"{prefix}{n:03d}" for n in range(last + 1, last + 1 + many)]


@dataclass
class Current:
    """The counts that apply now: for each drawing, those on its newest counted revision."""

    items: list[TakeoffItem] = field(default_factory=list)
    runs: list[TakeoffRun] = field(default_factory=list)
    outdated: list[Document] = field(default_factory=list)  # a newer revision has not been counted

    def accepted(self) -> Counter:
        return Counter((i.symbol_class, i.level) for i in self.items if i.state == "ACCEPTED")

    def waiting(self) -> Counter:
        return Counter(i.symbol_class for i in self.items if i.state == "PROPOSED")


def current(db: Session, project_id: str) -> Current:
    result = Current()
    documents = db.scalars(
        select(Document)
        .where(Document.project_id == project_id, Document.purged_at.is_(None))
        .options(selectinload(Document.revisions))
        .order_by(Document.number, Document.title)
    )
    items: dict[str, list[TakeoffItem]] = {}
    for item in db.scalars(
        select(TakeoffItem)
        .where(TakeoffItem.project_id == project_id)
        .options(selectinload(TakeoffItem.changes).selectinload(TakeoffChange.user))
        .order_by(TakeoffItem.count_id)
    ):
        items.setdefault(item.revision_id, []).append(item)
    runs: dict[str, TakeoffRun] = {}
    for run in db.scalars(
        select(TakeoffRun)
        .join(DocumentRevision)
        .join(Document)
        .where(Document.project_id == project_id)
        .order_by(TakeoffRun.created_at)
    ):
        runs[run.revision_id] = run  # the last one wins
    for document in documents:
        for revision in reversed(document.revisions):
            run = runs.get(revision.id)
            if run:
                result.runs.append(run)
            if (run and run.status == "DONE") or items.get(revision.id):
                result.items += items.get(revision.id, [])
                if revision.id != document.revisions[-1].id:
                    result.outdated.append(document)
                break
    return result


def scheduled_tags(db: Session, project_id: str, state: Current) -> dict[str, tuple[str, str, int]]:
    """Tags listed in schedules, with the document, revision and page that lists them."""
    found: dict[str, tuple[str, str, int]] = {}
    for run in state.runs:
        if run.status == "DONE":
            schedules = {s["page"] for s in run.sheets if "SCHEDULE" in s["title"]}
            for tag, page in run.listed.items():
                if page in schedules:
                    found.setdefault(tag, (run.revision.document_id, run.revision_id, page))
    latest = {
        d.revisions[-1].id
        for d in db.scalars(
            select(Document).where(
                Document.project_id == project_id, Document.category == "SCHEDULE", Document.purged_at.is_(None)
            )
        )
        if d.revisions
    }
    rows = db.execute(
        select(ExtractedValue.equipment_tag, ExtractedValue.revision_id, ExtractedValue.page_number)
        .join(ExtractionRun)
        .where(
            ExtractedValue.revision_id.in_(latest), ExtractionRun.is_current, ExtractedValue.equipment_tag.is_not(None)
        )
        .order_by(ExtractedValue.page_number)
    )
    documents = {
        r.id: r.document_id for r in db.scalars(select(DocumentRevision).where(DocumentRevision.id.in_(latest)))
    }
    for tag, revision_id, page in rows:
        found.setdefault(tag, (documents[revision_id], revision_id, page))
    return found


def _count(db: Session, payload: dict) -> None:
    run = db.get(TakeoffRun, payload["run_id"])
    if run is None or run.status == "DONE" or run.revision.document.purged_at:
        return
    revision, document = run.revision, run.revision.document
    pages = list(db.scalars(select(Page).where(Page.revision_id == revision.id, Page.included).order_by(Page.number)))
    readable = [p for p in pages if p.text_source == "TEXT_LAYER"]
    data = get_storage().load(revision.storage_key)
    units, sheets, listed = find_units(read_sheets(data, readable), f"{document.number} {document.title}")
    known = {
        i.tag: i
        for i in db.scalars(select(TakeoffItem).where(TakeoffItem.revision_id == revision.id))
        if i.method != "MANUAL"
    }
    earlier = [r for r in document.revisions if r.sequence < revision.sequence]
    accepted_before = {
        i.tag: (i.count_id, r.label)
        for r in earlier
        for i in db.scalars(select(TakeoffItem).where(TakeoffItem.revision_id == r.id, TakeoffItem.state == "ACCEPTED"))
        if i.tag
    }
    numbers = {
        key: iter(next_count_ids(db, document.project_id, key, many))
        for key, many in Counter(u.symbol_class for u in units).items()
    }
    for unit in units:
        first = unit.spots[0]
        note = doubt(unit)
        if before := accepted_before.get(unit.tag):
            note = f"Accepted on revision {before[1]} as {before[0]}. Confirm it on this revision. {note}".strip()
        values = {
            "symbol_class": unit.symbol_class,
            "page_number": first.page,
            "sheet": first.sheet.number[:40],
            "level": first.sheet.level or next((s.sheet.level for s in unit.spots if s.sheet.level), ""),
            "room": first.room or next((s.room for s in unit.spots if s.room), ""),
            "bbox": first.bbox,
            "also_at": [{"page": s.page, "sheet": s.sheet.number, "bbox": s.bbox} for s in unit.spots[1:]],
            "method": "STACKED_TAG" if first.stacked else "TAG",
            "doubt": note,
        }
        item = known.pop(unit.tag, None)
        if item is None:
            db.add(
                TakeoffItem(
                    project_id=document.project_id,
                    revision_id=revision.id,
                    tag=unit.tag,
                    count_id=next(numbers[unit.symbol_class]),
                    created_by_id=run.created_by_id,
                    **values,
                )
            )
        elif item.state == "PROPOSED" and not item.changes:
            for key, value in values.items():
                setattr(item, key, value)
    for item in known.values():
        if item.state == "PROPOSED" and not item.changes:
            item.doubt = "This tag was not found when the drawing was counted again."
    run.sheets = [
        {"page": n, "number": s.number, "title": s.title, "kind": s.kind, "level": s.level} for n, s in sheets.items()
    ] + [
        {
            "page": p.number,
            "number": "",
            "title": "No text layer: this sheet was not counted",
            "kind": "SCAN",
            "level": "",
        }
        for p in pages
        if p not in readable
    ]
    run.listed, run.status = listed, "DONE"
    notify(
        db,
        document.project.organization_id,
        run.created_by_id,
        "processing",
        f"{document.title}: {len(units)} units found and waiting for review",
        f"/projects/{document.project_id}/takeoff",
    )


def _failed(db: Session, payload: dict, error: str) -> None:
    run = db.get(TakeoffRun, payload["run_id"])
    if run:
        run.status, run.error = "FAILED", "The drawing could not be counted. Try again."


jobs.register(JOB, _count, _failed)


def record(db: Session, item: TakeoffItem, user_id: str, changes: dict, reason: str = "", note: str = "") -> None:
    before = {k: getattr(item, k) for k in changes}
    for key, value in changes.items():
        setattr(item, key, value)
    db.add(TakeoffChange(item_id=item.id, user_id=user_id, before=before, after=changes, reason=reason, note=note))
    if "state" in changes:
        decided = changes["state"] != "PROPOSED"
        item.reviewed_by_id, item.reviewed_at = (user_id, utcnow()) if decided else (None, None)


def natural(text: str) -> list:
    return [(0, int(p), "") if p.isdigit() else (1, 0, p) for p in re.split(r"(\d+)", text) if p]
