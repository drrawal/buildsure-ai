"""Processes one document revision: a fixed order of agents, run by the job worker."""

import logging
import time
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import TypedDict

from langgraph.graph import END, START, StateGraph
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.agents.document_agent.agent import category_doubt, design_schedule_pages, read_document
from app.agents.hvac_compliance_agent.agent import review_waiting_submittals
from app.agents.verification_agent.agent import check_values
from app.core import jobs
from app.core.config import get_settings
from app.core.context import notify
from app.core.db import utcnow
from app.documents.storage import get_storage
from app.documents.validation import check_pdf
from app.extraction.geometry import displayed_to_unrotated
from app.extraction.parsers import Candidate
from app.extraction.reader import ImageReader, PageContent, PdfReader
from app.extraction.verify import Verification
from app.models import DocumentRevision, ExtractedValue, ExtractionRun, Page, ValueCorrection
from app.search.meaning import index_revision

log = logging.getLogger("buildsure.extraction")

METHOD = "pdfplumber tables and lines"
METHOD_VERSION = "1.4.1"  # change whenever extraction behaviour changes
JOB = "process_revision"

image_reader = ImageReader()


class Steps:
    """What each agent did, kept with the run so that people can see it."""

    def __init__(self) -> None:
        self.done: list[dict] = []

    @contextmanager
    def by(self, agent: str, *skills: str):
        started = time.monotonic()
        step = {"agent": agent, "skills": list(skills), "result": ""}
        yield step
        self.done.append({**step, "seconds": round(time.monotonic() - started, 1)})


@dataclass
class Work:
    """One document on its way through the agents."""

    db: Session
    revision: DocumentRevision
    run: ExtractionRun
    pdf: PdfReader
    payload: dict
    known: dict[int, Page]
    excluded: set[int]
    steps: Steps = field(default_factory=Steps)
    pages: list[PageContent] = field(default_factory=list)
    found: list[Candidate] = field(default_factory=list)
    checks: list[Verification] = field(default_factory=list)
    schedules: list[int] = field(default_factory=list)
    unclear: str = ""

    def step(self, status: str, detail: str = "") -> None:
        self.revision.status, self.revision.status_detail = status, detail
        self.db.commit()


class State(TypedDict):
    work: Work


READING = {
    "SPECIFICATION": ("specification-analysis",),
    "DRAWING": ("drawing-sheet-analysis", "hvac-equipment-analysis"),
    "SCHEDULE": ("drawing-sheet-analysis", "hvac-equipment-analysis"),
}


def read(state: State) -> State:
    w = state["work"]
    category = w.revision.document.category
    skills = READING.get(category, ("hvac-equipment-analysis", "drawing-sheet-analysis"))
    with w.steps.by("document_agent", "document-classification", *skills) as did:
        w.pages, w.found = read_document(
            w.pdf, category, w.excluded,
            lambda number: w.step("PROCESSING", f"Reading page {number} of {w.revision.page_count}"),
        )  # fmt: skip
        w.schedules = design_schedule_pages(w.pages, w.excluded)
        w.unclear = category_doubt(category, w.pages)
        did["result"] = f"Read {_count(len(w.pages), 'page')} and found {_count(len(w.found), 'entry', 'entries')}"
    return state


def check(state: State) -> State:
    w = state["work"]
    w.step("EXTRACTING")
    with w.steps.by("verification_agent", "evidence-validation", "unit-normalization") as did:
        w.checks = check_values(
            w.pdf, w.pages, w.found, get_settings().require_image_verification,
            lambda number: w.step("EXTRACTING", f"Checking value {number} of {len(w.found)}"),
        )  # fmt: skip
        sure = sum(c.status == "VERIFIED" for c in w.checks)
        did["result"] = f"Confirmed {sure} of {_count(len(w.found), 'entry', 'entries')} with a second reading"
    return state


def save(state: State) -> State:
    w = state["work"]
    db, revision, run, pages = w.db, w.revision, w.run, w.pages
    by_number = {p.number: p for p in pages}

    w.step("INDEXING")
    indexed = index_revision(db, revision.id, [(p.number, p.text) for p in pages if p.number not in w.excluded])
    for page in pages:
        row = w.known.get(page.number) or Page(revision_id=revision.id, number=page.number)
        row.width, row.height, row.rotation = page.width, page.height, page.rotation
        row.text, row.text_source = page.text, page.source
        db.add(row)

    values = []
    for candidate, check in zip(w.found, w.checks, strict=True):
        page = by_number[candidate.page]
        values.append(
            ExtractedValue(
                run_id=run.id,
                revision_id=revision.id,
                equipment_tag=candidate.tag,
                property=candidate.property,
                raw_text=candidate.raw,
                value=candidate.value[:200],
                unit=candidate.unit,
                conditions=candidate.conditions,
                page_number=candidate.page,
                bbox=list(displayed_to_unrotated(candidate.box, page.rotation, page.width, page.height)),
                method="rapidocr" if page.source != "TEXT_LAYER" or page.in_picture(candidate.box) else "pdfplumber",
                model_confidence=page.confidence,
                verification=check.status,
                verification_method=check.method,
                verification_detail=check.detail,
            )
        )
    db.add_all(values)
    db.flush()
    _carry_corrections(db, revision.id, values)

    data_values = [v for v in values if v.property not in {"DOCUMENT_HEADING", "EQUIPMENT_TAG"}]
    unsure = sum(v.verification in {"DISAGREEMENT", "UNVERIFIED"} for v in data_values)
    scanned = [p.number for p in pages if p.source == "OCR"]
    pictured = [p.number for p in pages if p.pictures and p.number not in w.excluded]
    unread = [p.number for p in pages if p.source == "NONE"]
    dense = [p.number for p in pages if p.dense and p.number not in w.excluded]
    run.summary = {
        "pages": len(pages),
        "values": len(data_values),
        "verified": sum(v.verification == "VERIFIED" for v in data_values),
        "needs_check": unsure,
        "tags": sorted({v.equipment_tag for v in values if v.equipment_tag}),
        "scanned_pages": scanned,
        "pictured_pages": pictured,
        "unread_pages": unread,
        "dense_pages": dense,
        "schedule_pages": w.schedules,
        "indexed_passages": indexed,
    }
    db.execute(update(ExtractionRun).where(ExtractionRun.revision_id == revision.id).values(is_current=False))
    run.is_current, run.status, run.finished_at = True, "SUCCEEDED", utcnow()

    problems = [w.unclear] if w.unclear else []
    if w.schedules and revision.document.category == "PRODUCT_DATA":
        problems.append(f"page {_list(w.schedules)} holds a design schedule, which is never used as submitted data")
    if unsure:
        problems.append(f"{unsure} extracted value{'s' if unsure != 1 else ''} could not be verified")
    if scanned:
        problems.append(f"page {_list(scanned)} read from a scan")
    if pictured:
        problems.append(f"page {_list(pictured)} partly read from a picture")
    if unread:
        problems.append(f"no readable text on page {_list(unread)}")
    if dense:
        problems.append(f"tables not read on page {_list(dense)}, because the drawing is too dense")
    if not data_values and revision.document.category in {"SCHEDULE", "SPECIFICATION", "PRODUCT_DATA"}:
        problems.append("no equipment data was recognized")
    revision.status = "NEEDS_REVIEW" if problems else "READY"
    detail = "; ".join(problems)
    revision.status_detail = detail[:1].upper() + detail[1:]
    if w.payload.get("notify", True):
        outcome = "needs a check" if problems else "is ready"
        _notify_uploader(db, revision, f"{revision.document.title} {outcome}")
    db.flush()
    return state


def review(state: State) -> State:
    w = state["work"]
    with w.steps.by("hvac_compliance_agent", "submittal-compliance", "unit-normalization") as did:
        reviewed = review_waiting_submittals(w.db, w.revision.id)
        did["result"] = f"Checked {_count(reviewed, 'waiting submittal')}" if reviewed else "No submittal was waiting"
    if w.revision.document.category == "SPECIFICATION":
        jobs.enqueue(w.db, "read_requirements", {"revision_id": w.revision.id})
    w.run.summary = {**w.run.summary, "steps": w.steps.done}
    return state


def build_graph():  # noqa: ANN201
    """Read, check, save, review. No branch depends on a document's content or on a language model."""
    graph = StateGraph(State)
    for name, node in (("read", read), ("check", check), ("save", save), ("review", review)):
        graph.add_node(name, node)
    graph.add_edge(START, "read")
    graph.add_edge("read", "check")
    graph.add_edge("check", "save")
    graph.add_edge("save", "review")
    graph.add_edge("review", END)
    return graph.compile(name="buildsure-supervisor")


GRAPH = build_graph()


def process_revision(db: Session, payload: dict) -> None:
    revision = db.get(DocumentRevision, payload["revision_id"])
    if revision is None or revision.document.purged_at:
        return
    db.execute(
        update(ExtractionRun)
        .where(ExtractionRun.revision_id == revision.id, ExtractionRun.status == "RUNNING")
        .values(status="FAILED", error="Interrupted", finished_at=utcnow())
    )
    run = ExtractionRun(revision_id=revision.id, method=METHOD, method_version=METHOD_VERSION, is_current=False)
    db.add(run)
    revision.status, revision.status_detail = "VALIDATING", ""
    db.commit()
    data = get_storage().load(revision.storage_key)
    revision.page_count = check_pdf(data)
    revision.status = "PROCESSING"
    db.commit()
    known = {p.number: p for p in db.scalars(select(Page).where(Page.revision_id == revision.id))}
    excluded = {n for n, p in known.items() if not p.included}
    with PdfReader(data, image_reader) as pdf:
        GRAPH.invoke({"work": Work(db, revision, run, pdf, payload, known, excluded)})


def _count(n: int, one: str, many: str = "") -> str:
    return f"{n} {one if n == 1 else many or one + 's'}"


def _list(pages: list[int]) -> str:
    return ", ".join(map(str, pages[:8])) + ("…" if len(pages) > 8 else "")


def _carry_corrections(db: Session, revision_id: str, values: list[ExtractedValue]) -> None:
    """Processing a document again must not lose corrections that people already made."""
    previous = db.scalars(
        select(ExtractedValue)
        .join(ExtractionRun)
        .where(ExtractionRun.revision_id == revision_id, ExtractionRun.is_current)
    )
    new = {(v.page_number, v.property, v.equipment_tag, v.raw_text, tuple(v.bbox)): v for v in values}
    for old in previous:
        target = new.get((old.page_number, old.property, old.equipment_tag, old.raw_text, tuple(old.bbox)))
        if old.corrections and target:
            last = old.corrections[-1]
            db.add(
                ValueCorrection(
                    value_id=target.id,
                    user_id=last.user_id,
                    old_value=target.value,
                    old_unit=target.unit,
                    old_conditions=target.conditions,
                    new_value=last.new_value,
                    new_unit=last.new_unit,
                    new_conditions=last.new_conditions,
                    reason=f"Carried over when the document was processed again. {last.reason}",
                )
            )


def _notify_uploader(db: Session, revision: DocumentRevision, title: str) -> None:
    notify(
        db,
        revision.document.project.organization_id,
        revision.uploaded_by_id,
        "processing",
        title,
        f"/documents/{revision.document_id}?revision={revision.id}",
    )


def on_failure(db: Session, payload: dict, error: str) -> None:
    revision = db.get(DocumentRevision, payload["revision_id"])
    if revision is None:
        return
    db.execute(
        update(ExtractionRun)
        .where(ExtractionRun.revision_id == revision.id, ExtractionRun.status == "RUNNING")
        .values(status="FAILED", error=error, finished_at=utcnow())
    )
    revision.status = "FAILED"
    revision.status_detail = "Processing failed after several attempts. Try again or upload the file again."
    _notify_uploader(db, revision, f"{revision.document.title} could not be processed")


jobs.register(JOB, process_revision, on_failure)
