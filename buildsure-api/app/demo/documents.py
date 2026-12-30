# ruff: noqa: E501
"""Synthetic PDFs for the demo workspace and the tests. No real project or manufacturer is represented."""

import io

from reportlab.lib import colors
from reportlab.lib.pagesizes import TABLOID, landscape, letter
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import inch
from reportlab.pdfgen import canvas
from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

NAVY = colors.HexColor("#14243A")
BODY = ParagraphStyle("body", fontName="Helvetica", fontSize=9.5, leading=14)
HEAD = ParagraphStyle("head", fontName="Helvetica-Bold", fontSize=15, leading=20, textColor=NAVY, spaceAfter=8)
SMALL = ParagraphStyle("small", parent=BODY, fontSize=8, textColor=colors.HexColor("#475569"))

SCHEDULE_HEADER = [
    "UNIT\nTAG", "SUPPLY\nAIRFLOW\n(CFM)", "E.S.P.\n(IN. W.G.)", "TOTAL\nCOOLING\n(MBH)", "SENSIBLE\nCOOLING\n(MBH)",
    "AMBIENT\n(°F)", "ENTERING\nAIR DB/WB\n(°F)", "HEATING\nOUTPUT\n(MBH)", "IEER", "V/PH/HZ", "MCA\n(A)",
    "MOCP\n(A)", "WEIGHT\n(LB)", "REFRIGERANT",
]  # fmt: skip


def _build(story: list, title: str, page_size: tuple[float, float]) -> bytes:
    buffer = io.BytesIO()

    def footer(canvas, doc) -> None:  # noqa: ANN001
        canvas.setFont("Helvetica", 7)
        canvas.setFillColor(colors.HexColor("#64748B"))
        canvas.drawString(0.6 * inch, 0.35 * inch, "SYNTHETIC DEMO DOCUMENT - not for construction")
        canvas.drawRightString(page_size[0] - 0.6 * inch, 0.35 * inch, f"Page {doc.page}")

    SimpleDocTemplate(
        buffer, pagesize=page_size, title=title, author="BuildSure AI demo", invariant=1,
        leftMargin=0.6 * inch, rightMargin=0.6 * inch, topMargin=0.6 * inch, bottomMargin=0.7 * inch,
    ).build(story, onFirstPage=footer, onLaterPages=footer)  # fmt: skip
    return buffer.getvalue()


def schedule(rows: list[list[str]], project: str, revision: str) -> bytes:
    table = Table([SCHEDULE_HEADER, *rows], repeatRows=1)
    table.setStyle(
        TableStyle(
            [
                ("GRID", (0, 0), (-1, -1), 0.7, colors.black),
                ("FONT", (0, 0), (-1, 0), "Helvetica-Bold", 8),
                ("FONT", (0, 1), (-1, -1), "Helvetica", 9),
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#E8EDF3")),
                ("ALIGN", (0, 0), (-1, -1), "CENTER"),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("TOPPADDING", (0, 1), (-1, -1), 6),
                ("BOTTOMPADDING", (0, 1), (-1, -1), 6),
            ]
        )
    )
    story = [
        Paragraph("PACKAGED ROOFTOP UNIT SCHEDULE", HEAD),
        Paragraph(f"{project} | Sheet M-601 | Revision {revision}", BODY),
        Spacer(1, 12),
        table,
        Spacer(1, 12),
        Paragraph("General notes: provide roof curb, hail guards and factory disconnect for every unit.", BODY),
    ]
    return _build(story, f"M-601 Rooftop Unit Schedule Rev {revision}", landscape(TABLOID))


def specification(ieer: str, refrigerant: str, project: str, voltage: str = "460", extra: str = "") -> bytes:
    lines = [
        "PART 1 - GENERAL",
        "1.1 SUMMARY",
        "A. Section includes packaged, outdoor, central-station rooftop units with gas heat.",
        "1.2 ACTION SUBMITTALS",
        "Submit the following:",
        "1. Product data",
        "2. Fan performance",
        "3. Wiring diagrams",
        "4. Warranty",
        "PART 2 - PRODUCTS",
        "2.1 PERFORMANCE REQUIREMENTS",
        f"A. Minimum efficiency: IEER not less than {ieer} at AHRI rating conditions.",
        f"B. Refrigerant: {refrigerant} only.",
        f"C. Electrical: {voltage} V, 3 phase, 60 Hz.",
        *([extra] if extra else []),
        "PART 3 - EXECUTION",
        "3.1 INSTALLATION",
        "A. Install units level on factory roof curbs and seal the curb to the roof membrane.",
    ]
    story = [
        Paragraph("SECTION 23 74 13", HEAD),
        Paragraph("Packaged, Outdoor, Central-Station Air-Handling Units", BODY),
        Paragraph(project, SMALL),
        Spacer(1, 10),
        *[Paragraph(line, BODY) for line in lines],
    ]
    return _build(story, "Section 23 74 13", letter)


def product_data(
    units: list[tuple[str, list[tuple[str, str]]]], maker: str, extra_pages: list[tuple[str, str]]
) -> bytes:
    """One page per unit with label/value rows, followed by supporting documents."""
    story: list = []
    for index, (tag, rows) in enumerate(units):
        if index:
            story.append(PageBreak())
        else:
            story.append(Paragraph("Product Data", HEAD))
        table = Table([[label, value] for label, value in rows], colWidths=[3.1 * inch, 3.4 * inch])
        table.setStyle(
            TableStyle(
                [
                    ("FONT", (0, 0), (0, -1), "Helvetica-Bold", 9.5),
                    ("FONT", (1, 0), (1, -1), "Helvetica", 9.5),
                    ("LINEBELOW", (0, 0), (-1, -1), 0.4, colors.HexColor("#CBD5E1")),
                    ("TOPPADDING", (0, 0), (-1, -1), 5),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
                ]
            )
        )
        story += [Paragraph(f"Unit Tag: {tag}", BODY), Paragraph(maker, SMALL), Spacer(1, 8), table]
    for title, body in extra_pages:
        story += [PageBreak(), Paragraph(title, HEAD), Paragraph(body, BODY)]
    return _build(story, f"{maker} product data", letter)


def unit_rows(
    airflow: str = "5,000 CFM @ 1.5 in. w.g.", esp: str = "1.5 in. w.g.", total: str = "182.0 MBH",
    sensible: str = "138.0 MBH", ambient: str = "95 °F", entering: str = "80 / 67 °F",
    heat: tuple[str, str] = ("Heating Output Capacity", "200 MBH"), ieer: str = "15.2", power: str = "460/3/60",
    mca: str = "38 A", mocp: str = "50 A", weight: str = "2,150 lb", refrigerant: str = "R-454B",
) -> list[tuple[str, str]]:  # fmt: skip
    return [
        ("Supply Airflow", airflow), ("External Static Pressure", esp), ("Total Cooling Capacity", total),
        ("Sensible Cooling Capacity", sensible), ("Outdoor Ambient", ambient), ("Entering Air DB / WB", entering),
        heat, ("IEER", ieer), ("V/Ph/Hz", power), ("MCA", mca), ("MOCP", mocp), ("Operating Weight", weight),
        ("Refrigerant", refrigerant),
    ]  # fmt: skip


def roof_plan(project: str, revision: int) -> bytes:
    """A small mechanical plan. Revision 1 moves nothing, enlarges RTU-3's duct, adds a fire damper and drops a fan."""
    buffer = io.BytesIO()
    page = canvas.Canvas(buffer, pagesize=landscape(TABLOID), invariant=1)
    page.setTitle(f"M-201 Roof Plan Rev {revision}")
    page.setAuthor("BuildSure AI demo")
    page.setLineWidth(1.4)
    page.rect(36, 36, 1152, 720)
    page.setLineWidth(0.8)
    for column in range(6):
        x = 110 + column * 150
        page.setDash(6, 3)
        page.line(x, 110, x, 700)
        page.setDash()
        page.circle(x, 712, 11)
        page.setFont("Helvetica", 9)
        page.drawCentredString(x, 709, str(column + 1))
    page.setLineWidth(1.6)
    page.rect(80, 130, 810, 540)
    later = revision > 0
    ducts = ["24x16", "20x14", "30x18" if later else "26x18", "18x12"]
    for index, size in enumerate(ducts):
        x, y = 150 + 380 * (index % 2), 480 - 270 * (index // 2)
        page.setLineWidth(1.4)
        page.rect(x, y, 96, 62)
        page.line(x, y, x + 96, y + 62)
        page.line(x, y + 62, x + 96, y)
        half = 13 if index == 2 and later else 9
        page.setLineWidth(0.9)
        page.line(x + 96, y + 31 + half, x + 250, y + 31 + half)
        page.line(x + 96, y + 31 - half, x + 250, y + 31 - half)
        page.rect(x + 250, y + 13, 36, 36)
        page.setFont("Helvetica-Bold", 11)
        page.drawString(x, y + 70, f"RTU-{index + 1}")
        page.setFont("Helvetica", 9)
        page.drawString(x + 140, y + 52, f"{size} SA")
    if later:
        page.setLineWidth(1.2)
        page.rect(690, 497, 14, 28)
        page.line(690, 497, 704, 525)
        page.setFont("Helvetica", 9)
        page.drawString(686, 484, "FD")
    else:
        page.circle(470, 410, 15)
        page.drawString(455, 388, "EF-1")
    page.setFont("Helvetica-Bold", 10)
    page.drawString(920, 690, "NOTES")
    page.setFont("Helvetica", 8.5)
    notes = [
        "1. Coordinate roof openings with structure.",
        f"2. Keep {'48' if later else '36'} in. clear in front of electrical panels.",
        "3. Seal all duct joints. Insulate exposed duct.",
        "4. Route condensate to the nearest roof drain.",
    ]
    for index, note in enumerate(notes):
        page.drawString(920, 670 - 17 * index, note)
    page.setLineWidth(1)
    page.rect(910, 50, 264, 96)
    page.setFont("Helvetica-Bold", 14)
    page.drawString(922, 118, "M-201 ROOF PLAN")
    page.setFont("Helvetica", 9)
    page.drawString(922, 98, project)
    page.drawString(922, 80, f"Revision {revision}")
    page.drawString(922, 62, "SYNTHETIC DEMO - not for construction")
    page.save()
    return buffer.getvalue()


MECHANICAL_SPEC = [
    "PART 1 - GENERAL",
    "1.1 SUBMITTALS",
    "A. Submit product data, certified fan curves and sound power levels for each terminal unit.",
    "1.2 WARRANTY",
    "A. Provide a parts and labor warranty of not less than 5 years from substantial completion.",
    "PART 2 - PRODUCTS",
    "2.1 VAV TERMINAL UNITS",
    "A. Casing: minimum 22 gauge galvanized steel.",
    "1. Leakage shall not exceed 2 percent of design airflow at 1.0 in. w.g.",
    "2. Insulation: 1 inch thick, foil faced, rated for a flame spread of not more than 25.",
    "B. Controls: provide a DDC controller with a BACnet connection for each unit.",
    "2.2 FILTERS",
    "A. Provide MERV 13 filters in VAV-4-01 and in all units that serve treatment rooms, with a spare set for each unit "
    "handed over at substantial completion.",
    "PART 3 - EXECUTION",
    "3.1 INSTALLATION",
    "A. Install units level and provide 36 in. clear access in front of control panels.",
    "3.2 TESTING",
    "A. Test and balance each unit to within 5 percent of scheduled airflow.",
]


def section(number: str, title: str, lines: list[str], project: str) -> bytes:
    story = [Paragraph(f"SECTION {number}", HEAD), Paragraph(title, BODY), Paragraph(project, SMALL), Spacer(1, 10)]
    return _build(story + [Paragraph(line, BODY) for line in lines], f"Section {number}", letter)


def floor_plans(project: str, levels: dict[str, list[tuple[str, str]]], listed: list[str], revision: int = 0) -> bytes:
    """A plan for each level with tagged units in rooms, then a schedule sheet that lists the tags."""
    buffer = io.BytesIO()
    page = canvas.Canvas(buffer, pagesize=landscape(TABLOID), invariant=1)
    page.setTitle(f"Mechanical floor plans Rev {revision}")
    page.setAuthor("BuildSure AI demo")

    def frame(number: str, title: str) -> None:
        page.setLineWidth(1.4)
        page.rect(36, 36, 1152, 720)
        page.rect(960, 50, 214, 110)
        page.setFont("Helvetica-Bold", 10)
        page.drawString(972, 132, title)
        page.setFont("Helvetica", 7)
        page.drawString(972, 118, project)
        page.drawString(972, 104, f"Revision {revision}. SYNTHETIC DEMO")
        page.setFont("Helvetica-Bold", 20)
        page.drawString(972, 66, number)

    for sheet, (level, units) in enumerate(levels.items(), start=1):
        frame(f"M-10{sheet}", f"{level.upper()} MECHANICAL PLAN")
        for index, (tag, room) in enumerate(units):
            x, y = 80 + 210 * (index % 4), 560 - 160 * (index // 4)
            page.setLineWidth(1.6)
            page.rect(x, y, 195, 145)
            page.setFont("Helvetica", 8)
            page.drawString(x + 8, y + 128, "OFFICE")
            page.drawString(x + 8, y + 118.5, room)
            page.setLineWidth(1)
            page.rect(x + 80, y + 45, 46, 26)
            page.line(x + 126, y + 58, x + 185, y + 58)
            page.setFont("Helvetica-Bold", 8)
            page.drawString(x + 80, y + 77, tag)
        page.showPage()
    frame("M-601", "TERMINAL UNIT SCHEDULE")
    page.setFont("Helvetica", 10)
    for index, tag in enumerate(listed):
        page.drawString(100 + 180 * (index // 25), 700 - 22 * (index % 25), tag)
        page.drawString(170 + 180 * (index // 25), 700 - 22 * (index % 25), "1,200 CFM")
    page.save()
    return buffer.getvalue()


# --- Demo content ---------------------------------------------------------------------------------

RIVERSIDE = "Riverside Medical Office Building"
SCHEDULE_REV0 = [
    ["RTU-1", "5,000", "1.5", "180.0", "135.0", "95", "80/67", "200", "14.6", "460/3/60", "40", "50", "2,200", "R-454B"],
    ["RTU-2", "4,000", "1.25", "144.0", "108.0", "95", "80/67", "160", "14.6", "460/3/60", "34", "45", "1,900", "R-454B"],
    ["RTU-3", "6,000", "1.5", "216.0", "162.0", "95", "80/67", "240", "14.6", "460/3/60", "48", "60", "2,600", "R-454B"],
    ["RTU-4", "3,000", "1.0", "108.0", "81.0", "95", "80/67", "120", "14.6", "460/3/60", "26", "35", "1,500", "R-454B"],
]  # fmt: skip
SCHEDULE_REV1 = [row[:] for row in SCHEDULE_REV0]
SCHEDULE_REV1[2][1] = "6,600"  # RTU-3 airflow increased
SCHEDULE_REV1[3][12] = "1,450"  # RTU-4 weight limit reduced


def riverside_product_data() -> bytes:
    warranty = "Manufacturer warrants parts for one year and the compressor for five years from startup."
    return product_data(
        [
            ("RTU-1", unit_rows(airflow="4,800 CFM @ 1.5 in. w.g.")),
            ("RTU-02", unit_rows("4,050 CFM @ 1.25 in. w.g.", "1.25 in. w.g.", "146.0 MBH", "110.0 MBH", mca="37 A",
                                 mocp="45 A", heat=("Heating Output Capacity", "162 MBH"), weight="1,880 lb")),
            ("RTU-3", unit_rows("6,100 CFM @ 1.5 in. w.g.", "1.5 in. w.g.", "219.0 MBH", "165.0 MBH", ambient="105 °F",
                                heat=("Heating Input Capacity", "300 MBH"), mca="47 A", mocp="60 A", weight="2,580 lb")),
            ("RTU-4", unit_rows("3,050 CFM @ 1.0 in. w.g.", "1.0 in. w.g.", "109.0 MBH", "82.0 MBH", ieer="14.0",
                                heat=("Heating Output Capacity", "122 MBH"), mca="25 A", mocp="35 A", weight="1,470 lb",
                                refrigerant="R-410A")),
        ],
        "Northwind Air Systems (fictional manufacturer)",
        [
            ("Fan Performance", "Supply fan performance is certified at the scheduled external static pressure."),
            ("Warranty", warranty),
        ],
    )  # fmt: skip


WAREHOUSE = "Harbor Logistics Warehouse"
WAREHOUSE_ROWS = [
    [
        "RTU-10",
        "7,500",
        "1.0",
        "240.0",
        "180.0",
        "95",
        "80/67",
        "320",
        "14.0",
        "208/3/60",
        "98",
        "125",
        "3,100",
        "R-32",
    ],
]


def warehouse_product_data() -> bytes:
    text = "See the attached sheet for this unit."
    return product_data(
        [("RTU-10", unit_rows("7,600 CFM @ 1.0 in. w.g.", "1.0 in. w.g.", "243.0 MBH", "184.0 MBH", ieer="14.8",
                              heat=("Heating Output Capacity", "324 MBH"), power="208/3/60", mca="96 A", mocp="125 A",
                              weight="3,050 lb", refrigerant="R-32"))],
        "Northwind Air Systems (fictional manufacturer)",
        [("Fan Performance", text), ("Wiring Diagrams", text), ("Warranty", text)],
    )  # fmt: skip


NORTHGATE = "Northgate Elementary Modernization"
NORTHGATE_LEVELS = {
    "Level 3": [(f"VAV-3-0{n}", f"30{n}") for n in range(1, 6)] + [("FCU-3-01", "310")],
    "Level 4": [(f"VAV-4-0{n}", f"40{n}") for n in range(1, 4)] + [("EF-4", "410")],
}
# VAV-4-04 is in the schedule but not on a plan, and EF-4 is on a plan but not in the schedule.
NORTHGATE_LISTED = [f"VAV-3-0{n}" for n in range(1, 6)] + ["FCU-3-01"] + [f"VAV-4-0{n}" for n in range(1, 5)]
