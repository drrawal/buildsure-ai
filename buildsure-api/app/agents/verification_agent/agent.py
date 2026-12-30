"""Reads every value a second time by another method. It may lower trust in a value, but never changes one."""

from collections.abc import Callable

from app.extraction.parsers import Candidate
from app.extraction.reader import PageContent, PdfReader
from app.extraction.verify import Verification, verify


def check_values(
    pdf: PdfReader, pages: list[PageContent], found: list[Candidate], use_images: bool,
    report: Callable[[int], None] = lambda _: None,
) -> list[Verification]:  # fmt: skip
    by_number = {p.number: p for p in pages}
    checks = []
    for index, candidate in enumerate(found):
        if index % 10 == 0:
            report(index + 1)
        checks.append(verify(candidate, by_number[candidate.page], pdf, use_images))
    return checks
