"""Words with positions, read quickly with PDFium. For work that needs places on a page but no table reading."""

from collections.abc import Iterator

import pypdfium2 as pdfium

from app.extraction.geometry import BBox, displayed_to_unrotated, union
from app.extraction.reader import PDFIUM_LOCK, PageContent, Word, group_lines, page_words
from app.models import Page


def read_sheets(data: bytes, pages: list[Page]) -> Iterator[PageContent]:
    """Each wanted page with its lines. The lock is taken per page, so other work can go on in between."""
    with PDFIUM_LOCK:
        pdf = pdfium.PdfDocument(data)
    try:
        for row in pages:
            content = PageContent(row.number, row.width, row.height, row.rotation, "TEXT_LAYER")
            with PDFIUM_LOCK:
                page = pdf[row.number - 1]
                words = page_words(page, content)
                page.close()
            content.lines = group_lines(words)
            yield content
    finally:
        with PDFIUM_LOCK:
            pdf.close()


def place(page: PageContent, words: list[Word]) -> list[float]:
    """The box around these words, in the form that is stored."""
    box: BBox = union([w.box for w in words])
    return list(displayed_to_unrotated(box, page.rotation, page.width, page.height))
