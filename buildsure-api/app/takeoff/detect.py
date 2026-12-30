"""Finds equipment on plan sheets by the tags printed beside it.

A drawing set shows the same unit on several sheets: the overall plan, the enlarged plan, a diagram, a schedule.
Only plan sheets are counted, and a tag is one unit however often it is printed. No language or vision model is used,
so the same drawing always gives the same count. Units that are drawn without a tag are not found; a person adds them.
"""

import re
from collections.abc import Iterable
from dataclasses import dataclass, field

from app.extraction.geometry import BBox
from app.extraction.reader import PageContent, Word
from app.extraction.sheets import place

# The narrow, agreed set of classes for the first release: the prefix on the drawing, and what it stands for.
CLASSES: dict[str, tuple[str, tuple[str, ...]]] = {
    "AHU": ("Air handling unit", ("AHU", "MAU", "DOAS", "ERV")),
    "RTU": ("Rooftop unit", ("RTU",)),
    "FCU": ("Fan coil unit", ("FCU",)),
    "VAV": ("VAV or terminal unit", ("VAV", "TU", "FPB", "CAV")),
    "UH": ("Unit heater", ("UH", "CUH")),
    "FAN": ("Fan", ("EF", "SF", "RF", "TF")),
    "FILTER": ("Fan filter", ("FF", "FFU")),
    "SPLIT": ("Split system", ("DSS", "ACCU", "CU", "HP")),
    "PUMP": ("Pump", ("P", "HWP", "CHWP", "CWP", "SCHWP", "PCHWP")),
    "BOILER": ("Boiler", ("B", "BLR")),
    "CHILLER": ("Chiller", ("CH", "CHLR")),
    "TOWER": ("Cooling tower", ("CT",)),
    "HX": ("Heat exchanger", ("HX",)),
    "HUM": ("Humidifier", ("HUM",)),
    "CRAC": ("Computer room unit", ("CRAC", "CRAH")),
}
_CLASS_OF = {prefix: key for key, (_, prefixes) in CLASSES.items() for prefix in prefixes}
_PREFIX = "|".join(sorted(_CLASS_OF, key=len, reverse=True))
_PART = r"(?:[A-Z]{0,2}\d{1,3}(?:\.\d{1,2})?[A-Z]?|[A-Z]{1,3})"
TAG = re.compile(rf"^[(\[]?((?:{_PREFIX})-{_PART}(?:-{_PART}){{0,2}})[)\],.:;]?$")
_ALONE = re.compile(rf"^({_PREFIX})-?$")
_NUMBER = re.compile(r"^[A-Z]{0,2}\d{1,3}(?:[-.]\d{1,3}){0,2}[A-Z]?$")

SHEET_NUMBER = re.compile(r"^[A-Z]{1,3}-?\d{1,4}(?:\.\d{1,2})?[A-Z]?$")
NOT_PLAN = re.compile(
    r"\b(SCHEDULES?|DETAILS?|DIAGRAMS?|CONTROLS?|SECTIONS?|ELEVATIONS?|LEGENDS?|NOTES|SCHEMATICS?|REQUIREMENTS|RISERS?|SEQUENCES?)\b"
)
PLAN = re.compile(r"\bPLANS?\b")
ENLARGED = re.compile(r"\b(ENLARGED|PART(?:IAL)?)\b")
LEVEL = re.compile(
    r"\b(?:(?:LEVEL|FLOOR)\s+(?P<after>\d{1,3}|[A-Z]\d?)\b|(?P<nth>\d{1,3}(?:ST|ND|RD|TH)|FIRST|SECOND|THIRD|FOURTH)\s+FLOOR"
    r"|(?P<name>BASEMENT|ROOF|PENTHOUSE|MEZZANINE|GROUND|TUNNEL))\b"
)
ROOM_CODE = re.compile(r"^[A-Z]{1,3}-(?:[A-Z0-9]{1,2}-)?\d{3,4}[A-Z]?$")  # MH-B-1157
ROOM_NUMBER = re.compile(r"^\d{3,4}[A-Z]?$")  # 210, which may also be an airflow
ROOM_REACH = 170.0  # points: about 2.4 inches on the sheet


@dataclass(frozen=True)
class Sheet:
    number: str
    title: str
    kind: str  # PLAN | ENLARGED | OTHER | UNKNOWN
    level: str


@dataclass
class Spot:
    page: int
    sheet: Sheet
    bbox: list[float]
    room: str
    stacked: bool = False


@dataclass
class Unit:
    symbol_class: str
    tag: str
    spots: list[Spot] = field(default_factory=list)


def classes_with_prefix(tag: str) -> str | None:
    return _CLASS_OF.get(tag.split("-", 1)[0])


def _corner(page: PageContent) -> list[list[Word]]:
    """The title block: the lower right part of the sheet as displayed."""
    left, top = page.shown_width * 0.78, page.shown_height * 0.62
    lines = ([w for w in line if w.box[0] >= left and w.box[1] >= top] for line in page.lines)
    return [line for line in lines if line]


def describe(page: PageContent, fallback: str = "") -> Sheet:
    """`fallback` is the document's own number and title, for files that hold one sheet."""
    corner = _corner(page)
    numbers = [w for line in corner for w in line if SHEET_NUMBER.match(w.text)]
    # The sheet's own number is the largest one; smaller ones refer to other sheets.
    number = max(numbers, key=lambda w: (round(w.box[3] - w.box[1], 1), w.box[1])) if numbers else None
    title = ""
    if number:
        # The title stands above the number, in the same column of the title block.
        near = [
            line
            for line in corner
            if number.box[1] - 260 <= line[0].box[1] < number.box[1] and line[-1].box[2] > number.box[0] - 220
        ]
        title = " ".join(w.text for line in near for w in line if w.box[2] > number.box[0] - 220).upper()
    kind = _kind(title)
    if kind == "UNKNOWN":
        views = " ".join(" ".join(w.text for w in line).upper() for line in page.lines if _is_view_title(line))
        kind = _kind(views)
        title = title if LEVEL.search(title) else f"{title} {views}".strip()
    if kind == "UNKNOWN" and fallback:
        kind, title = _kind(fallback.upper()), f"{fallback.upper()} {title}".strip()
    return Sheet(number.text if number else "", title[:300], kind, _level(title))


def _is_view_title(line: list[Word]) -> bool:
    text = " ".join(w.text for w in line).upper()
    return bool(PLAN.search(text)) and len(text) < 90 and max(w.box[3] - w.box[1] for w in line) >= 8


def _kind(title: str) -> str:
    if PLAN.search(title):
        return "ENLARGED" if ENLARGED.search(title) else "PLAN"
    return "OTHER" if NOT_PLAN.search(title) else "UNKNOWN"


def _level(title: str) -> str:
    match = LEVEL.search(title)
    if not match:
        return ""
    if match["after"]:
        return f"Level {match['after']}"
    return f"{match['nth'].capitalize()} floor" if match["nth"] else match["name"].capitalize()


def _center(box: BBox) -> tuple[float, float]:
    return (box[0] + box[2]) / 2, (box[1] + box[3]) / 2


def _rooms(page: PageContent) -> list[tuple[float, float, str]]:
    words = [w for line in page.lines for w in line]
    coded = [w for w in words if ROOM_CODE.match(w.text)]
    if len(coded) < 3:
        # A plain number is a room only when the room's name stands right above it. Otherwise it may be an airflow.
        names = [w for w in words if w.text.isalpha() and w.text.isupper() and len(w.text) > 3]
        coded = [w for w in words if ROOM_NUMBER.match(w.text) and any(_above(n, w) for n in names)]
    return [(*_center(w.box), w.text) for w in coded]


def _above(name: Word, number: Word) -> bool:
    height = number.box[3] - number.box[1]
    return -0.3 * height <= number.box[1] - name.box[3] <= 0.8 * height and (
        abs(_center(name.box)[0] - _center(number.box)[0]) <= max(height, (name.box[2] - name.box[0]) / 2)
    )


def _room(words: list[tuple[float, float, str]], box: BBox) -> str:
    x, y = _center(box)
    near = min(((wx - x) ** 2 + (wy - y) ** 2, text) for wx, wy, text in words) if words else None
    return near[1] if near and near[0] <= ROOM_REACH**2 else ""


def _tags(page: PageContent) -> Iterable[tuple[str, list[Word]]]:
    words = [w for line in page.lines for w in line]
    for word in words:
        if match := TAG.match(word.text):
            if any(c.isdigit() for c in match[1]):
                yield match[1], [word]
        elif alone := _ALONE.match(word.text):
            # A tag in a bubble is often printed in two rows: VAV above 4-01.
            height, x = word.box[3] - word.box[1], _center(word.box)[0]
            for other in words:
                gap = other.box[1] - word.box[3]
                if (
                    -0.4 * height <= gap <= 1.2 * height
                    and abs(_center(other.box)[0] - x) <= height
                    and _NUMBER.match(other.text)
                ):
                    yield f"{alone[1]}-{other.text}", [word, other]
                    break


def find_units(pages: Iterable[PageContent], fallback: str = "") -> tuple[list[Unit], dict[int, Sheet], dict[str, int]]:
    """Units on the plan sheets, what each page is, and the tags listed on the other sheets with their page."""
    units: dict[str, Unit] = {}
    sheets: dict[int, Sheet] = {}
    listed: dict[str, int] = {}
    for page in pages:
        sheet = sheets[page.number] = describe(page, fallback)
        rooms = [] if sheet.kind == "OTHER" else _rooms(page)
        for tag, words in _tags(page):
            if sheet.kind == "OTHER":
                listed.setdefault(tag, page.number)
                continue
            spot = Spot(page.number, sheet, place(page, words), "", stacked=len(words) > 1)
            box = words[0].box
            spot.room = _room([r for r in rooms if r[2] != words[0].text], box)
            units.setdefault(tag, Unit(_CLASS_OF[tag.split("-", 1)[0]], tag)).spots.append(spot)
    order = {"PLAN": 0, "ENLARGED": 1, "UNKNOWN": 2}
    for unit in units.values():
        unit.spots.sort(key=lambda s: (order[s.sheet.kind], s.page))
    return sorted(units.values(), key=lambda u: (u.symbol_class, _natural(u.tag))), sheets, listed


def _natural(text: str) -> list:
    return [(0, int(p)) if p.isdigit() else (1, p) for p in re.split(r"(\d+)", text) if p]


def doubt(unit: Unit) -> str:
    """Why a person should look closely. Empty when nothing is odd."""
    first, reasons = unit.spots[0], []
    if first.sheet.kind == "UNKNOWN":
        reasons.append("The kind of sheet could not be read from its title.")
    same = sum(s.page == first.page for s in unit.spots)
    if same > 1:
        reasons.append(f"The tag is printed {same} times on this sheet. Check that it is one unit.")
    levels = {s.sheet.level for s in unit.spots if s.sheet.level}
    if len(levels) > 1:
        reasons.append(f"The tag is on plans of different levels: {', '.join(sorted(levels))}.")
    if first.stacked:
        reasons.append("The tag was joined from two rows of text.")
    return " ".join(reasons)
