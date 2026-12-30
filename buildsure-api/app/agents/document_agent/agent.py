"""Reads a document: its pages, its kind, and every value with its exact position."""

from collections.abc import Callable

from app.documents.classify import doubt
from app.extraction.parsers import Candidate, holds_design_schedule, parse_lines, parse_specification, parse_tables
from app.extraction.reader import PageContent, PdfReader


def read_document(
    pdf: PdfReader, category: str, excluded: set[int], report: Callable[[int], None] = lambda _: None
) -> tuple[list[PageContent], list[Candidate]]:
    pages: list[PageContent] = []
    found: list[Candidate] = []
    tag: str | None = None
    in_list = False
    for number in range(1, pdf.page_count + 1):
        report(number)
        page = pdf.read(number)
        pages.append(page)
        if number in excluded:
            continue
        if category == "SPECIFICATION":
            values, in_list = parse_specification(page, in_list)
            found += values
        else:
            values, tag = parse_lines(page, tag)
            if category in {"DRAWING", "SCHEDULE"}:
                # Loose text on these sheets is notes and dimensions. Requirements come from its schedules.
                values = [v for v in values if v.tag or v.property == "DOCUMENT_HEADING"]
            names = {v.tag for v in values if v.property == "EQUIPMENT_TAG"}
            found += parse_tables(page, names.pop() if len(names) == 1 else None) + values
    return pages, found


def design_schedule_pages(pages: list[PageContent], excluded: set[int]) -> list[int]:
    """Returned submittals often include a copy of the engineer's schedule. Compared as submitted data, the requirement
    would be checked against itself and pass, so these pages count only as requirements."""
    return [p.number for p in pages if p.number not in excluded and holds_design_schedule(p)]


def category_doubt(category: str, pages: list[PageContent]) -> str:
    """The first page with words decides; some files start with an empty sheet."""
    return doubt(category, next((p.text for p in pages if p.text.strip()), ""))
