import csv
import io
import re
from xml.sax.saxutils import escape

from docx import Document as Word
from docx.enum.section import WD_ORIENT
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from reportlab.lib import colors
from reportlab.lib.pagesizes import landscape, letter
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import inch
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from app.reports.builder import Report

NAVY = "#14243A"
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
SUPPORTS = "Supports, and does not replace, professional review."


def _safe(value: str) -> str:
    """Stop spreadsheet programs from running document text as a formula."""
    return f"'{value}" if value.startswith(("=", "+", "-", "@", "\t", "\r")) else value


def to_csv(report: Report, generated: str) -> bytes:
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerows([[report.title], [_safe(report.subtitle)], [generated], *([n] for n in report.notes)])
    for section in report.sections:
        writer.writerows([[], [section.title], section.columns])
        writer.writerows([[_safe(c) for c in row] for row in section.rows])
    return out.getvalue().encode("utf-8-sig")


def to_xlsx(report: Report, generated: str) -> bytes:
    book = Workbook()
    book.remove(book.active)
    for section in report.sections:
        sheet = book.create_sheet(section.title[:31])
        sheet.append([report.title])
        sheet.append([f"{_safe(report.subtitle)} | {generated}"])
        sheet.append([" ".join(report.notes)])
        sheet.append([])
        sheet.append(section.columns)
        sheet["A1"].font = Font(bold=True, size=14)
        for cell in sheet[5]:
            cell.font = Font(bold=True, color="FFFFFF")
            cell.fill = PatternFill("solid", fgColor=NAVY[1:])
        for row in section.rows:
            sheet.append([float(c) if i in section.numbers and c else _safe(c) for i, c in enumerate(row)])
        for index, column in enumerate(section.columns, start=1):
            longest = max([len(column), *(len(row[index - 1]) for row in section.rows)])
            sheet.column_dimensions[get_column_letter(index)].width = min(max(longest + 2, 10), 60)
        wrap = Alignment(wrap_text=True, vertical="top")
        for number, texts in enumerate(section.rows, start=6):
            if any(len(t) > 58 or "\n" in t for t in texts):  # styling every cell makes long lists slow
                for cell in sheet[number]:
                    cell.alignment = wrap
        sheet.freeze_panes = "A6"
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


def to_pdf(report: Report, generated: str) -> bytes:
    size = landscape(letter)
    title = ParagraphStyle("t", fontName="Helvetica-Bold", fontSize=17, leading=22, textColor=colors.HexColor(NAVY))
    heading = ParagraphStyle("h", parent=title, fontSize=12, leading=16, spaceBefore=14, spaceAfter=5)
    normal = ParagraphStyle("n", fontName="Helvetica", fontSize=9, leading=12)
    note = ParagraphStyle("note", parent=normal, fontSize=8, leading=11, textColor=colors.HexColor("#475569"))
    cell = ParagraphStyle("c", parent=normal, fontSize=7.5, leading=9.5, splitLongWords=True)
    head = ParagraphStyle("ch", parent=cell, fontName="Helvetica-Bold", textColor=colors.white)

    story: list = [Paragraph(escape(report.title), title), Paragraph(escape(report.subtitle), normal),
                   Paragraph(escape(generated), note), Spacer(1, 6)]  # fmt: skip
    story += [Paragraph(escape(n), note) for n in report.notes]
    usable = size[0] - 1.1 * inch
    for section in report.sections:
        story.append(Paragraph(escape(section.title), heading))
        if not section.rows:
            story.append(Paragraph("None recorded.", normal))
            continue
        # Share the width by typical content length, within limits.
        lengths = [
            min(max([len(name) * 1.3, *(min(len(row[i]), 60) for row in section.rows)]), 45)
            for i, name in enumerate(section.columns)
        ]
        widths = [usable * n / sum(lengths) for n in lengths]
        data = [[Paragraph(escape(c), head) for c in section.columns]]
        data += [[Paragraph(escape(c), cell) for c in row] for row in section.rows]
        table = Table(data, colWidths=widths, repeatRows=1)
        table.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor(NAVY)),
                    ("LINEBELOW", (0, 1), (-1, -1), 0.4, colors.HexColor("#CBD5E1")),
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ("LEFTPADDING", (0, 0), (-1, -1), 4),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 4),
                ]
            )
        )
        story.append(table)

    def footer(canvas, doc) -> None:  # noqa: ANN001
        canvas.setFont("Helvetica", 7)
        canvas.setFillColor(colors.HexColor("#64748B"))
        canvas.drawString(0.55 * inch, 0.35 * inch, SUPPORTS)
        canvas.drawRightString(size[0] - 0.55 * inch, 0.35 * inch, f"Page {doc.page}")

    out = io.BytesIO()
    SimpleDocTemplate(
        out, pagesize=size, title=report.title, leftMargin=0.55 * inch, rightMargin=0.55 * inch,
        topMargin=0.55 * inch, bottomMargin=0.65 * inch,
    ).build(story, onFirstPage=footer, onLaterPages=footer)  # fmt: skip
    return out.getvalue()


def plain(text: str) -> str:
    """Word files cannot hold control characters, which text from a PDF may contain."""
    return re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]", "", text)


def _shade(cell, color: str) -> None:  # noqa: ANN001
    mark = OxmlElement("w:shd")
    for key, value in (("val", "clear"), ("color", "auto"), ("fill", color)):
        mark.set(qn(f"w:{key}"), value)
    cell._tc.get_or_add_tcPr().append(mark)


def word_file(title: str, *, wide: bool):  # noqa: ANN201
    document = Word()
    page = document.sections[0]
    page.page_width, page.page_height = (Inches(11), Inches(8.5)) if wide else (Inches(8.5), Inches(11))
    page.orientation = WD_ORIENT.LANDSCAPE if wide else WD_ORIENT.PORTRAIT
    page.left_margin = page.right_margin = page.top_margin = page.bottom_margin = Inches(0.8)
    document.styles["Normal"].font.name, document.styles["Normal"].font.size = "Calibri", Pt(10)
    document.core_properties.title, document.core_properties.author = title[:250], "BuildSure AI"
    page.footer.paragraphs[0].text = SUPPORTS
    document.add_heading(plain(title), 0)
    return document


def word_table(document, columns: list[str], rows: list[list[str]]) -> None:  # noqa: ANN001
    table = document.add_table(rows=1, cols=len(columns))
    table.style = "Table Grid"
    for cell, name in zip(table.rows[0].cells, columns, strict=True):
        cell.text = ""
        run = cell.paragraphs[0].add_run(name)
        run.bold, run.font.size = True, Pt(8)
        _shade(cell, "E2E8F0")
    repeat = OxmlElement("w:tblHeader")
    repeat.set(qn("w:val"), "true")
    table.rows[0]._tr.get_or_add_trPr().append(repeat)
    for row in rows:
        # Reading row.cells once per row keeps long tables fast.
        for cell, text in zip(table.add_row().cells, row, strict=True):
            run = cell.paragraphs[0].add_run(plain(text))
            run.font.size = Pt(8)


def to_docx(report: Report, generated: str) -> bytes:
    document = word_file(report.title, wide=True)
    document.add_paragraph(plain(report.subtitle))
    document.add_paragraph(generated)
    for note in report.notes:
        document.add_paragraph(plain(note))
    for section in report.sections:
        document.add_heading(section.title, 1)
        if section.rows:
            word_table(document, section.columns, section.rows)
        else:
            document.add_paragraph("None recorded.")
    out = io.BytesIO()
    document.save(out)
    return out.getvalue()
