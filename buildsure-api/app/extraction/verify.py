"""Second-method check of every extracted value.

1. PDFium must find the same value in the cited region of the text layer.
2. OCR of the rendered page image must read the same value.
3. The value and unit must be physically plausible.
"""

import re
from dataclasses import dataclass

from app.extraction.geometry import displayed_to_unrotated
from app.extraction.parsers import Candidate
from app.extraction.properties import PROPERTIES
from app.extraction.reader import PageContent, PdfReader
from app.extraction.units import find_unit, numbers, to_base, to_decimal

TEXT_PROPERTIES = {"REFRIGERANT", "EQUIPMENT_TAG", "REQUIRED_DOCUMENT", "DOCUMENT_HEADING"}


@dataclass(frozen=True)
class Verification:
    status: str  # VERIFIED | TEXT_ONLY | DISAGREEMENT | UNVERIFIED
    method: str
    detail: str


def _key(text: str) -> str:
    return re.sub(r"[^A-Z0-9]", "", text.upper())


def same_reading(candidate: Candidate, other: str) -> bool:
    if candidate.property in TEXT_PROPERTIES:
        return _key(candidate.raw) in _key(other)
    return numbers(candidate.raw) == numbers(other)


def implausible(candidate: Candidate) -> str:
    prop = PROPERTIES[candidate.property]
    if prop.plausible is None:
        return ""
    value = to_decimal(candidate.value)
    if value is None:
        return "The value is not a number."
    base = to_base(value, candidate.unit) if prop.dimension else value
    if base is None:
        return "No unit was found."
    low, high = prop.plausible
    if candidate.unit == "MBH" and base > high and low <= base / 1000 <= high:
        return "This is too large for MBH. The data sheet probably means Btu/h. Check the source and correct the unit."
    return "" if low <= base <= high else "The value is outside the range expected for this property."


def verify(candidate: Candidate, page: PageContent, pdf: PdfReader, use_images: bool) -> Verification:
    if page.source != "TEXT_LAYER" or page.in_picture(candidate.box):
        return Verification(
            "UNVERIFIED", "", "Read from a scan or a picture by OCR only, with no second reading. Check the source."
        )
    if problem := implausible(candidate):
        return Verification("DISAGREEMENT", "plausibility", problem)

    if candidate.doubt:
        return Verification("UNVERIFIED", "", candidate.doubt)

    box = displayed_to_unrotated(candidate.box, page.rotation, page.width, page.height)
    text = pdf.text_in(page.number, box)
    if not same_reading(candidate, text):
        return Verification("DISAGREEMENT", "pdfium-text", f"A second reader found “{text.strip()[:80]}”.")
    if not use_images:
        return Verification("TEXT_ONLY", "pdfium-text", "Confirmed in the text layer; page image not checked.")

    seen = pdf.image_text_in(page, candidate.box)
    if not same_reading(candidate, seen):
        return Verification("DISAGREEMENT", "image-ocr", f"The page image reads “{seen.strip()[:80]}”.")
    if candidate.unit_cell:
        header = pdf.image_text_in(page, candidate.unit_cell.box)
        dimension = PROPERTIES[candidate.property].dimension
        # Multi-line headers are read poorly as one line, so only a *different* unit is a disagreement.
        other = find_unit(header, dimension)
        if other and other != candidate.unit:
            return Verification("DISAGREEMENT", "image-ocr", f"The unit label reads “{header.strip()[:80]}”.")
    return Verification("VERIFIED", "pdfium-text + image-ocr", "Text layer and page image agree.")
