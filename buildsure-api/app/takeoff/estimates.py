"""Estimates built on accepted counts, and the company's own price library."""

import csv
import io
import zipfile
from decimal import Decimal, InvalidOperation
from typing import Annotated, Literal

from fastapi import APIRouter, File, Response, UploadFile
from openpyxl import load_workbook
from openpyxl.utils.exceptions import InvalidFileException
from pydantic import AfterValidator, Field
from sqlalchemy import select

from app.core.context import Ctx, CtxDep
from app.core.db import utcnow
from app.core.errors import conflict, invalid, not_found
from app.core.permissions import Perm
from app.core.schemas import In, Ok, Out, UserRef, datetime
from app.documents.validation import scan
from app.models import Estimate, EstimateLine, PriceItem
from app.takeoff.costs import RATES, calculate
from app.takeoff.detect import CLASSES
from app.takeoff.service import Current, class_title, current, natural
from app.takeoff.workbook import build

router = APIRouter(tags=["estimates"])
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
Basis = Literal["TAKEOFF", "MEASURED", "MODEL", "ALLOWANCE"]


def _amount(text: str) -> str:
    try:
        value = Decimal(text.replace(",", "").strip() or "0")
    except InvalidOperation:
        raise ValueError("Enter a number.") from None
    if not value.is_finite() or value < 0 or value >= Decimal("1000000000"):
        raise ValueError("Enter a number from 0 to 999,999,999.")
    if value.as_tuple().exponent < -4:
        raise ValueError("Use at most 4 decimals.")
    return format(value.normalize(), "f")


def _percent(text: str) -> str:
    value = _amount(text)
    if Decimal(value) > 100:
        raise ValueError("Enter a percentage from 0 to 100.")
    return value


Amount = Annotated[str, Field(max_length=20), AfterValidator(_amount)]
Percent = Annotated[str, Field(max_length=20), AfterValidator(_percent)]


# --- price library --------------------------------------------------------------------------------


class PriceIn(In):
    description: str = Field(min_length=1, max_length=300)
    unit: str = Field(default="EA", min_length=1, max_length=12)
    equipment: Amount = "0"
    material: Amount = "0"
    labor_hours: Amount = "0"
    subcontract: Amount = "0"
    source: str = Field(default="", max_length=300)


class PriceOut(Out):
    code: str
    description: str
    unit: str
    equipment: str
    material: str
    labor_hours: str
    subcontract: str
    source: str
    updated_by: UserRef
    updated_at: datetime


def _prices(ctx: Ctx) -> dict[str, PriceItem]:
    rows = ctx.db.scalars(select(PriceItem).where(PriceItem.organization_id == ctx.org.id).order_by(PriceItem.code))
    return {p.code: p for p in rows}


@router.get("/prices", response_model=list[PriceOut])
def prices(ctx: CtxDep):
    ctx.require(Perm.ESTIMATE_MANAGE)
    return list(_prices(ctx).values())


def _save_price(ctx: Ctx, known: dict[str, PriceItem], code: str, body: PriceIn) -> None:
    item = known.get(code)
    if item is None:
        item = known[code] = PriceItem(organization_id=ctx.org.id, code=code)
        ctx.db.add(item)
    for key, value in body.model_dump().items():
        setattr(item, key, value)
    item.updated_by_id, item.updated_at = ctx.user.id, utcnow()


def _code(text: str) -> str:
    code = text.strip().upper()
    if not 1 <= len(code) <= 40:
        raise invalid("Enter a code of up to 40 characters.", {"code": "Enter a code."})
    return code


@router.put("/prices/{code}", response_model=list[PriceOut])
def save_price(code: str, body: PriceIn, ctx: CtxDep):
    """Prices in approved estimates never change; drafts keep their own copy until they are filled again."""
    ctx.require(Perm.ESTIMATE_MANAGE)
    code = _code(code)
    _save_price(ctx, _prices(ctx), code, body)
    ctx.audit("price.saved", f"Saved the price of {code}", target=("PRICE", ""))
    ctx.db.commit()
    return list(_prices(ctx).values())


@router.delete("/prices/{code}", response_model=list[PriceOut])
def delete_price(code: str, ctx: CtxDep):
    ctx.require(Perm.ESTIMATE_MANAGE)
    item = _prices(ctx).get(_code(code))
    if item is None:
        raise not_found("Price")
    ctx.db.delete(item)
    ctx.audit("price.deleted", f"Deleted the price of {item.code}", target=("PRICE", ""))
    ctx.db.commit()
    return list(_prices(ctx).values())


HEADERS = {
    "code": ("code", "item", "item code"),
    "description": ("description", "name"),
    "unit": ("unit", "uom"),
    "equipment": ("equipment", "equipment cost", "equipment / unit"),
    "material": ("material", "material cost", "material / unit"),
    "labor_hours": ("labor hours", "labour hours", "hours", "labor units", "labor hours / unit"),
    "subcontract": ("subcontract", "subcontract cost", "subcontract / unit"),
    "source": ("source", "supplier", "quote"),
}
MAX_ROWS = 5000


def _table(data: bytes) -> list[list[str]]:
    if data.startswith(b"PK"):
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as archive:
                if sum(f.file_size for f in archive.infolist()) > 200 * 1024 * 1024:
                    raise invalid("The spreadsheet is too large.")
            sheet = load_workbook(io.BytesIO(data), read_only=True, data_only=True).worksheets[0]
            rows = sheet.iter_rows(values_only=True, max_row=MAX_ROWS + 50, max_col=40)
            return [["" if c is None else str(c).strip() for c in row] for row in rows]
        except (zipfile.BadZipFile, InvalidFileException, KeyError, ValueError):
            raise invalid("The spreadsheet is damaged and cannot be opened.") from None
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise invalid("Send an Excel file (.xlsx) or a CSV file saved as UTF-8.") from None
    return [[c.strip() for c in row] for row in csv.reader(io.StringIO(text))][: MAX_ROWS + 50]


class ImportedOut(Out):
    saved: int
    problems: list[str]
    prices: list[PriceOut]


@router.post("/prices/import", response_model=ImportedOut)
def import_prices(ctx: CtxDep, file: Annotated[UploadFile, File()]):
    """Read a price list. Rows with a problem are reported and left out; the others are saved."""
    ctx.require(Perm.ESTIMATE_MANAGE)
    data = file.file.read(20 * 1024 * 1024 + 1)
    if len(data) > 20 * 1024 * 1024:
        raise invalid("The price list is larger than 20 MB.")
    scan(data)
    rows, columns, start = _table(data), {}, 0
    for n, row in enumerate(rows[:20]):
        names = [c.lower() for c in row]
        columns = {key: next((names.index(n) for n in options if n in names), None) for key, options in HEADERS.items()}
        if columns["code"] is not None and columns["description"] is not None:
            start = n
            break
    else:
        raise invalid("No header row was found. The first row needs at least the columns Code and Description.")
    known, problems, saved, seen = _prices(ctx), [], 0, set()
    for number, row in enumerate(rows[start + 1 :], start=start + 2):
        cells = {k: row[c] for k, c in columns.items() if c is not None and c < len(row) and row[c]}
        if not cells.get("code"):
            continue
        code = cells.pop("code").upper()
        try:
            if code in seen:
                raise ValueError("The code is in the list twice.")
            _save_price(ctx, known, _code(code), PriceIn(**cells))
            seen.add(code)
            saved += 1
        except ValueError as exc:
            errors = exc.errors() if hasattr(exc, "errors") else [{"loc": (), "msg": str(exc)}]
            text = "; ".join(f"{' '.join(map(str, e['loc']))}: {e['msg']}".removeprefix(": ") for e in errors)
            problems.append(f"Row {number} ({code[:40]}): {text}")
    ctx.audit("price.imported", f"Imported {saved} prices", target=("PRICE", ""))
    ctx.db.commit()
    return ImportedOut(saved=saved, problems=problems[:100], prices=list(_prices(ctx).values()))


# --- estimates ------------------------------------------------------------------------------------


class Rates(In):
    labor_rate: Amount = "0"
    tax_percent: Percent = "0"
    escalation_percent: Percent = "0"
    contingency_percent: Percent = "0"
    markup_percent: Percent = "0"


class LineIn(In):
    description: str = Field(min_length=1, max_length=300)
    level: str = Field(default="", max_length=60)
    basis: Basis
    symbol_class: str = Field(default="", max_length=12)
    quantity: Amount = "0"
    unit: str = Field(default="EA", min_length=1, max_length=12)
    equipment: Amount = "0"
    material: Amount = "0"
    labor_hours: Amount = "0"
    subcontract: Amount = "0"
    source: str = Field(default="", max_length=300)


class EstimateIn(In):
    name: str = Field(min_length=1, max_length=200)
    rates: Rates = Rates()
    notes: str = Field(default="", max_length=5000)
    lines: list[LineIn] = Field(default=[], max_length=2000)


class LineOut(Out):
    id: str
    description: str
    level: str
    basis: Basis
    symbol_class: str
    quantity: str
    unit: str
    equipment: str
    material: str
    labor_hours: str
    subcontract: str
    source: str
    hours: str
    equipment_total: str
    material_total: str
    labor_total: str
    subcontract_total: str
    total: str


class LevelOut(Out):
    level: str
    total: str


class TotalsOut(Out):
    equipment: str
    material: str
    labor: str
    subcontract: str
    direct: str
    tax: str
    escalation: str
    contingency: str
    markup: str
    total: str
    hours: str


class EstimateOut(Out):
    id: str
    project_id: str
    name: str
    status: Literal["DRAFT", "APPROVED"]
    total: str
    created_by: UserRef
    created_at: datetime
    approved_by: UserRef | None
    approved_at: datetime | None


class EstimateDetail(EstimateOut):
    rates: Rates
    notes: str
    lines: list[LineOut]
    levels: list[LevelOut]
    totals: TotalsOut
    warnings: list[str]


def _estimate(ctx: Ctx, estimate_id: str) -> Estimate:
    estimate = ctx.db.get(Estimate, estimate_id)
    if estimate is None or estimate.project.organization_id != ctx.org.id or not ctx.project_role(estimate.project_id):
        raise not_found("Estimate")
    ctx.project(estimate.project_id, Perm.ESTIMATE_MANAGE)
    return estimate


def _warnings(estimate: Estimate, now: Current, costs) -> list[str]:  # noqa: ANN001
    if estimate.status == "APPROVED":
        return []
    found = []
    if bare := [c.line.description for c in costs.lines if not c.priced]:
        found.append(f"No price: {', '.join(bare[:8])}{'…' if len(bare) > 8 else ''}.")
    if empty := [c.line.description for c in costs.lines if not c.quantity]:
        found.append(f"Quantity is zero: {', '.join(empty[:8])}{'…' if len(empty) > 8 else ''}.")
    if costs.hours and not Decimal(estimate.rates.get("labor_rate", "0")):
        found.append("Labor hours are not priced, because the labor rate is zero.")
    if waiting := now.waiting():
        found.append(f"{sum(waiting.values())} counted units are not reviewed yet and are not in the quantities.")
    in_lines = {(c.line.symbol_class, c.line.level) for c in costs.lines if c.line.basis == "TAKEOFF"}
    if missing := [
        f"{class_title(c)} ({level or 'no level'})" for c, level in now.accepted() if (c, level) not in in_lines
    ]:
        found.append(f"Accepted counts without a line: {', '.join(sorted(missing))}.")
    keys = [(c.line.symbol_class, c.line.level) for c in costs.lines if c.line.basis == "TAKEOFF"]
    if len(keys) != len(set(keys)):
        found.append(
            "Two lines use the same count, so those units are priced twice. This is right only if the lines "
            "are different work on the same units."
        )
    if now.outdated:
        found.append(f"A newer revision has not been counted: {', '.join(d.title for d in now.outdated)}.")
    return found


def _detail(ctx: Ctx, estimate: Estimate) -> EstimateDetail:
    now = current(ctx.db, estimate.project_id)
    costs = calculate(estimate, now.accepted())
    lines = [
        LineOut(
            **{
                k: getattr(c.line, k)
                for k in (
                    "id",
                    "description",
                    "level",
                    "basis",
                    "symbol_class",
                    "unit",
                    "equipment",
                    "material",
                    "labor_hours",
                    "subcontract",
                    "source",
                )
            },
            quantity=format(c.quantity, "f"),
            hours=format(c.hours.normalize(), "f"),
            equipment_total=str(c.equipment),
            material_total=str(c.material),
            labor_total=str(c.labor),
            subcontract_total=str(c.subcontract),
            total=str(c.total),
        )
        for c in costs.lines
    ]
    totals = TotalsOut(
        **{k: str(v) for k, v in costs.parts.items()},
        direct=str(costs.direct),
        tax=str(costs.tax),
        escalation=str(costs.escalation),
        contingency=str(costs.contingency),
        markup=str(costs.markup),
        total=str(costs.total),
        hours=format(costs.hours.normalize(), "f"),
    )
    return EstimateDetail(
        **_row(estimate, str(costs.total)).model_dump(),
        rates=Rates(**{**RATES, **estimate.rates}),
        notes=estimate.notes,
        lines=lines,
        totals=totals,
        warnings=_warnings(estimate, now, costs),
        levels=[LevelOut(level=k, total=str(v)) for k, v in sorted(costs.levels.items(), key=lambda i: natural(i[0]))],
    )


def _row(estimate: Estimate, total: str) -> EstimateOut:
    return EstimateOut(
        **{k: getattr(estimate, k) for k in ("id", "project_id", "name", "status", "created_at", "approved_at")},
        total=total,
        created_by=UserRef.model_validate(estimate.created_by),
        approved_by=UserRef.model_validate(estimate.approved_by) if estimate.approved_by else None,
    )


@router.get("/estimates", response_model=list[EstimateOut])
def estimates(project_id: str, ctx: CtxDep):
    ctx.project(project_id, Perm.ESTIMATE_MANAGE)
    accepted = current(ctx.db, project_id).accepted()
    rows = ctx.db.scalars(
        select(Estimate).where(Estimate.project_id == project_id).order_by(Estimate.created_at.desc())
    )
    return [_row(e, str(calculate(e, accepted).total)) for e in rows]


def _write(estimate: Estimate, body: EstimateIn) -> None:
    for line in body.lines:
        if line.basis == "TAKEOFF" and line.symbol_class not in CLASSES:
            raise invalid("A line counted on drawings needs a kind of equipment.")
    estimate.name, estimate.notes, estimate.rates = body.name, body.notes, body.rates.model_dump()
    estimate.lines = [
        EstimateLine(
            position=n, **{**line.model_dump(), "symbol_class": line.symbol_class if line.basis == "TAKEOFF" else ""}
        )
        for n, line in enumerate(body.lines)
    ]


class NewEstimate(In):
    project_id: str
    name: str = Field(min_length=1, max_length=200)
    copy_of: str | None = None


@router.post("/estimates", response_model=EstimateDetail, status_code=201)
def new_estimate(body: NewEstimate, ctx: CtxDep):
    project = ctx.project(body.project_id, Perm.ESTIMATE_MANAGE)
    estimate = Estimate(project_id=project.id, name=body.name, rates=dict(RATES), created_by_id=ctx.user.id)
    if body.copy_of:
        old = _estimate(ctx, body.copy_of)
        if old.project_id != project.id:
            raise not_found("Estimate")
        estimate.rates, estimate.notes = dict(old.rates), old.notes
        copied = [c.name for c in EstimateLine.__table__.columns if c.name not in {"id", "estimate_id"}]
        estimate.lines = [EstimateLine(**{k: getattr(line, k) for k in copied}) for line in old.lines]
    ctx.db.add(estimate)
    ctx.db.flush()
    ctx.audit(
        "estimate.created", f"Created estimate {estimate.name}", project_id=project.id, target=("ESTIMATE", estimate.id)
    )
    ctx.db.commit()
    return _detail(ctx, estimate)


@router.get("/estimates/{estimate_id}", response_model=EstimateDetail)
def get_estimate(estimate_id: str, ctx: CtxDep):
    return _detail(ctx, _estimate(ctx, estimate_id))


def _draft(ctx: Ctx, estimate_id: str) -> Estimate:
    estimate = _estimate(ctx, estimate_id)
    if estimate.status == "APPROVED":
        raise conflict("An approved estimate cannot be changed. Make a copy instead.", "approved")
    return estimate


@router.put("/estimates/{estimate_id}", response_model=EstimateDetail)
def save_estimate(estimate_id: str, body: EstimateIn, ctx: CtxDep):
    estimate = _draft(ctx, estimate_id)
    _write(estimate, body)
    ctx.audit(
        "estimate.saved",
        f"Changed estimate {estimate.name}",
        project_id=estimate.project_id,
        target=("ESTIMATE", estimate.id),
    )
    ctx.db.commit()
    return _detail(ctx, estimate)


@router.post("/estimates/{estimate_id}/fill", response_model=EstimateDetail)
def fill(estimate_id: str, ctx: CtxDep):
    """Add a line for every accepted count that has none, and give lines without a price the library's price."""
    estimate = _draft(ctx, estimate_id)
    library = _prices(ctx)
    have = {(x.symbol_class, x.level) for x in estimate.lines if x.basis == "TAKEOFF"}
    accepted = current(ctx.db, estimate.project_id).accepted()
    for symbol_class, level in sorted(set(accepted) - have, key=lambda k: (k[0], natural(k[1]))):
        estimate.lines.append(
            EstimateLine(
                position=len(estimate.lines),
                description=class_title(symbol_class),
                level=level,
                basis="TAKEOFF",
                symbol_class=symbol_class,
                quantity="0",
                unit="EA",
                equipment="0",
                material="0",
                labor_hours="0",
                subcontract="0",
                source="",
            )
        )
    for line in estimate.lines:
        price = library.get(line.symbol_class)
        bare = not any(Decimal(getattr(line, k)) for k in ("equipment", "material", "labor_hours", "subcontract"))
        if price and bare:
            for key in ("unit", "equipment", "material", "labor_hours", "subcontract"):
                setattr(line, key, getattr(price, key))
            line.source = f"Price library, {price.updated_at:%Y-%m-%d}. {price.source}"[:300].strip()
    ctx.audit(
        "estimate.saved",
        f"Filled estimate {estimate.name} from accepted counts",
        project_id=estimate.project_id,
        target=("ESTIMATE", estimate.id),
    )
    ctx.db.commit()
    return _detail(ctx, estimate)


class ApproveIn(In):
    warnings_read: bool = False


@router.post("/estimates/{estimate_id}/approve", response_model=EstimateDetail)
def approve(estimate_id: str, body: ApproveIn, ctx: CtxDep):
    """A person takes responsibility. The quantities are fixed from here on, whatever happens to the counts."""
    estimate = _draft(ctx, estimate_id)
    now = current(ctx.db, estimate.project_id)
    costs = calculate(estimate, now.accepted())
    if not costs.lines or not costs.total:
        raise invalid("There is nothing to approve yet.")
    if _warnings(estimate, now, costs) and not body.warnings_read:
        raise conflict("Read the points to check first, then approve.", "warnings")
    for cost in costs.lines:
        cost.line.quantity = format(cost.quantity, "f")
    estimate.status, estimate.approved_by_id, estimate.approved_at = "APPROVED", ctx.user.id, utcnow()
    ctx.audit(
        "estimate.approved",
        f"Approved estimate {estimate.name}: {costs.total}",
        project_id=estimate.project_id,
        target=("ESTIMATE", estimate.id),
    )
    ctx.db.commit()
    ctx.db.refresh(estimate)
    return _detail(ctx, estimate)


@router.delete("/estimates/{estimate_id}", response_model=Ok)
def delete_estimate(estimate_id: str, ctx: CtxDep):
    estimate = _draft(ctx, estimate_id)
    ctx.audit(
        "estimate.deleted",
        f"Deleted draft estimate {estimate.name}",
        project_id=estimate.project_id,
        target=("ESTIMATE", estimate.id),
    )
    ctx.db.delete(estimate)
    ctx.db.commit()
    return Ok()


@router.get("/estimates/{estimate_id}/export", response_class=Response, responses={200: {"content": {XLSX: {}}}})
def export_estimate(estimate_id: str, ctx: CtxDep):
    from app.reports.builder import generated_line

    estimate = _estimate(ctx, estimate_id)
    ctx.project(estimate.project_id, Perm.REPORT_EXPORT)
    now = current(ctx.db, estimate.project_id)
    costs = calculate(estimate, now.accepted())
    items = [i for i in now.items if i.state == "ACCEPTED"]
    body = build(estimate, costs, items, generated_line(ctx), _warnings(estimate, now, costs))
    ctx.audit(
        "estimate.exported",
        f"Exported estimate {estimate.name} as XLSX",
        project_id=estimate.project_id,
        target=("ESTIMATE", estimate.id),
    )
    ctx.db.commit()
    return Response(body, media_type=XLSX, headers={"Content-Disposition": 'attachment; filename="estimate.xlsx"'})
