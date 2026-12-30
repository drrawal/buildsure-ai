"""Turns page words and tables into candidate values. Deterministic: no model is involved."""

import re
from dataclasses import dataclass, field
from statistics import median

from app.extraction.geometry import BBox, union
from app.extraction.properties import PROPERTIES, Label, match_label
from app.extraction.reader import Cell, PageContent, Word
from app.extraction.units import find_unit, numbers

# Also tags with parts, such as AHU-0.3, WH-1-1 and UH-B-01.
_TAG = r"[A-Z]{2,5}(?:-[A-Z]{1,2}(?=-))?[- ]?\d{1,4}(?:[-.]\d{1,3}){0,2}[A-Z]?"
TAG = re.compile(rf"\b({_TAG})\b")
TAG_LINE = re.compile(rf"^(?:UNIT|EQUIPMENT)?\s*(?:TAG|MARK)S?\s*[:#]?\s*({_TAG})\b", re.I)
TAG_INLINE = re.compile(rf"\b(?:UNIT|EQUIPMENT)?\s*TAG\s*:\s*({_TAG})(?!\S)", re.I)
# A page title that ends with a unit. Only common equipment names, because model numbers look like tags too.
TITLE_TAG = re.compile(
    r"\b((?:RTU|AHU|FCU|BCU|MAU|DOAS|ERV|HRV|VAV|FPB|CUH|UH|ACCU|CRAC|WSHP|HP|DSS|EF|SF|RF|CH)"
    r"(?:-[A-Z]{1,2}(?=-))?[- ]?\d{1,4}(?:[-.]\d{1,3}){0,2}[A-Z]?)\b"
)
TITLE_LINES = 5
STACKED_TAG_HEADER = re.compile(r"^(?:NO\.?|TAG|MARK|UNIT|(?:UNIT|EQUIPMENT|TAG) (?:NO\.?|TAG|MARK))$")
MODEL_HEADER = re.compile(r"^MODEL(?: (?:NUMBER|NO\.?))?$")
NOTE = re.compile(r"\(\s*NOTES?\b[^)]*\)")
ENUMERATION = re.compile(r"^\d{1,2}[.)](?:\s|$)")  # "3)" or "13. TYPE:" is a numbered note, not a value
REFRIGERANT = re.compile(r"\bR-?\s?(\d{2,4}[A-Z]{0,2})\b")
VALUE_START = re.compile(r"^[~≥≤(]?\.?\d|^R-?\d{2,4}[A-Z]?\b")
NEXT_ITEM = re.compile(r"^\d{1,2}[.)](?:[A-Za-z(].*)?$")  # "10.Total" starts the next entry of a numbered form
CELSIUS = re.compile(r"\d\s*°\s*C\b", re.I)
# "115/1/60", "460-3-60" or "208/230-1-50/60"
POWER = re.compile(r"^(\d{3})(/\d{3})?\s*V?\s*[/-]\s*([13])\s*(?:PH)?\s*[/-]\s*(50/60|[56]0)\b", re.I)
TAG_HEADER = re.compile(r"^(?:UNIT|EQUIPMENT)\s+(?:TAG|MARK)\b", re.I)
OPENING_AIRFLOW = re.compile(r"\bMAX\w*\.?\s+CFM\b", re.I)  # the size of a damper or opening
# Headings that say which part of a unit the lines below them describe.
SECTIONS = [
    ("COOLING", re.compile(r"^(?:[\d.]+\s+)?(?:CHILLED WATER|COOLING|DX) (?:COIL|DATA)\b", re.I)),
    ("HEATING", re.compile(r"^(?:[\d.]+\s+)?(?:(?:HOT WATER|HEATING|STEAM) (?:COIL|DATA)|ELECTRIC HEAT)\b", re.I)),
    ("LIGHTING", re.compile(r"^(?:[\d.]+\s+)?LIGHTING CIRCUIT\b", re.I)),
    ("", re.compile(
        r"^(?:[\d.]+\s+)?(?:GENERAL|FANS?|MOTORS?|ELECTRICAL|PHYSICAL|UNIT|OUTPUT|SOUND)"
        r"(?: (?:DATA|INFORMATION|PERFORMANCE))?$", re.I)),
]  # fmt: skip
PART_OF_UNIT = {"WEIGHT", "LENGTH", "WIDTH", "HEIGHT"}
TEMPERATURE_PAIR = re.compile(r"(\d+(?:\.\d+)?)\D{0,8}/\s*(\d+(?:\.\d+)?)")


@dataclass
class Candidate:
    property: str
    value: str
    raw: str
    box: BBox  # as displayed
    page: int
    tag: str | None = None
    unit: str = ""
    conditions: dict = field(default_factory=dict)
    unit_cell: Cell | None = None  # header that supplied the unit, when it is not beside the value
    doubt: str = ""  # why this reading cannot be trusted, even when a second reading agrees


def _values(label: Label, raw: str, unit_text: str) -> list[tuple[str, str, str, dict, str]]:
    """Read (property, value, unit, conditions, doubt) from the text beside or below a label."""
    if label.keys == ("REFRIGERANT",):
        found = REFRIGERANT.search(raw.upper())
        return [("REFRIGERANT", f"R-{found.group(1)}", "", {}, "")] if found else []
    if label.keys == ("ENTERING_AIR",):
        pair = TEMPERATURE_PAIR.search(raw)
        return [("ENTERING_AIR", f"{pair.group(1)}/{pair.group(2)}", "F", {}, "")] if pair else []
    if "VOLTAGE" in label.keys and (power := POWER.match(raw)):
        volts, second, phase, hertz = power.groups()
        two = "The data sheet names two voltages. Check which one this unit gets." if second else ""
        return [
            ("VOLTAGE", volts, "V", {}, two),
            ("PHASE", phase, "", {}, ""),
            ("FREQUENCY", hertz[-2:], "Hz", {}, ""),
        ]

    found = numbers(raw)
    if len(found) < len(label.keys):
        return []
    if PROPERTIES[label.keys[0]].dimension == "temperature" and CELSIUS.search(raw):
        return []  # only Fahrenheit is supported, and 40 °C must never be read as 40 °F
    results = []
    for key, value in zip(label.keys, found, strict=False):
        prop = PROPERTIES[key]
        unit = ""
        if prop.dimension:
            unit = find_unit(raw, prop.dimension) or find_unit(unit_text, prop.dimension) or prop.implicit_unit
        conditions = dict(label.conditions)
        if key == "AIRFLOW" and "@" in raw:
            rated_at = raw.split("@", 1)[1]
            pressure, at = find_unit(rated_at, "pressure"), numbers(rated_at)
            if pressure and at:
                conditions |= {"esp": at[0], "esp_unit": pressure}
        results.append((key, value, unit, conditions, ""))
    return results


# --- Tables with one row per unit -----------------------------------------------------------------


def holds_design_schedule(page: PageContent) -> bool:
    """The engineer's own kind of schedule: a title, stacked headings and one row for each unit."""
    return any(_parse_stacked(table, page.number) for table in page.tables)


def parse_tables(page: PageContent, tag_on_page: str | None = None) -> list[Candidate]:
    """`tag_on_page` is the one unit the page names, for product tables that list only a model."""
    found: list[Candidate] = []
    for table in page.tables:
        header_index = next(
            (
                i
                for i, row in enumerate(table[:4])
                if any((m := match_label(c.text)) and m.keys == ("EQUIPMENT_TAG",) for c in row)
                and sum(match_label(c.text) is not None for c in row) >= 3
            ),
            None,
        )
        if header_index is None:
            found += _parse_stacked(table, page.number) or _parse_model(table, page.number, tag_on_page)
            continue
        header = table[header_index]
        labels = [match_label(c.text) for c in header]
        tag_column = next(i for i, m in enumerate(labels) if m and m.keys == ("EQUIPMENT_TAG",))
        for row in table[header_index + 1 :]:
            tag_match = TAG.search(row[tag_column].text.upper()) if tag_column < len(row) else None
            if not tag_match:
                continue
            tag = tag_match.group(1)
            found.append(Candidate("EQUIPMENT_TAG", tag, row[tag_column].text, row[tag_column].box, page.number, tag))
            for label, head, cell in zip(labels, header, row, strict=False):
                if label is None or not cell.text or label.keys == ("EQUIPMENT_TAG",):
                    continue
                for key, value, unit, conditions, doubt in _values(label, cell.text, head.text):
                    from_header = bool(unit) and not find_unit(cell.text, PROPERTIES[key].dimension)
                    explicit = bool(find_unit(head.text, PROPERTIES[key].dimension)) if unit else False
                    found.append(
                        Candidate(
                            key, value, cell.text, cell.box, page.number, tag, unit, conditions,
                            unit_cell=head if from_header and explicit else None, doubt=doubt,
                        )
                    )  # fmt: skip
    return found


def _stacked_header(table: list[list[Cell]]) -> tuple[int, int, int] | None:
    """(first header row, first unit row, tag column) of a schedule whose headings take several rows."""
    for index, row in enumerate(table[:4]):
        for column, cell in enumerate(row):
            if not STACKED_TAG_HEADER.match(" ".join(cell.text.upper().split())):
                continue
            for first in range(index + 1, min(index + 9, len(table))):
                if column < len(table[first]) and TAG.search(table[first][column].text.upper()):
                    return index, first, column
    return None


def _headings(rows: list[list[Cell]], column: int) -> list[Cell]:
    """The headings above one column, from the widest group to the column's own."""
    parts = []
    for index, row in enumerate(rows):
        own_below = any(column < len(r) and r[column].text for r in rows[index + 1 :])
        at = column
        # A merged heading covers the columns to its right that have their own heading underneath.
        while own_below and at > 0 and at < len(row) and not row[at].text and row[at].merged:
            at -= 1
        if at < len(row) and row[at].text:
            parts.append(row[at])
    return parts


def _stacked_label(parts: list[Cell]) -> tuple[Label, str] | None:
    """What a stacked column holds. Anything not certain is left out, never guessed."""
    texts = [" ".join(NOTE.sub(" ", p.text.upper()).split()) for p in parts]
    text = " ".join(texts)
    label = match_label(text)
    if label is None or len(label.keys) != 1:
        return None
    dimension = PROPERTIES[label.keys[0]].dimension
    if "CFM" in texts[-1]:
        # The airflow through a coil or at one stage of control is not the unit's supply airflow.
        if re.search(r"COIL|DEMAND|OUTSIDE|\bOA\b|MINIMUM|TRANSFER", text):
            return None
        return Label(("AIRFLOW",)), "cfm"
    unit = find_unit(text, dimension) if dimension else ""
    # "COOLING COIL GPM" mentions cooling, but holds no capacity.
    if label.keys[0] not in {"COOLING_TOTAL", "COOLING_SENSIBLE", "HEATING_CAPACITY", "ESP", "WEIGHT", "MCA", "MOCP"}:
        return None
    return (label, unit) if unit or PROPERTIES[label.keys[0]].implicit_unit else None


def _parse_stacked(table: list[list[Cell]], page: int) -> list[Candidate]:
    where = _stacked_header(table)
    if where is None:
        return []
    top, first, tag_column = where
    columns = _stacked_columns(table, top, first, tag_column)
    if not columns:
        return []
    found: list[Candidate] = []
    for row in table[first:]:
        match = TAG.search(row[tag_column].text.upper()) if tag_column < len(row) else None
        if not match:
            continue
        tag, cell = match.group(1), row[tag_column]
        found.append(Candidate("EQUIPMENT_TAG", tag, cell.text, cell.box, page, tag))
        found += _stacked_row(row, columns, page, tag)
    return found


def _stacked_columns(table: list[list[Cell]], top: int, first: int, name_column: int) -> dict:
    columns = {}
    for column in range(max(len(r) for r in table)):
        parts = _headings(table[top:first], column) if column != name_column else []
        if parts and (known := _stacked_label(parts)):
            columns[column] = (*known, parts)
    return columns


def _stacked_row(row: list[Cell], columns: dict, page: int, tag: str) -> list[Candidate]:
    found = []
    for column, (label, unit, parts) in columns.items():
        if column >= len(row) or not (read := numbers(row[column].text)):
            continue
        key, cell = label.keys[0], row[column]
        source = next((p for p in reversed(parts) if find_unit(p.text, PROPERTIES[key].dimension) == unit), None)
        found.append(
            Candidate(
                key, read[0], cell.text, cell.box, page, tag, unit or PROPERTIES[key].implicit_unit,
                dict(label.conditions), unit_cell=source,
                doubt="" if len(read) == 1 else
                "This cell holds more than one number, such as a value and a revision mark. Check the source.",
            )
        )  # fmt: skip
    return found


def _parse_model(table: list[list[Cell]], page: int, tag: str | None) -> list[Candidate]:
    """A catalogue table with one model, on a page that names one unit. With several models a person must choose."""
    if not tag:
        return []
    for top, row in enumerate(table[:4]):
        for column, cell in enumerate(row):
            if not MODEL_HEADER.match(" ".join(cell.text.upper().split())):
                continue
            models = [
                i for i, r in enumerate(table)
                if i > top and column < len(r) and re.search(r"[A-Z].*\d", r[column].text.upper())
            ]  # fmt: skip
            if len(models) != 1:
                return []
            return _stacked_row(table[models[0]], _stacked_columns(table, top, models[0], column), page, tag)
    return []


def _table_boxes(page: PageContent) -> list[BBox]:
    """Areas already read as schedule tables, so their rows are not read again as text lines."""
    boxes = []
    for table in page.tables:
        cells = [c for row in table for c in row if c.text]
        if cells and _parse_stacked(table, page.number):
            boxes.append(union([c.box for c in cells]))
            continue
        if any((m := match_label(c.text)) and m.keys == ("EQUIPMENT_TAG",) for c in cells) and any(
            sum(match_label(c.text) is not None for c in row) >= 3 for row in table[:4]
        ):
            boxes.append(union([c.box for c in cells]))
    return boxes


# --- "Label  value" lines -------------------------------------------------------------------------


def _segments(line: list[Word]) -> list[tuple[list[Word], list[Word]]]:
    """Split a line into (label words, value words), allowing for two columns side by side."""
    segments: list[tuple[list[Word], list[Word]]] = []
    label: list[Word] = []
    value: list[Word] = []
    for word in line:
        if not value:
            (value if label and VALUE_START.match(word.text) else label).append(word)
            continue
        gap = word.box[0] - value[-1].box[2]
        # A label ending in a colon always starts anew: "Plenum 3 - Supply opening ESP: 4.00".
        named = word.text.endswith(":") and match_label(word.text)
        if named or (gap > 25 and word.text[0].isalpha()) or (gap > 6 and NEXT_ITEM.match(word.text)):
            segments.append((label, value))
            label, value = [word], []
        else:
            value.append(word)
    if value:
        segments.append((label, value))
    return segments


def _find_sections(line: list[Word]) -> list[tuple[float, str]]:
    """(left edge, part of the unit) for each heading in a line. Two parts can stand side by side."""
    groups: list[list[Word]] = []
    for word in line:
        if groups and word.box[0] - groups[-1][-1].box[2] <= 25:
            groups[-1].append(word)
        else:
            groups.append([word])
    found = []
    for group in groups:
        text = " ".join(w.text for w in group)
        kind = next((name for name, pattern in SECTIONS if pattern.match(text)), None)
        if kind is not None:
            found.append((group[0].box[0], kind))
    return found


def _section_at(sections: list[list[tuple[float, str]]], left: float) -> str:
    """The latest heading above that starts left of this label, or else one centred over its column."""
    for line in reversed(sections):
        if before := [s for s in line if s[0] <= left + 20]:
            return max(before)[1]
        if near := [s for s in line if s[0] - left < 200]:
            return min(near)[1]
    return ""


def _label_in(section: str, text: str) -> Label | None:
    """The same words mean different things under a cooling coil, a heating coil or a lighting circuit."""
    plain = " ".join(text.upper().split())
    if section == "LIGHTING":
        return None
    if section in {"COOLING", "HEATING"} and re.search(r"\b(?:TOTAL|SENSIBLE) CAPACITY\b", plain):
        if section == "HEATING":
            return Label(("HEATING_CAPACITY",), {"basis": "UNSTATED"})
        return Label(("COOLING_TOTAL",) if "TOTAL" in plain else ("COOLING_SENSIBLE",))
    if section == "HEATING" and plain.strip(" :") == "KW":
        return Label(("HEATING_CAPACITY",), {"basis": "UNSTATED"})
    label = match_label(text)
    # Air through the heating coil can be less than the unit's supply airflow.
    return None if label and section == "HEATING" and label.keys == ("AIRFLOW",) else label


def _title_tag(page: PageContent) -> tuple[str | None, list[Word]] | None:
    """The unit named in a page's title. A title for several units ends the previous unit without naming a new one."""
    for line in page.lines[:TITLE_LINES]:
        text = " ".join(w.text for w in line).upper()
        if TAG_INLINE.search(text) or TAG_LINE.match(text):
            return None
        tags = list(dict.fromkeys(TITLE_TAG.findall(text)))
        if not tags:
            continue
        if len(tags) == 1 and text.endswith(tags[0]):
            return tags[0], [w for w in line if tags[0] in w.text.upper()]
        if len(tags) > 1 or "&" in text:
            return None, []
    return None


def _tag_under_header(lines: list[list[Word]], index: int) -> Word | None:
    """The unit in a one-row form: "Unit Tag  Qty  Model" with "FCU-6-01  1  SBHD" underneath."""
    if not TAG_HEADER.match(" ".join(w.text for w in lines[index])) or index + 1 >= len(lines):
        return None
    below = [lines[i][0] for i in (index + 1, index + 2) if i < len(lines)]
    tags = [w for w in below if re.fullmatch(_TAG, w.text.upper())]
    return tags[0] if len(tags) == 1 and tags[0] is below[0] else None


def parse_lines(page: PageContent, tag: str | None) -> tuple[list[Candidate], str | None]:
    """`tag` carries over from the previous page until another "Unit tag:" line or a page title names a unit."""
    found: list[Candidate] = []
    skip = _table_boxes(page)
    sizes = [w.size for line in page.lines for w in line]
    body_size = median(sizes) if sizes else 0

    title = _title_tag(page)
    # Pages that name their own unit do so one by one, so the name must not reach the next page.
    this_page_only = title is not None
    if title:
        tag, words = title
        if tag and words:
            found.append(
                Candidate("EQUIPMENT_TAG", tag, " ".join(w.text for w in words), union([w.box for w in words]),
                          page.number, tag)
            )  # fmt: skip

    sections: list[list[tuple[float, str]]] = []
    for index, line in enumerate(page.lines):
        box = union([w.box for w in line])
        if any(box[1] >= t[1] - 1 and box[3] <= t[3] + 1 for t in skip):
            continue
        text = " ".join(w.text for w in line)
        if tag_line := TAG_LINE.match(text):
            tag, this_page_only = tag_line.group(1).upper(), False
            words = [w for w in line if w.text.upper().strip(":") not in {"UNIT", "EQUIPMENT", "TAG", "MARK"}]
            shown = words or line
            found.append(
                Candidate(
                    "EQUIPMENT_TAG", tag, " ".join(w.text for w in shown), union([w.box for w in shown]),
                    page.number, tag,
                )
            )  # fmt: skip
            continue
        if inline := TAG_INLINE.search(text):
            tag, this_page_only = inline.group(1).upper(), True
            shown = [w for w in line if tag in w.text.upper()] or line
            found.append(
                Candidate("EQUIPMENT_TAG", tag, " ".join(w.text for w in shown), union([w.box for w in shown]),
                          page.number, tag)
            )  # fmt: skip
            continue
        if row := _tag_under_header(page.lines, index):
            tag, this_page_only = row.text.upper(), True
            found.append(Candidate("EQUIPMENT_TAG", tag, row.text, row.box, page.number, tag))
            continue
        if headings := _find_sections(line):
            sections.append(headings)
        if line[0].size > body_size * 1.25 and not any(ch.isdigit() for ch in text):
            found.append(Candidate("DOCUMENT_HEADING", text, text, box, page.number))
            continue
        for label_words, value_words in _segments(line):
            if len(label_words) > 7:  # prose, not a data label
                continue
            label_text = " ".join(w.text for w in label_words)
            section = _section_at(sections, label_words[0].box[0])
            label = _label_in(section, label_text)
            if label is None or label.keys == ("EQUIPMENT_TAG",) or OPENING_AIRFLOW.search(label_text):
                continue
            raw = " ".join(w.text for w in value_words)
            if ENUMERATION.match(raw) or NEXT_ITEM.match(value_words[0].text):
                continue
            for key, value, unit, conditions, doubt in _values(label, raw, label_text):
                if section and key == "HEATING_CAPACITY" and not float(value):
                    continue  # "0" under a heating coil means that there is none
                if section and key in PART_OF_UNIT:
                    doubt = "This may be the coil's own size or weight, not the whole unit's. Check the source."
                dimension = PROPERTIES[key].dimension
                beside_label = bool(unit) and not find_unit(raw, dimension) and bool(find_unit(label_text, dimension))
                found.append(
                    Candidate(
                        key, value, raw, union([w.box for w in value_words]), page.number, tag, unit, conditions,
                        unit_cell=Cell(label_text, union([w.box for w in label_words])) if beside_label else None,
                        doubt=doubt,
                    )
                )  # fmt: skip
    return found, None if this_page_only else tag


# --- Specifications -------------------------------------------------------------------------------

SPEC_EFFICIENCY = re.compile(r"\b(IEER|SEER2|SEER|EER2|EER)\b\D{0,60}?(\d+(?:\.\d+)?)")
SPEC_VOLTAGE = re.compile(r"\b(\d{3})[- ]?V(?:OLTS?)?\b")
SPEC_PHASE = re.compile(r"\b([13])[- ]?PH(?:ASE)?\b")
SPEC_FREQUENCY = re.compile(r"\b([56]0)[- ]?H(?:Z|ERTZ)\b")
SUBMIT_LIST = re.compile(r"\bSUBMIT THE FOLLOWING\b", re.I)
LIST_ITEM = re.compile(r"^(?:\d{1,2}|[a-z])[.)]\s+(.+?)\.?$")


def _region(line: list[Word], start: int, end: int) -> tuple[str, BBox]:
    """Words covering characters start..end of the joined line."""
    chosen, position = [], 0
    for word in line:
        if position < end and position + len(word.text) > start:
            chosen.append(word)
        position += len(word.text) + 1
    return " ".join(w.text for w in chosen), union([w.box for w in chosen])


def parse_specification(page: PageContent, in_list: bool) -> tuple[list[Candidate], bool]:
    found: list[Candidate] = []

    def add(key: str, value: str, line: list[Word], span: tuple[int, int], unit: str = "", **conditions) -> None:
        raw, box = _region(line, *span)
        found.append(Candidate(key, value, raw, box, page.number, None, unit, conditions))

    for line in page.lines:
        text = " ".join(w.text for w in line)
        upper = text.upper()
        if in_list:
            if item := LIST_ITEM.match(text):
                add("REQUIRED_DOCUMENT", item.group(1), line, item.span(1))
                continue
            in_list = False
        if SUBMIT_LIST.search(text):
            in_list = True
            continue
        if m := SPEC_EFFICIENCY.search(upper):
            add("EFFICIENCY", m.group(2), line, m.span(2), metric=m.group(1))
        if "REFRIGERANT" in upper and (m := REFRIGERANT.search(upper)):
            add("REFRIGERANT", f"R-{m.group(1)}", line, m.span())
        voltage = SPEC_VOLTAGE.search(upper)
        if voltage and (phase := SPEC_PHASE.search(upper)):
            add("VOLTAGE", voltage.group(1), line, voltage.span(), "V")
            add("PHASE", phase.group(1), line, phase.span())
            if hz := SPEC_FREQUENCY.search(upper):
                add("FREQUENCY", hz.group(1), line, hz.span(), "Hz")
    return found, in_list
