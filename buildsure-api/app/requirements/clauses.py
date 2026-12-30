"""Splits a specification into its numbered clauses and keeps those that ask for something.

Works on the printed structure of a North American specification: SECTION, PART, 2.1 ARTICLE, A., 1., a.
Nothing is reworded: a clause is stored exactly as printed.
"""

import re
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass, field
from itertools import pairwise

from app.extraction.reader import PageContent, Word
from app.extraction.sheets import place
from app.takeoff.detect import TAG

SECTION = re.compile(
    r"^SECTION\s+(\d{2}\s?\d{2}\s?\d{2}(?:\.\d{1,2})?|\d{5})\b"
)  # "Section 23 05 48" in a sentence is a reference
PART = re.compile(r"^PART\s+(\d)\b", re.I)
ARTICLE = re.compile(r"^([1-3](?:\.\d{1,2}){1,4})\.?\s+([A-Z][^.;:]{2,110})$")
WRITER_NOTE = re.compile(r"^\*{20,}$")
LEVELS = [
    re.compile(r"^([A-Z]{1,2})[.)]\s+(\S.*)$"),
    re.compile(r"^(\d{1,2})[.)]\s+(\S.*)$"),
    re.compile(r"^([a-z]{1,2})[.)]\s+(\S.*)$"),
    re.compile(r"^(\d{1,2})\)\s+(\S.*)$"),
]
ASKS = re.compile(
    r"\b(shall|must|provide|furnish|submit|install|comply|conform|required?|minimum|maximum|at least|not less than|"
    r"no less than|not more than|not (?:to )?exceed|only|warrant\w*|tested|rated|listed)\b", re.I,
)  # fmt: skip
MEASURE = re.compile(r"\b\d+(?:[.,/]\d+)?\s*(?:-|\s)?(?:percent|%|cfm|inch(?:es)?|in\.|mil|gauge|ga\.?|psi|psig|"
                     r"°?F|dB|hp|volts?|V|Hz|phase|years?|months?|days?|lb|pcf|R-\d+|MERV|fpm|rpm)(?=\W|$)", re.I,
)  # fmt: skip

# The first topic that matches is used, so the narrow ones stand first.
TOPICS: list[tuple[str, str, re.Pattern]] = [
    (key, title, re.compile(pattern, re.I))
    for key, title, pattern in (
        ("LEAKAGE", "Casing and duct leakage", r"\bleak(?:age|s)?\b"),
        ("WARRANTY", "Warranty", r"\bwarrant(?:y|ies|ed)?\b|\bguarantee"),
        ("FILTERS", "Filters", r"\bfilters?\b|\bfiltration\b|\bMERV\b|\bHEPA\b"),
        ("INSULATION", "Insulation", r"\binsulat(?:ion|ed|e)\b"),
        ("REFRIGERANT", "Refrigerant", r"\brefrigerants?\b|\bR-\d{2,3}[A-Z]?\b"),
        ("EFFICIENCY", "Efficiency", r"\b(?:IEER|SEER2?|EER2?|COP|AFUE)\b|\befficienc(?:y|ies)\b"),
        ("NOISE", "Noise and vibration", r"\bvibration\b|\bsound\b|\bnoise\b|\bacoustic|\bisolators?\b"),
        (
            "CONTROLS",
            "Controls",
            r"\bcontrols?\b|\bcontrollers?\b|\bBAS\b|\bBACnet\b|\bsensors?\b|\bthermostats?\b|\bdampers?\b",
        ),
        (
            "ELECTRICAL",
            "Electrical",
            r"\bvolts?\b|\bvoltage\b|\bphase\b|\bdisconnect|\belectrical\b|\bVFDs?\b|\bwiring\b",
        ),
        ("FANS", "Fans and motors", r"\bfans?\b|\bmotors?\b|\bblowers?\b"),
        ("COILS", "Coils", r"\bcoils?\b"),
        ("TESTING", "Testing and balancing", r"\btest(?:s|ed|ing)?\b|\bbalanc|\bcommission|\bstart-?up\b"),
        (
            "SUBMITTALS",
            "Submittals and closeout",
            r"\bsubmit(?:tals?)?\b|\bshop drawings?\b|\boperation and maintenance\b|\bO&M\b",
        ),
        ("INSTALLATION", "Installation", r"\binstall|\bsupports?\b|\bhangers?\b|\bcurbs?\b"),
        (
            "MATERIALS",
            "Materials and construction",
            r"\bsteel\b|\baluminum\b|\bcasings?\b|\bcabinet\b|\bgalvanized\b|\bgauge\b",
        ),
    )
]
TOPIC_TITLES = {key: title for key, title, _ in TOPICS} | {"GENERAL": "General"}


@dataclass
class Clause:
    section: str
    path: str
    heading: str
    text: str
    page: int
    bbox: list[float] | None
    topic: str = "GENERAL"
    tags: list[str] = field(default_factory=list)


def topic_of(text: str, heading: str = "") -> str:
    """The heading says best what a clause is about, except for the two topics that hide under other headings."""
    keys = [key for key, _, pattern in TOPICS if pattern.search(text)]
    if hidden := next((k for k in keys if k in {"LEAKAGE", "WARRANTY"}), None):
        return hidden
    return next((key for key, _, pattern in TOPICS if pattern.search(heading)), keys[0] if keys else "GENERAL")


def _running(pages: list[tuple[int, list[tuple[str, list[Word]]]]]) -> set[str]:
    """Headers and footers: lines that return on most pages, apart from their numbers."""
    if len(pages) < 3:
        return set()
    seen = Counter(key for _, lines in pages for key in {_plain(text) for text, _ in lines[:3] + lines[-3:]})
    return {key for key, n in seen.items() if n >= max(3, len(pages) // 3)}


def _plain(text: str) -> str:
    return re.sub(r"\d+", "#", text).strip().upper()


def find_clauses(pages: Iterable[PageContent]) -> list[Clause]:
    """`pages` may hold lines without positions (scans); then the clause is known only to its page."""
    by_page = [(p, [(" ".join(w.text for w in line), line) for line in p.lines]) for p in pages]
    running = _running([(p.number, lines) for p, lines in by_page])
    new_paragraph = _paragraph_gap([lines for _, lines in by_page])
    reader = _Reader()
    for page, lines in by_page:
        for text, line in lines:
            if _plain(text) not in running or reader.new_section(text):
                reader.take(page, text.strip(), line, new_paragraph)
    reader.close()
    return reader.found


def _paragraph_gap(pages: list[list[tuple[str, list[Word]]]]) -> float:
    """The space between lines, in line heights, from which a new paragraph starts. It depends on the line spacing."""
    gaps = sorted(_gap(a, b) for lines in pages for (_, a), (_, b) in pairwise(lines) if _height(b) > 0)
    return max(1.1, 1.6 * gaps[len(gaps) // 2]) if gaps else 1.1


def _height(line: list[Word]) -> float:
    return max(w.box[3] - w.box[1] for w in line)


def _gap(above: list[Word], line: list[Word]) -> float:
    space = min(w.box[1] for w in line) - max(w.box[3] for w in above)
    return space / _height(line) if _height(line) > 0 else 0


class _Reader:
    """Follows the numbering line by line and closes a clause when the next one begins."""

    def __init__(self) -> None:
        self.found: list[Clause] = []
        self.section = self.article = self.heading = ""
        self.marks: list[tuple[int, str]] = []  # the style and the mark of each level, such as A, then 1
        self.asking = [False]  # for the article text, then each level: whether it introduces the items below it
        self.paragraph = 0
        self.clause: Clause | None = None
        self.depth = 0
        self.words: list[Word] = []
        self.page: PageContent | None = None
        self.in_note = False

    def new_section(self, text: str) -> bool:
        """Whether a page header names another section than the one being read."""
        match = SECTION.match(text)
        return bool(match) and _section(match[1]) != self.section

    def take(self, page: PageContent, text: str, line: list[Word], new_paragraph: float) -> None:
        if WRITER_NOTE.match(text):  # notes to the person who edits a master specification are no requirements
            self.close()
            self.in_note = not self.in_note
        elif self.in_note:
            return
        elif match := SECTION.match(text):
            self.close()
            self.section = _section(match[1])
            self._article("", "")
        elif PART.match(text):
            self.close()
            self._article("", "")
        elif match := ARTICLE.match(text):
            self.close()
            self._article(match[1], match[2].strip()[:200])
        elif self.article and (found := self._level(text)):
            self.close()
            self.depth, mark, body = found
            self.marks = [*self.marks[: self.depth], mark]
            self._open(page, line, f"{self.article} {'.'.join(m for _, m in self.marks)}", body)
        elif self.clause:
            gap = _gap(self.words, line) if self.page is page else 0
            if gap > (2.5 if self.depth >= 0 else new_paragraph) or gap < -20:
                # Further down stands a footer, a table or a new paragraph.
                again = self.depth < 0
                self.close()
                if again:
                    self._loose(page, text, line)
                return
            self.clause.text += f" {text}"
            if self.page is page:
                self.words += line
        elif self.article and not self.marks:
            self._loose(page, text, line)

    def _article(self, number: str, heading: str) -> None:
        self.article, self.heading, self.marks, self.asking, self.paragraph = number, heading, [], [False], 0

    def _loose(self, page: PageContent, text: str, line: list[Word]) -> None:
        """A paragraph without a letter of its own, directly under the article."""
        self.paragraph += 1
        self.depth = -1
        self._open(page, line, self.article + (f" ({self.paragraph})" if self.paragraph > 1 else ""), text)

    def _open(self, page: PageContent, line: list[Word], path: str, text: str) -> None:
        self.clause = Clause(self.section, path, self.heading, text, page.number, None)
        self.words, self.page = list(line), page

    def close(self) -> None:
        clause, self.clause = self.clause, None
        if not clause:
            return
        introduced = any(self.asking[: self.depth + 1])
        asks = bool(ASKS.search(clause.text))
        self.asking = [*self.asking[: self.depth + 1], asks and clause.text.endswith(":")]
        if not (asks or introduced or MEASURE.search(clause.text)):
            return
        if any(w.box[2] > w.box[0] for w in self.words):
            clause.bbox = place(self.page, self.words)
        submittals = "SUBMITTAL" in clause.heading.upper()
        clause.topic = "SUBMITTALS" if submittals else topic_of(clause.text, clause.heading)
        tags = (TAG.match(part) for part in clause.text.split())
        clause.tags = sorted({m[1] for m in tags if m and re.search(r"\d", m[1])})
        self.found.append(clause)

    def _level(self, text: str) -> tuple[int, tuple[int, str], str] | None:
        """How deep a marked paragraph is. The mark must follow the one before it, so "in. w.g." is not a mark."""
        for style, pattern in enumerate(LEVELS):
            if not (match := pattern.match(text)):
                continue
            place_of = _ordinal(match[1])
            for depth, (known, last) in enumerate(self.marks):
                if known == style and 0 < place_of - _ordinal(last) <= 3:
                    return depth, (style, match[1]), match[2]
            if place_of == 1 and all(known != style for known, _ in self.marks):
                return len(self.marks), (style, match[1]), match[2]
        return None


def _section(number: str) -> str:
    digits = re.sub(r"\s", "", number)
    return f"{digits[:2]} {digits[2:4]} {digits[4:]}" if len(digits) >= 6 else digits


def _ordinal(mark: str) -> int:
    """A = 1, Z = 26, AA = 27."""
    if mark.isdigit():
        return int(mark)
    return 26 * (len(mark) - 1) + ord(mark[0].upper()) - 64 if len(set(mark)) == 1 else 0
