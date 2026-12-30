"""The estimate as an Excel file. Every amount is a formula, so a change in Excel reaches the totals."""

import io

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from app.models import Estimate, TakeoffItem
from app.reports.render import NAVY, _safe
from app.takeoff.costs import Costs
from app.takeoff.service import class_title

MONEY, QUANTITY, PERCENT = "#,##0.00", "#,##0.##", "0.00%"
BASIS = {
    "TAKEOFF": "Counted on drawings",
    "MEASURED": "Measured length",
    "MODEL": "From the model",
    "ALLOWANCE": "Budget allowance",
}
INPUT = PatternFill("solid", fgColor="FFF7E0")


def _head(sheet, row: int, names: list[str], widths: list[int]) -> None:  # noqa: ANN001
    for column, (name, width) in enumerate(zip(names, widths, strict=True), start=1):
        cell = sheet.cell(row, column, name)
        cell.font, cell.fill = Font(bold=True, color="FFFFFF"), PatternFill("solid", fgColor=NAVY[1:])
        cell.alignment = Alignment(wrap_text=True, vertical="center")
        sheet.column_dimensions[get_column_letter(column)].width = width


def build(estimate: Estimate, costs: Costs, items: list[TakeoffItem], generated: str, warnings: list[str]) -> bytes:
    book = Workbook()
    summary = book.active
    summary.title = "Summary"
    lines, levels, counts = (book.create_sheet(n) for n in ("Lines", "By level", "Takeoff"))
    count = len(costs.lines)
    first, last = 5, max(5, 4 + count)

    # --- lines ---
    lines["A1"], lines["A1"].font = "Estimate lines", Font(bold=True, size=14)
    lines["A2"] = "Shaded cells are inputs. All other amounts are formulas."
    _head(lines, 4,
          ["Description", "Level", "Quantity basis", "Kind", "Quantity", "Unit", "Equipment / unit", "Material / unit",
           "Labor hours / unit", "Subcontract / unit", "Equipment", "Material", "Labor hours", "Labor", "Subcontract",
           "Line total", "Price source"],
          [38, 14, 20, 10, 11, 8, 13, 13, 12, 13, 14, 14, 11, 14, 14, 15, 34])  # fmt: skip
    for n, cost in enumerate(costs.lines):
        row, line = first + n, cost.line
        live = line.basis == "TAKEOFF" and estimate.status == "DRAFT"
        amount = f"=COUNTIFS(Takeoff!$B:$B,D{row},Takeoff!$F:$F,B{row})" if live and line.level else (
            f'=COUNTIFS(Takeoff!$B:$B,D{row},Takeoff!$F:$F,"")' if live else float(cost.quantity)
        )  # fmt: skip
        values = [_safe(line.description), _safe(line.level), BASIS[line.basis], line.symbol_class, amount,
                  _safe(line.unit), float(line.equipment), float(line.material), float(line.labor_hours),
                  float(line.subcontract), f"=ROUND(E{row}*G{row},2)", f"=ROUND(E{row}*H{row},2)", f"=E{row}*I{row}",
                  f"=ROUND(M{row}*Summary!$B$6,2)", f"=ROUND(E{row}*J{row},2)", f"=K{row}+L{row}+N{row}+O{row}",
                  _safe(line.source)]  # fmt: skip
        for column, value in enumerate(values, start=1):
            cell = lines.cell(row, column, value)
            if column >= 7 and column != 17:
                cell.number_format = QUANTITY if column in {9, 13} else MONEY
            if column in {7, 8, 9, 10} or (column == 5 and not live):
                cell.fill = INPUT
    lines.freeze_panes = "B5"

    # --- summary ---
    summary["A1"], summary["A1"].font = f"Estimate: {estimate.name}", Font(bold=True, size=14)
    summary["A2"] = _safe(f"{estimate.project.number} {estimate.project.name}")
    state, color = "DRAFT: not approved, do not use as a bid", "B91C1C"
    if estimate.approved_by:
        state, color = f"Approved by {estimate.approved_by.name}", "166534"
    summary["A3"], summary["A3"].font = f"{state} | {generated}", Font(bold=True, color=color)
    summary.column_dimensions["A"].width, summary.column_dimensions["B"].width = 44, 20
    rates = [("Labor rate per hour", "labor_rate", MONEY), ("Tax on equipment and material", "tax_percent", PERCENT),
             ("Escalation", "escalation_percent", PERCENT), ("Contingency", "contingency_percent", PERCENT),
             ("Markup", "markup_percent", PERCENT)]  # fmt: skip
    summary["A5"], summary["A5"].font = "Rates", Font(bold=True)
    for n, (label, key, form) in enumerate(rates):
        value = float(estimate.rates.get(key, 0))
        summary.cell(6 + n, 1, label)
        cell = summary.cell(6 + n, 2, value if key == "labor_rate" else value / 100)
        cell.number_format, cell.fill = form, INPUT

    def column(letter: str) -> str:
        return f"=SUM(Lines!{letter}{first}:{letter}{last})"

    rows = [("Equipment", column("K")), ("Material", column("L")), ("Labor", column("N")), ("Subcontract", column("O")),
            ("Direct cost", "=SUM(B13:B16)"), ("Tax on equipment and material", "=ROUND((B13+B14)*B7,2)"),
            ("Escalation", "=ROUND((B17+B18)*B8,2)"), ("Contingency", "=ROUND((B17+B18+B19)*B9,2)"),
            ("Markup", "=ROUND((B17+B18+B19+B20)*B10,2)"), ("Building total", "=SUM(B17:B21)")]  # fmt: skip
    summary["A12"], summary["A12"].font = "Costs", Font(bold=True)
    for n, (label, formula) in enumerate(rows):
        summary.cell(13 + n, 1, label)
        summary.cell(13 + n, 2, formula).number_format = MONEY
        if label in {"Direct cost", "Building total"}:
            summary.cell(13 + n, 1).font = summary.cell(13 + n, 2).font = Font(bold=True)
    summary["A24"], summary["B24"] = "Labor hours", column("M")
    summary["B24"].number_format = QUANTITY
    row = 26
    for title, texts in (("Assumptions and exclusions", estimate.notes.splitlines()), ("Check before use", warnings)):
        if texts:
            summary.cell(row, 1, title).font = Font(bold=True)
            for text in texts:
                row += 1
                summary.cell(row, 1, _safe(text)).alignment = Alignment(wrap_text=True, vertical="top")
                summary.merge_cells(start_row=row, end_row=row, start_column=1, end_column=2)
                summary.row_dimensions[row].height = 15 * (1 + len(text) // 62)
            row += 2

    # --- levels ---
    levels["A1"], levels["A1"].font = "Direct cost by level", Font(bold=True, size=14)
    _head(levels, 3, ["Level", "Direct cost"], [30, 20])
    for n, level in enumerate(costs.levels):
        levels.cell(4 + n, 1, _safe(level or "Whole building"))
        match = f"A{4 + n}" if level else '""'
        levels.cell(4 + n, 2, f"=SUMIFS(Lines!P{first}:P{last},Lines!B{first}:B{last},{match})").number_format = MONEY
    end = 4 + max(len(costs.levels), 1)
    levels.cell(end, 1, "All levels").font = Font(bold=True)
    levels.cell(end, 2, f"=SUM(B4:B{end - 1})").number_format = MONEY
    levels.cell(end + 1, 1, "Difference from the building's direct cost")
    levels.cell(end + 1, 2, f"=ROUND(B{end}-Summary!B17,2)").number_format = MONEY
    levels.cell(end + 1, 3, f'=IF(B{end + 1}=0,"Levels agree with the building","CHECK: levels differ")')
    levels.column_dimensions["C"].width = 36

    # --- counts behind the quantities ---
    counts["A1"], counts["A1"].font = "Accepted counts", Font(bold=True, size=14)
    _head(counts, 3, ["Count ID", "Kind", "Description", "Tag", "Sheet", "Level", "Room", "Document", "Revision",
                      "Page", "Position on page (points)", "Accepted by", "Accepted on"],
          [15, 10, 24, 16, 10, 14, 14, 36, 10, 7, 26, 20, 13])  # fmt: skip
    for n, item in enumerate(items):
        box = ", ".join(f"{v:.0f}" for v in item.bbox)
        for column_number, value in enumerate(
            [item.count_id, item.symbol_class, class_title(item.symbol_class), _safe(item.tag), _safe(item.sheet),
             _safe(item.level) or None, _safe(item.room), _safe(item.revision.document.title),
             _safe(item.revision.label), item.page_number, box, item.reviewed_by.name if item.reviewed_by else "",
             item.reviewed_at.strftime("%Y-%m-%d") if item.reviewed_at else ""], start=1,
        ):  # fmt: skip
            counts.cell(4 + n, column_number, value)
    counts.freeze_panes = "B4"
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()
