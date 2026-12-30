"""Suggests a document's category from its first page. It only ever asks a person to check; it changes nothing."""

import re
from dataclasses import dataclass


@dataclass(frozen=True)
class Suggestion:
    category: str
    name: str  # "an invoice"
    signs: tuple[str, ...]


# In order: the more specific kinds first. Two different signs are needed.
_KINDS: list[tuple[str, str, tuple[str, ...]]] = [
    ("OTHER", "an invoice", (
        r"\binvoice\b",
        r"\bamount due\b|\btotal due\b|\bsubtotal\b",
        r"\bbill to\b|\bdate due\b|\bdue date\b",
    )),
    ("OTHER", "a request for information", (
        r"\brequest for information\b|\bRFI\s*(?:#|no\b|number)?\s*:?\s*\d+",
        r"\bquestion\b",
        r"\bresponse\b|\banswer\b|\bdate required\b",
    )),
    ("SPECIFICATION", "a specification", (
        r"\bsection\s+\d{2}\s?\d{2}\s?\d{2}",
        r"\bpart\s+[1-3]\b\s*[-–—.:]?\s*(?:general|products|execution)",
        r"\baction submittals\b|\brelated (?:sections|documents)\b",
    )),
    ("SCHEDULE", "an equipment schedule", (
        r"\b(?:unit|equipment|coil|fan|pump|rtu|vav)\s+schedule\b",
        r"\bcfm\b",
        r"\bmbh\b",
    )),
    ("PRODUCT_DATA", "product data", (
        r"\bproduct data\b|\bsubmittal\b",
        r"\bmodel (?:number|no\b)|\bunit tag\b",
        r"\bmanufacturer\b|\bperformance (?:data|summary)\b",
    )),
]  # fmt: skip
_REQUIREMENTS = {"SCHEDULE", "DRAWING"}  # schedules are printed on drawings


def suggest(first_page: str) -> Suggestion | None:
    for category, name, patterns in _KINDS:
        signs = [m.group(0) for p in patterns if (m := re.search(p, first_page, re.I))]
        if len(signs) >= 2:
            return Suggestion(category, name, tuple(signs))
    return None


def doubt(category: str, first_page: str) -> str:
    """A sentence for the reviewer when the first page contradicts the chosen category; otherwise empty."""
    found = suggest(first_page)
    if found is None or found.category == category or {found.category, category} <= _REQUIREMENTS:
        return ""
    if category == "OTHER" or (category == "PRODUCT_DATA" and found.category == "SCHEDULE"):
        return ""  # never used for checks, or a submittal that starts with a copied schedule
    chosen = category.replace("_", " ").lower()
    signs = " and ".join(f"“{s}”" for s in found.signs[:2])
    return f"the first page looks like {found.name} ({signs}), but the document is filed as {chosen}"
