"""Reads clash and issue files: BCF (buildingSMART) and the XML clash report of Navisworks."""

import io
import zipfile
from dataclasses import dataclass, field
from xml.etree.ElementTree import Element, ParseError

from defusedxml import DefusedXmlException
from defusedxml.ElementTree import fromstring

from app.core.errors import invalid

MAX_XML = 200 * 1024 * 1024
MAX_TOPICS = 20_000
MM = {"mm": 1.0, "cm": 10.0, "m": 1000.0, "km": 1e6, "in": 25.4, "ft": 304.8, "yd": 914.4, "ft-in": 304.8}


@dataclass
class Issue:
    external_id: str
    title: str
    description: str = ""
    location: str = ""
    distance_mm: float | None = None
    point: list[float] | None = None
    elements: list[dict] = field(default_factory=list)
    status: str = ""
    priority: str = "NORMAL"


def _name(e: Element) -> str:
    return e.tag.rsplit("}", 1)[-1].lower() if isinstance(e.tag, str) else ""


def _all(e: Element, name: str) -> list[Element]:
    return [x for x in e.iter() if _name(x) == name]


def _first(e: Element, name: str) -> Element | None:
    return next(iter(_all(e, name)), None)


def _text(e: Element, name: str) -> str:
    found = next((x for x in e if _name(x) == name), None)
    return " ".join((found.text or "").split()) if found is not None else ""


def _parse(data: bytes) -> Element:
    try:
        return fromstring(data, forbid_dtd=False)
    except (ParseError, DefusedXmlException, ValueError, LookupError):
        raise invalid("The file is damaged, or is not a clash report.") from None


def _number(text: str | None) -> float | None:
    try:
        value = float(text or "")
    except ValueError:
        return None
    return value if abs(value) < 1e12 else None  # also refuses NaN


def _point(e: Element | None, *names: str) -> list[float] | None:
    if e is None:
        return None
    values = [_number(e.get(n) if e.get(n) is not None else _text(e, n)) for n in names]
    return None if None in values else [round(v, 4) for v in values]


# --- BCF ------------------------------------------------------------------------------------------


def read_bcf(data: bytes) -> list[Issue]:
    try:
        archive = zipfile.ZipFile(io.BytesIO(data))
        files = {f.filename.replace("\\", "/"): f for f in archive.infolist()}
        if sum(f.file_size for f in files.values() if f.filename.lower().endswith((".bcf", ".bcfv"))) > MAX_XML:
            raise invalid("The BCF file is too large.")
        topics = [n for n in files if n.lower().endswith("markup.bcf")]
        if len(topics) > MAX_TOPICS:
            raise invalid("The BCF file holds too many issues.")
        return [_topic(archive, files, name) for name in sorted(topics)]
    except (zipfile.BadZipFile, NotImplementedError, RuntimeError, EOFError):  # RuntimeError: a password is needed
        raise invalid("The BCF file is damaged and cannot be opened.") from None


def _topic(archive: zipfile.ZipFile, files: dict, name: str) -> Issue:
    root = _parse(archive.read(files[name]))
    topic = _first(root, "topic")
    folder = name.rsplit("/", 1)[0] if "/" in name else ""
    guid = (topic.get("Guid") if topic is not None else None) or folder
    if topic is None or not guid:
        raise invalid("The BCF file holds an issue without an identifier.")
    notes = [t for c in _all(root, "comment") if (t := _text(c, "comment"))]
    issue = Issue(
        external_id=guid,
        title=_text(topic, "title") or "Untitled issue",
        status=topic.get("TopicStatus", ""),
        description="\n\n".join(filter(None, [_text(topic, "description"), *notes])),
        priority="HIGH" if _text(topic, "priority").lower() in {"high", "critical", "major", "urgent"} else "NORMAL",
    )
    seen = set()
    for path in sorted(n for n in files if folder and n.startswith(f"{folder}/") and n.lower().endswith(".bcfv")):
        view = _parse(archive.read(files[path]))
        # Only the selected parts are what the issue is about; "visible" and "coloured" parts are scenery.
        for part in (c for s in _all(view, "selection") for c in _all(s, "component")):
            ifc = part.get("IfcGuid") or ""
            own = _text(part, "authoringtoolid")
            if (ifc or own) and (ifc, own) not in seen:
                seen.add((ifc, own))
                issue.elements.append(
                    {"guid": ifc, "name": own, "system": "", "file": _text(part, "originatingsystem")}
                )
        issue.point = issue.point or _point(_first(view, "cameraviewpoint"), "x", "y", "z")
    return issue


# --- Navisworks -----------------------------------------------------------------------------------


def read_navisworks(data: bytes) -> list[Issue]:
    root = _parse(data)
    scale = MM.get((root.get("units") or "").lower())
    found = []
    for test in _all(root, "clashtest"):
        results = _first(test, "clashresults")
        for result in results if results is not None else []:
            if _name(result) not in {"clashresult", "clashgroup"}:
                continue
            inner = _all(result, "clashresult") if _name(result) == "clashgroup" else [result]
            distance = _number(result.get("distance"))
            guid = result.get("guid") or f"{test.get('name', '')}/{result.get('name', '')}"
            issue = Issue(
                external_id=guid[:120],
                title=f"{test.get('name', 'Clash')}: {result.get('name', 'clash')}",
                status=result.get("status") or _text(result, "resultstatus"),
                location=_text(result, "gridlocation"),
                distance_mm=round(distance * scale, 1) if distance is not None and scale else None,
                point=_point(_first(result, "pos3f"), "x", "y", "z"),
            )
            kind = _text(result, "description")
            many = f", {len(inner)} clashes in one group" if len(inner) > 1 else ""
            issue.description = (
                f"{f'{kind} clash' if kind else 'Clash'} found by the test {test.get('name', '')}{many}."
            )
            seen = set()
            for part in (o for r in inner for o in _all(r, "clashobject")):
                element = _element(part)
                key = (element["guid"], element["name"])
                if key not in seen:
                    seen.add(key)
                    issue.elements.append(element)
            issue.elements = issue.elements[:200]
            found.append(issue)
            if len(found) > MAX_TOPICS:
                raise invalid("The report holds too many clashes. Export one test at a time.")
    if not found and _first(root, "batchtest") is None:
        raise invalid("This XML file is not a Navisworks clash report.")
    return found


def _element(part: Element) -> dict:
    tags = {
        _text(t, "name").lower(): _text(t, "value") for t in [*_all(part, "smarttag"), *_all(part, "objectattribute")]
    }
    nodes = [" ".join((n.text or "").split()) for n in _all(part, "node")]
    guid = (
        next((v for k, v in tags.items() if "guid" in k and v), "")
        or tags.get("element id", "")
        or tags.get("item id", "")
    )
    name = tags.get("item name") or tags.get("name") or (nodes[-1] if nodes else "")
    return {
        "guid": guid[:120],
        "name": name[:300],
        "system": _text(part, "layer")[:200],
        "file": next((n for n in nodes if n.lower().endswith((".nwc", ".nwd", ".rvt", ".ifc", ".dwg"))), ""),
    }
