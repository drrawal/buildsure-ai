"""What the extractor looks for, and how a printed label maps to a property."""

import re
from dataclasses import dataclass, field
from decimal import Decimal


@dataclass(frozen=True)
class Property:
    key: str
    label: str
    dimension: str = ""  # see units.UNITS
    implicit_unit: str = ""  # used only when the property has one possible unit
    plausible: tuple[Decimal, Decimal] | None = None  # in base units
    correctable: bool = True


def _r(low: str, high: str) -> tuple[Decimal, Decimal]:
    return Decimal(low), Decimal(high)


PROPERTIES: dict[str, Property] = {
    p.key: p
    for p in [
        Property("AIRFLOW", "Supply airflow", "airflow", plausible=_r("100", "200000")),
        Property("ESP", "External static pressure", "pressure", plausible=_r("0", "10")),
        Property("COOLING_TOTAL", "Total cooling capacity", "capacity", plausible=_r("5", "5000")),
        Property("COOLING_SENSIBLE", "Sensible cooling capacity", "capacity", plausible=_r("5", "5000")),
        Property("HEATING_CAPACITY", "Heating capacity", "capacity", plausible=_r("5", "10000")),
        Property("EFFICIENCY", "Efficiency", plausible=_r("5", "40")),
        Property("VOLTAGE", "Voltage", "voltage", "V", _r("100", "15000")),
        Property("PHASE", "Phase", plausible=_r("1", "3")),
        Property("FREQUENCY", "Frequency", "frequency", "Hz", _r("50", "60")),
        Property("MCA", "Minimum circuit ampacity (MCA)", "current", "A", _r("1", "2000")),
        Property("MOCP", "Maximum overcurrent protection (MOCP)", "current", "A", _r("5", "2500")),
        Property("WEIGHT", "Operating weight", "mass", plausible=_r("50", "100000")),
        Property("LENGTH", "Length", "length", plausible=_r("10", "1200")),
        Property("WIDTH", "Width", "length", plausible=_r("10", "600")),
        Property("HEIGHT", "Height", "length", plausible=_r("10", "400")),
        Property("REFRIGERANT", "Refrigerant"),
        Property("AMBIENT", "Outdoor ambient temperature", "temperature", "F", _r("40", "135")),
        Property("ENTERING_AIR", "Entering air (dry bulb / wet bulb)", "temperature", "F"),
        Property("EQUIPMENT_TAG", "Equipment tag", correctable=False),
        Property("REQUIRED_DOCUMENT", "Required document"),
        Property("DOCUMENT_HEADING", "Document heading", correctable=False),
    ]
}


@dataclass(frozen=True)
class Label:
    keys: tuple[str, ...]  # several when one cell holds e.g. "460/3/60"
    conditions: dict = field(default_factory=dict)


_IGNORED = re.compile(
    r"OUTSIDE|OUTDOOR AIR\b|RETURN|EXHAUST|MIN\w*\.? O\.?A|LEAVING|LATENT|TOLERANCE|SHIPPING|CLEARANCE"
    r"|HEAT(?:ING)? (?:TYPE|FUEL|STAGES)"
    # Parts of a unit, and airflow converted to standard air, are not the unit's own size or airflow.
    r"|\b(?:FIN|STAND|CURB|CELL|TUBE)\b|BASE STRUCTURE|STANDARD AIR ?FLOW|\bSCFM\b|WATTS"
)
_METRICS = re.compile(r"\b(IEER|SEER2|SEER|EER2|EER)\b")
_RULES: list[tuple[str, tuple[str, ...]]] = [
    (r"\b(?:TAG|MARK)\b|\bUNIT (?:NO|ID|DESIGNATION)\b", ("EQUIPMENT_TAG",)),
    (r"EXTERNAL STATIC|\bE\.?S\.?P\b", ("ESP",)),
    (r"\bAMBIENT\b", ("AMBIENT",)),
    (r"ENTERING AIR|\bEAT\b", ("ENTERING_AIR",)),
    (r"\bMCA\s*/\s*(?:MSCP|MOCP|MOP)\b", ("MCA", "MOCP")),
    (r"\bV(?:OLT\w*)?\s*/\s*P(?:H\w*)?\s*/\s*(?:HZ|HERTZ|FREQ)|POWER SUPPLY", ("VOLTAGE", "PHASE", "FREQUENCY")),
    (r"\bL\s*X\s*W\s*X\s*H\b", ("LENGTH", "WIDTH", "HEIGHT")),
    (r"\bMCA\b|MINIMUM CIRCUIT", ("MCA",)),
    (r"\bMOCP\b|\bMOP\b|\bMSCP\b|MAXIMUM OVERCURRENT", ("MOCP",)),
    (r"\bSENS\w*\b", ("COOLING_SENSIBLE",)),
    (r"\bCOOL(?:ING)?\b", ("COOLING_TOTAL",)),
    (r"\bHEAT\w*\b", ("HEATING_CAPACITY",)),
    (r"\bVOLT\w*\b", ("VOLTAGE",)),
    (r"\bPHASE\b|^PH$", ("PHASE",)),
    (r"\bFREQUENCY\b|\bHERTZ\b|^HZ$", ("FREQUENCY",)),
    (r"\bWEIGHT\b|\bWT\b", ("WEIGHT",)),
    (r"\bLENGTH\b", ("LENGTH",)),
    (r"\bWIDTH\b", ("WIDTH",)),
    (r"\bHEIGHT\b", ("HEIGHT",)),
    (r"\bREFRIGERANT\b", ("REFRIGERANT",)),
    (r"\bAIR\s?FLOW\b|\bSUPPLY AIR\b|\bCFM\b", ("AIRFLOW",)),
]


def match_label(text: str) -> Label | None:
    label = " ".join(text.upper().split())
    if not label or _IGNORED.search(label):
        return None
    if metric := _METRICS.search(label):
        return Label(("EFFICIENCY",), {"metric": metric.group(1)})
    for pattern, keys in _RULES:
        if re.search(pattern, label):
            if keys == ("HEATING_CAPACITY",):
                basis = next((b for b in ("OUTPUT", "INPUT") if b in label), "UNSTATED")
                return Label(keys, {"basis": basis})
            return Label(keys)
    return None


def normalize_tag(tag: str) -> str:
    """RTU-01, RTU 1 and rtu1 all become RTU1, for suggesting (not confirming) matches."""
    match = re.fullmatch(r"([A-Z]+)[- _]*(\d+(?:[-.]\d+)*)[- _]*([A-Z]?)", tag.upper().strip())
    if not match:
        return re.sub(r"[^A-Z0-9]", "", tag.upper())
    # The parts stay separate: WH-1-1 is not WH-11, and AHU-0.3 is not AHU-3.
    numbers = ".".join(str(int(n)) for n in re.split(r"[-.]", match[2]))
    return f"{match[1]}{numbers}{match[3]}"
