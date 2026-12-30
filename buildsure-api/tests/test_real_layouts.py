"""Layouts met in real project files: stacked schedule headings, tags inside lines, and copied schedules."""

import io

import numpy as np
import pypdfium2 as pdfium
from reportlab.lib import colors
from reportlab.lib.pagesizes import TABLOID, landscape, letter
from reportlab.lib.utils import ImageReader as RlImage
from reportlab.pdfgen import canvas
from reportlab.platypus import Table, TableStyle

from app.compliance.queries import current_findings
from app.core import jobs
from app.core.db import SessionLocal
from app.extraction.parsers import Candidate
from app.extraction.reader import ImageReader
from tests.conftest import sign_in
from tests.test_extraction import extract, pick
from tests.test_workflow import upload

ROWS = [
    ["FAN-COIL UNIT SCHEDULE", *[""] * 9],
    ["NO.", "AREA SERVED", "NOMINAL CFM\n(NOTE 2)", "COOLING COIL (NOTE 3)", "", "", "", "HEATING COIL (NOTE 4)", "",
     "NOTES"],
    ["", "", "", "SENSIBLE MBH", "LATENT MBH", "CFM", "GPM", "MBH", "GPM", ""],
    ["FCU-1-01", "LOBBY", "800", "18", "4", "790", "3.5", "---", "---", ""],
    ["FCU-1-02", "CORRIDOR", "900 4.2", "19", "5", "880", "3.6", "10", "0.75", ""],
    ["UH-B-01", "STAIR", "270", "---", "---", "---", "---", "15", "1.5", ""],
]  # fmt: skip


def design_schedule(pages: list[list[str]] = ()) -> bytes:
    """One schedule sheet, followed by pages of plain lines."""
    out = io.BytesIO()
    sheet = canvas.Canvas(out, pagesize=landscape(TABLOID))
    table = Table(ROWS)
    table.setStyle(
        TableStyle(
            [
                ("GRID", (0, 0), (-1, -1), 0.7, colors.black),
                ("FONT", (0, 0), (-1, -1), "Helvetica", 9),
                ("SPAN", (0, 0), (-1, 0)),
                *[("SPAN", (c, 1), (c, 2)) for c in (0, 1, 2, 9)],
                ("SPAN", (3, 1), (6, 1)),
                ("SPAN", (7, 1), (8, 1)),
            ]
        )
    )
    table.wrapOn(sheet, 1100, 700)
    table.drawOn(sheet, 60, 400)
    sheet.showPage()
    write_pages(sheet, pages)
    return out.getvalue()


def write_pages(sheet: canvas.Canvas, pages: list[list[str]]) -> None:
    for lines in pages:
        sheet.setPageSize(letter)
        for index, line in enumerate(lines):
            sheet.drawString(60, 720 - 24 * index, line)
        sheet.showPage()
    sheet.save()


def product_pages(*pages: list[str]) -> bytes:
    out = io.BytesIO()
    write_pages(canvas.Canvas(out, pagesize=letter), list(pages))
    return out.getvalue()


FCU_1 = ["Selection results", "Project: Test Tag: FCU-1-01", "Airflow (CFM): 979", "Sensible Capacity (MBH): 17,424"]


def values(found: list[tuple[Candidate, object]], tag: str) -> dict:
    return {c.property: (c.value, c.unit, v.status) for c, v in found if c.tag == tag and c.property != "EQUIPMENT_TAG"}


def test_schedule_with_a_title_and_stacked_headings():
    _, found = extract(design_schedule(), "SCHEDULE")
    # The coil's own airflow, latent capacity and water flow are not the unit's airflow or cooling capacity.
    assert values(found, "FCU-1-01") == {
        "AIRFLOW": ("800", "cfm", "VERIFIED"),
        "COOLING_SENSIBLE": ("18", "MBH", "VERIFIED"),
    }
    assert values(found, "UH-B-01")["HEATING_CAPACITY"] == ("15", "MBH", "VERIFIED")
    # A value printed beside a revision mark must not be trusted, although both readings agree.
    [(_, check)] = pick(found, "AIRFLOW", "FCU-1-02")
    assert check.status == "UNVERIFIED" and "more than one number" in check.detail


def test_units_named_inside_a_line_or_in_a_page_title():
    data = product_pages(
        FCU_1,
        ["Submittal RBHO Series A FCU-1-02", "Weight (lb): 119"],
        ["Optional parts for FCU-1-01 & 6-02", "Weight (lb): 222"],
        ["MHCFC4W-12-1 Cassette Fan Coil", "Weight (lb): 333", "NOTES 3) COOLING COIL 3) SEE DETAIL"],
    )
    _, found = extract(data, "PRODUCT_DATA")
    assert values(found, "FCU-1-01")["AIRFLOW"] == ("979", "cfm", "VERIFIED")
    # Printed as MBH but clearly Btu/h: shown to the reviewer, never silently converted.
    assert values(found, "FCU-1-01")["COOLING_SENSIBLE"] == ("17424", "MBH", "DISAGREEMENT")
    assert values(found, "FCU-1-02") == {"WEIGHT": ("119", "lb", "VERIFIED")}
    assert values(found, None) == {"WEIGHT": ("333", "lb", "VERIFIED")}


def test_a_copied_schedule_is_never_compared_with_itself(world):
    admin = sign_in("admin@demo.buildsure.example")
    project = admin.ask("POST", "/projects", 201, json={"number": "COPY-1", "name": "Copy", "type": "OTHER"})["id"]
    required = upload(admin, project, "PRODUCT_DATA", design_schedule([["Contract excerpts for review"]]))
    offered = upload(admin, project, "PRODUCT_DATA", design_schedule([FCU_1]))
    jobs.run_until_idle()
    body = {
        "project_id": project, "number": "1", "title": "Fan coils", "spec_section": "", "manufacturer": "",
        "equipment_tags": [], "due_date": None, "priority": "NORMAL", "reviewer_id": None,
        "documents": [
            {"revision_id": required["latest"]["id"], "role": "SCHEDULE"},
            {"revision_id": offered["latest"]["id"], "role": "PRODUCT_DATA"},
        ],
    }  # fmt: skip
    submittal = admin.ask("POST", "/submittals", 201, json=body)["id"]
    admin.ask("POST", f"/submittals/{submittal}/submit")
    with SessionLocal() as db:
        found = {(f.equipment_tag, f.property, f.variant): f for f in current_findings(db, [submittal])}
    assert found[("FCU-1-01", "AIRFLOW", "")].submitted_value == "979 cfm"
    # Only the copy lists this unit, so the submittal does not contain it.
    assert found[("FCU-1-02", "AIRFLOW", "")].submitted_value == ""
    assert [f for f in found.values() if f.status == "PASS" and f.property != "EQUIPMENT_TAG"] == []
    # The unit heater belongs to another submittal: one visible question, not a silent omission.
    assert "UH-B-01" in found[(None, "EQUIPMENT_TAG", "left-out")].reason
    assert not any(tag == "UH-B-01" for tag, *_ in found)


def form(*lines: list[tuple[int, str]]) -> bytes:
    """A page of lines whose parts stand at given distances from the left."""
    out = io.BytesIO()
    sheet = canvas.Canvas(out, pagesize=letter)
    for index, line in enumerate(lines):
        for left, text in line:
            sheet.drawString(left, 720 - 24 * index, text)
    sheet.save()
    return out.getvalue()


def test_the_same_words_under_a_cooling_and_a_heating_coil():
    data = form(
        [(40, "Unit Tag: FCU-1-02")],
        [(40, "Weight (lb): 119"), (400, "MSCP: 15.00")],
        [(40, "Unit Voltage: 115/1/60 ECM 3 SPD")],
        [(40, "Chilled Water Coil"), (320, "Hot Water Coil")],
        [(50, "Total Capacity (MBH): 21.7"), (330, "Total Capacity (MBH): 27.1")],
        [(50, "Sensible Capacity (MBH): 18.1")],
        [(40, "5. Total operating weight 88 lb")],
    )
    _, found = extract(data, "PRODUCT_DATA")
    read = [(c.property, c.value, c.unit, v.status) for c, v in found if c.property != "EQUIPMENT_TAG"]
    assert read == [
        ("WEIGHT", "119", "lb", "VERIFIED"), ("MOCP", "15.00", "A", "VERIFIED"),
        ("VOLTAGE", "115", "V", "VERIFIED"), ("PHASE", "1", "", "VERIFIED"), ("FREQUENCY", "60", "Hz", "VERIFIED"),
        ("COOLING_TOTAL", "21.7", "MBH", "VERIFIED"), ("HEATING_CAPACITY", "27.1", "MBH", "VERIFIED"),
        ("COOLING_SENSIBLE", "18.1", "MBH", "VERIFIED"),
        # Under a coil this is the coil's weight, so a person must look.
        ("WEIGHT", "88", "lb", "UNVERIFIED"),
    ]  # fmt: skip


def test_numbered_forms_with_two_entries_in_a_line():
    data = form(
        [(40, "Unit Tag: AHU-0.3")],
        [(40, "300 Chilled Water Coil 1 (Main Cooling)")],
        [(40, "3. Fin Height 51.000 in"), (320, "9. Material Copper")],
        [(40, "1. Actual Airflow 21,000 ACFM"), (320, "10.Total Capacity 1,295.5 MBH")],
        [(40, "2. Standard Airflow 19,664 SCFM"), (320, "11.Sensible Capacity 758.9 MBH")],
        [(40, "301 Hot Water Coil 1 (Main Heating)")],
        [(40, "1. Actual Airflow 9,500 ACFM"), (320, "9. Sensible Capacity 568.8 MBH")],
        [(40, "700 Electrical")],
        [(40, "1. Volt/Phase/Hertz 460/3/60"), (320, "3. Provides power to Supply Fan")],
        [(40, "701 Lighting Circuit")],
        [(40, "1. Volt/Phase/Hertz 120/1/60"), (320, "2. MCA 0.0")],
    )
    _, found = extract(data, "PRODUCT_DATA")
    assert [(c.property, c.value, v.status) for c, v in found if c.property != "EQUIPMENT_TAG"] == [
        ("AIRFLOW", "21000", "VERIFIED"), ("COOLING_TOTAL", "1295.5", "VERIFIED"),
        ("COOLING_SENSIBLE", "758.9", "VERIFIED"), ("HEATING_CAPACITY", "568.8", "VERIFIED"),
        ("VOLTAGE", "460", "VERIFIED"), ("PHASE", "3", "VERIFIED"), ("FREQUENCY", "60", "VERIFIED"),
    ]  # fmt: skip


def test_celsius_is_never_read_as_fahrenheit_and_two_voltages_need_a_person():
    lines = ["Unit Tag: RTU-1", "Outdoor ambient: 40 °C", "Voltage: 208/230-1-50/60"]
    _, found = extract(product_pages(lines), "PRODUCT_DATA")
    assert values(found, "RTU-1") == {
        "VOLTAGE": ("208", "V", "UNVERIFIED"), "PHASE": ("1", "", "VERIFIED"), "FREQUENCY": ("60", "Hz", "VERIFIED"),
    }  # fmt: skip


def test_a_data_sheet_pasted_as_a_picture_is_read_but_never_trusted():
    sheet = pdfium.PdfDocument(product_pages(["Unit Tag   Qty   Model", "FCU-6-01   1   SBHD", "Weight (lb): 372"]))
    picture = sheet[0].render(scale=3).to_pil()
    out = io.BytesIO()
    page = canvas.Canvas(out, pagesize=letter)
    page.drawImage(RlImage(picture), 0, 0, width=letter[0], height=letter[1])
    page.drawString(60, 40, "Parking deck, fan coil units, sheet 5 of 8")
    page.save()
    pages, found = extract(out.getvalue(), "PRODUCT_DATA")
    assert pages[0].source == "TEXT_LAYER" and pages[0].pictures
    assert values(found, "FCU-6-01") == {"WEIGHT": ("372", "lb", "UNVERIFIED")}


def catalogue(models: list[list[str]]) -> bytes:
    out = io.BytesIO()
    sheet = canvas.Canvas(out, pagesize=letter)
    sheet.drawString(60, 740, "Wall mounted fan coil FCU-4-01")
    table = Table([["Model Number", "High Speed CFM", "MCA", "MOP"], *models])
    table.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 0.7, colors.black)]))
    table.wrapOn(sheet, 500, 500)
    table.drawOn(sheet, 60, 600)
    sheet.save()
    return out.getvalue()


def test_a_catalogue_table_is_used_only_when_it_lists_one_model():
    one = ["MHQWW-18", "480", ".76", "5"]
    _, found = extract(catalogue([one]), "PRODUCT_DATA")
    read = values(found, "FCU-4-01")
    assert (read["AIRFLOW"][:2], read["MOCP"][:2]) == (("480", "cfm"), ("5", "A"))
    _, found = extract(catalogue([one, ["MHQWW-24", "600", ".9", "5"]]), "PRODUCT_DATA")
    assert values(found, "FCU-4-01") == {}


def test_an_unreadable_cell_picture_does_not_fail_the_document(monkeypatch):
    reader = ImageReader()
    assert reader.read_line(np.zeros((3, 900, 3), dtype=np.uint8)) == ""

    def broken(*args, **kwargs):  # noqa: ANN002, ANN003
        raise RuntimeError("resize")

    monkeypatch.setattr(reader, "_run", broken)
    assert reader.read_line(np.zeros((30, 90, 3), dtype=np.uint8)) == ""
