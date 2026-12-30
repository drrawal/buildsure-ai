"""Exact unit handling. Conversions use Decimal and are never rounded silently."""

import re
from decimal import Decimal, InvalidOperation

D = Decimal

# unit -> (dimension, factor to that dimension's base unit)
UNITS: dict[str, tuple[str, Decimal]] = {
    "cfm": ("airflow", D(1)),
    "L/s": ("airflow", D("2.118880003")),
    "m3/h": ("airflow", D("0.5885777786")),
    "in.wg": ("pressure", D(1)),
    "Pa": ("pressure", D(1) / D("249.08891")),
    "MBH": ("capacity", D(1)),
    "Btu/h": ("capacity", D("0.001")),
    "ton": ("capacity", D(12)),
    "kW": ("capacity", D("3.412141633")),
    "lb": ("mass", D(1)),
    "kg": ("mass", D(1) / D("0.45359237")),
    "in": ("length", D(1)),
    "ft": ("length", D(12)),
    "mm": ("length", D(1) / D("25.4")),
    "V": ("voltage", D(1)),
    "A": ("current", D(1)),
    "Hz": ("frequency", D(1)),
    "F": ("temperature", D(1)),
}

# Order matters: longer and more specific patterns first.
_UNIT_PATTERNS: list[tuple[str, str]] = [
    ("cfm", r"(?<![A-Z])A?CFM\b"),
    ("L/s", r"\bL/S\b"),
    ("m3/h", r"\bM(?:3|³)/H(?:R)?\b"),
    ("in.wg", r"\bIN\.?\s*(?:OF\s*)?(?:W\.?\s*[GC]\.?|WATER|H2[O0])|[\"”]\s*W\.?\s*[GC]\b|\bIWG\b"),
    ("Btu/h", r"\bBTU\s*/?\s*H(?:R)?\b"),
    ("MBH", r"\bMBH\b"),
    ("ton", r"\bTONS?\b"),
    ("kW", r"\bKW\b"),
    ("Pa", r"\bPA\b"),
    ("lb", r"\bLBS?\b|\bPOUNDS\b"),
    ("kg", r"\bKG\b"),
    ("mm", r"\bMM\b"),
    ("Hz", r"\bHZ\b|\bHERTZ\b"),
    ("F", r"°\s*F\b|\bDEG\.?\s*F\b|\(F\)"),
    ("V", r"\bV(?:OLTS?|AC)?\b"),
    ("A", r"\bA(?:MPS?)?\b"),
    ("ft", r"\bFT\b|\bFEET\b"),
    ("in", r"\bIN(?:CH(?:ES)?)?\b|[\"”]"),
]

# Digits that belong to a word or a code (R-454B, RTU-1) are not numbers.
NUMBER = re.compile(r"(?<![\w.])(?<![A-Za-z]-)(?:\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?|\.\d+)")


def find_unit(text: str, dimension: str) -> str:
    upper = text.upper()
    for unit, pattern in _UNIT_PATTERNS:
        if UNITS[unit][0] == dimension and re.search(pattern, upper):
            return unit
    return ""


def numbers(text: str) -> list[str]:
    """Numbers as printed, without thousands separators."""
    return [m.group().replace(",", "") for m in NUMBER.finditer(text)]


def to_decimal(text: str) -> Decimal | None:
    try:
        value = Decimal(text.replace(",", "").strip())
    except InvalidOperation:
        return None
    return value if value.is_finite() else None


def to_base(value: Decimal, unit: str) -> Decimal | None:
    """Convert to the dimension's base unit; None when the unit is not known."""
    return value * UNITS[unit][1] if unit in UNITS else None


def show(value: Decimal) -> str:
    """Readable number. Marks the result as approximate if display precision hides digits."""
    shown = value.quantize(D("0.01")) if value != value.quantize(D("0.01")) else value
    text = f"{shown.normalize():,f}"
    return text if shown == value else f"≈{text}"
