"""Estimate arithmetic: plain decimals, one fixed order, rounded to cents. The spreadsheet repeats it with formulas."""

from collections import Counter
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

from app.models import Estimate, EstimateLine

RATES = {
    "labor_rate": "0",
    "tax_percent": "0",
    "escalation_percent": "0",
    "contingency_percent": "0",
    "markup_percent": "0",
}
PARTS = ("equipment", "material", "labor", "subcontract")


def cents(value: Decimal) -> Decimal:
    return value.quantize(Decimal("0.01"), ROUND_HALF_UP)


@dataclass
class LineCost:
    line: EstimateLine
    quantity: Decimal
    hours: Decimal
    equipment: Decimal
    material: Decimal
    labor: Decimal
    subcontract: Decimal

    @property
    def total(self) -> Decimal:
        return self.equipment + self.material + self.labor + self.subcontract

    @property
    def priced(self) -> bool:
        return any(Decimal(getattr(self.line, k)) for k in ("equipment", "material", "labor_hours", "subcontract"))


@dataclass
class Costs:
    lines: list[LineCost]
    parts: dict[str, Decimal]
    levels: dict[str, Decimal]
    hours: Decimal
    direct: Decimal
    tax: Decimal
    escalation: Decimal
    contingency: Decimal
    markup: Decimal
    total: Decimal


def quantity(line: EstimateLine, accepted: Counter, *, frozen: bool) -> Decimal:
    if line.basis == "TAKEOFF" and not frozen:
        return Decimal(accepted[line.symbol_class, line.level])
    return Decimal(line.quantity)


def calculate(estimate: Estimate, accepted: Counter) -> Costs:
    rates = {k: Decimal(estimate.rates.get(k, v)) for k, v in RATES.items()}
    frozen = estimate.status == "APPROVED"
    lines = []
    for line in estimate.lines:
        q = quantity(line, accepted, frozen=frozen)
        hours = q * Decimal(line.labor_hours)
        lines.append(
            LineCost(
                line,
                q,
                hours,
                cents(q * Decimal(line.equipment)),
                cents(q * Decimal(line.material)),
                cents(hours * rates["labor_rate"]),
                cents(q * Decimal(line.subcontract)),
            )
        )
    zero = Decimal("0.00")
    parts = {p: sum((getattr(c, p) for c in lines), zero) for p in PARTS}
    levels: dict[str, Decimal] = {}
    for cost in lines:
        levels[cost.line.level] = levels.get(cost.line.level, zero) + cost.total
    direct = sum(parts.values(), zero)
    tax = cents((parts["equipment"] + parts["material"]) * rates["tax_percent"] / 100)
    escalation = cents((direct + tax) * rates["escalation_percent"] / 100)
    contingency = cents((direct + tax + escalation) * rates["contingency_percent"] / 100)
    markup = cents((direct + tax + escalation + contingency) * rates["markup_percent"] / 100)
    return Costs(
        lines,
        parts,
        levels,
        sum((c.hours for c in lines), Decimal(0)),
        direct,
        tax,
        escalation,
        contingency,
        markup,
        direct + tax + escalation + contingency + markup,
    )
