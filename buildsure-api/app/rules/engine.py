"""Deterministic compliance rules. No model calls are allowed in this package.

Each rule is a pure function of already-extracted readings and versioned parameters. It returns a status
and a plain-language reason. Anything missing, conflicting or unverified returns NEEDS_REVIEW, never PASS.
"""

from dataclasses import dataclass, field
from decimal import Decimal
from enum import StrEnum

from app.extraction.units import show, to_base, to_decimal


class Status(StrEnum):
    PASS = "PASS"  # noqa: S105
    FAIL = "FAIL"
    NEEDS_REVIEW = "NEEDS_REVIEW"
    NOT_APPLICABLE = "NOT_APPLICABLE"


@dataclass(frozen=True)
class Reading:
    """One effective value: as extracted, or as corrected by a person."""

    value: str
    unit: str = ""
    conditions: dict = field(default_factory=dict)
    verified: bool = False

    @property
    def number(self) -> Decimal | None:
        return to_decimal(self.value)

    def base(self) -> Decimal | None:
        number = self.number
        if number is None:
            return None
        return to_base(number, self.unit) if self.unit else number

    def display(self) -> str:
        number = self.number
        text = f"{number:,f}" if number is not None else self.value
        return f"{text} {self.unit}".strip()


@dataclass(frozen=True)
class Conditions:
    """Operating conditions for one unit on one side of the comparison."""

    esp: Reading | None = None
    ambient: Reading | None = None
    entering_air: Reading | None = None


class Issue(StrEnum):
    """Why a finding needs attention. Used to sort and filter the review queue."""

    NONE = ""
    FAILED = "FAILED"
    MISSING = "MISSING"  # a value, unit, condition or document is absent
    CONFLICT = "CONFLICT"  # sources disagree with each other
    UNVERIFIED = "UNVERIFIED"  # the evidence was not confirmed by a second reading
    MATCH = "MATCH"  # it is not certain which unit was submitted
    JUDGEMENT = "JUDGEMENT"  # outside the rule's limits or not comparable


@dataclass(frozen=True)
class Outcome:
    status: Status
    reason: str
    issue: Issue = Issue.NONE


def review(reason: str, issue: Issue = Issue.JUDGEMENT) -> Outcome:
    return Outcome(Status.NEEDS_REVIEW, reason, issue)


def passed(reason: str) -> Outcome:
    return Outcome(Status.PASS, reason)


def failed(reason: str) -> Outcome:
    return Outcome(Status.FAIL, reason, Issue.FAILED)


def overall(statuses: list[Status]) -> Status:
    if Status.FAIL in statuses:
        return Status.FAIL
    if Status.NEEDS_REVIEW in statuses:
        return Status.NEEDS_REVIEW
    return Status.PASS if Status.PASS in statuses else Status.NEEDS_REVIEW


def _amounts(required: Reading, submitted: Reading, *, unit_required: bool) -> tuple[Decimal, Decimal] | Outcome:
    if unit_required and not (required.unit and submitted.unit):
        return review("A unit is missing, so the values cannot be compared.", Issue.MISSING)
    left, right = required.base(), submitted.base()
    if left is None or right is None:
        return review("A value is not a readable number.", Issue.MISSING)
    return left, right


def _percent(params: dict, key: str) -> Decimal:
    return Decimal(str(params[key])) / 100


def _converted(required: Reading, submitted: Reading, base_unit: str, left: Decimal, right: Decimal) -> str:
    if required.unit == submitted.unit:
        return ""
    return f" Compared in {base_unit}: {show(left)} required, {show(right)} submitted."


def _minimum(
    required: Reading, submitted: Reading, params: dict, *, name: str, base_unit: str, unit_required: bool = True
) -> Outcome:
    amounts = _amounts(required, submitted, unit_required=unit_required)
    if isinstance(amounts, Outcome):
        return amounts
    left, right = amounts
    if left <= 0:
        return review(f"The required {name} is not a valid value.", Issue.MISSING)
    note = _converted(required, submitted, base_unit, left, right)
    if right < left * (1 - _percent(params, "under_tolerance_percent")):
        return failed(f"Submitted {name} is below the requirement.{note}")
    limit = params.get("over_review_percent")
    if limit is not None and right > left * (1 + _percent(params, "over_review_percent")):
        return review(f"Submitted {name} is more than {limit}% above the requirement. Check for oversizing.{note}")
    return passed(f"Submitted {name} meets the requirement.{note}")


# --- Condition checks -----------------------------------------------------------------------------


def _airflow_conditions(required: Conditions, submitted: Conditions) -> Outcome | None:
    if required.esp is None or submitted.esp is None:
        side = "schedule" if required.esp is None else "submittal"
        return review(f"The {side} does not state the external static pressure for this airflow.", Issue.MISSING)
    if not (required.esp.verified and submitted.esp.verified):
        return review("The external static pressure for this airflow is not verified.", Issue.UNVERIFIED)
    left, right = required.esp.base(), submitted.esp.base()
    if left is None or right is None or not (required.esp.unit and submitted.esp.unit):
        return review("The external static pressure for this airflow is not readable.", Issue.MISSING)
    if right < left:
        return review("Submitted airflow is rated at a lower external static pressure than required.")
    return None


def _cooling_conditions(required: Conditions, submitted: Conditions) -> Outcome | None:
    for name, left, right in (
        ("outdoor ambient temperature", required.ambient, submitted.ambient),
        ("entering air temperature", required.entering_air, submitted.entering_air),
    ):
        if left is None or right is None:
            side = "schedule" if left is None else "submittal"
            return review(f"The {side} does not state the {name} for this capacity.", Issue.MISSING)
        if not (left.verified and right.verified):
            return review(f"The {name} for this capacity is not verified.", Issue.UNVERIFIED)
        if [to_decimal(p) for p in left.value.split("/")] != [to_decimal(p) for p in right.value.split("/")]:
            return review(f"Capacities are rated at a different {name}: {left.display()} and {right.display()}.")
    return None


# --- Rules ----------------------------------------------------------------------------------------


def check_airflow(req: Reading, sub: Reading, rc: Conditions, sc: Conditions, params: dict) -> Outcome:
    return _airflow_conditions(rc, sc) or _minimum(req, sub, params, name="airflow", base_unit="cfm")


def check_static_pressure(req: Reading, sub: Reading, rc: Conditions, sc: Conditions, params: dict) -> Outcome:
    return _minimum(req, sub, params, name="external static pressure", base_unit="in.wg")


def check_cooling(req: Reading, sub: Reading, rc: Conditions, sc: Conditions, params: dict) -> Outcome:
    return _cooling_conditions(rc, sc) or _minimum(req, sub, params, name="cooling capacity", base_unit="MBH")


def check_heating(req: Reading, sub: Reading, rc: Conditions, sc: Conditions, params: dict) -> Outcome:
    left, right = (r.conditions.get("basis", "UNSTATED") for r in (req, sub))
    if "UNSTATED" in (left, right):
        side = "schedule" if left == "UNSTATED" else "submittal"
        return review(f"The {side} does not say whether heating capacity is input or output.", Issue.MISSING)
    if left != right:
        return review(f"Heating {left.lower()} cannot be compared with heating {right.lower()}.")
    return _minimum(req, sub, params, name=f"heating {left.lower()} capacity", base_unit="MBH")


def check_efficiency(req: Reading, sub: Reading, rc: Conditions, sc: Conditions, params: dict) -> Outcome:
    left, right = req.conditions.get("metric"), sub.conditions.get("metric")
    if not left or left != right:
        return review(f"Different efficiency metrics cannot be compared: {left or 'none'} and {right or 'none'}.")
    return _minimum(req, sub, params, name=left, base_unit=left, unit_required=False)


def check_voltage(req: Reading, sub: Reading, rc: Conditions, sc: Conditions, params: dict) -> Outcome:
    amounts = _amounts(req, sub, unit_required=True)
    if isinstance(amounts, Outcome):
        return amounts
    left, right = amounts
    if left == right:
        return passed("Submitted voltage matches the schedule.")
    # Each group lists the system voltage and the equipment ratings that suit it.
    for system, ratings in params["compatible"].items():
        group = {Decimal(system), *(Decimal(str(r)) for r in ratings)}
        if left in group and right in group:
            return passed(f"{show(right)} V equipment is compatible with a {system} V system.")
    return failed(f"{show(right)} V equipment is not compatible with the scheduled {show(left)} V.")


def check_exact(req: Reading, sub: Reading, rc: Conditions, sc: Conditions, params: dict) -> Outcome:
    amounts = _amounts(req, sub, unit_required=False)
    if isinstance(amounts, Outcome):
        return amounts
    if amounts[0] == amounts[1]:
        return passed("Submitted value matches the schedule.")
    return failed("Submitted value does not match the schedule.")


def check_electrical_limit(req: Reading, sub: Reading, rc: Conditions, sc: Conditions, params: dict) -> Outcome:
    amounts = _amounts(req, sub, unit_required=True)
    if isinstance(amounts, Outcome):
        return amounts
    if amounts[1] > amounts[0]:
        return review("Higher than scheduled. Check wire size, breaker and panel capacity.")
    return passed("At or below the scheduled value.")


def check_maximum(req: Reading, sub: Reading, rc: Conditions, sc: Conditions, params: dict) -> Outcome:
    amounts = _amounts(req, sub, unit_required=True)
    if isinstance(amounts, Outcome):
        return amounts
    left, right = amounts
    note = _converted(req, sub, "lb or in", left, right)
    if right > left * (1 + _percent(params, "over_tolerance_percent")):
        return failed(f"Exceeds the scheduled limit. Check structure, curb and clearance.{note}")
    return passed(f"Within the scheduled limit.{note}")


def check_refrigerant(req: Reading, sub: Reading, rc: Conditions, sc: Conditions, params: dict) -> Outcome:
    left, right = req.value.upper(), sub.value.upper()
    if left == right:
        return passed("Submitted refrigerant matches the requirement.")
    if right in params.get("approved_alternatives", {}).get(left, []):
        return passed(f"{right} is an approved alternative to {left}.")
    return failed(f"{right} was submitted, but {left} is required.")


CHECKS = {
    "AIRFLOW": check_airflow,
    "ESP": check_static_pressure,
    "COOLING_TOTAL": check_cooling,
    "COOLING_SENSIBLE": check_cooling,
    "HEATING_CAPACITY": check_heating,
    "EFFICIENCY": check_efficiency,
    "VOLTAGE": check_voltage,
    "PHASE": check_exact,
    "FREQUENCY": check_exact,
    "MCA": check_electrical_limit,
    "MOCP": check_electrical_limit,
    "WEIGHT": check_maximum,
    "LENGTH": check_maximum,
    "WIDTH": check_maximum,
    "HEIGHT": check_maximum,
    "REFRIGERANT": check_refrigerant,
}


def distinct(readings: list[Reading]) -> list[Reading]:
    """Readings that differ in value or basis. The same value printed twice is not a conflict."""
    unique: list[Reading] = []
    for reading in readings:
        same = any(
            (u.base() == reading.base() if reading.number is not None else u.value.upper() == reading.value.upper())
            and all(u.conditions.get(k) == reading.conditions.get(k) for k in ("metric", "basis"))
            for u in unique
        )
        if not same:
            unique.append(reading)
    return unique


def evaluate(
    prop: str,
    required: list[Reading],
    specified: list[Reading],
    submitted: list[Reading],
    required_conditions: Conditions,
    submitted_conditions: Conditions,
    params: dict,
) -> Outcome:
    """Apply the checks common to every property, then the property's own rule."""
    if not required and not specified:
        return Outcome(Status.NOT_APPLICABLE, "Neither the schedule nor the specification states a requirement.")
    sources = distinct(required + specified)
    if len(sources) > 1:
        same_source = len(distinct(required)) > 1 or len(distinct(specified)) > 1
        where = "The project documents state" if same_source else "The schedule and specification state"
        return review(f"{where} different requirements: {', '.join(r.display() for r in sources)}.", Issue.CONFLICT)
    if not submitted:
        return review("The submittal does not state this value.", Issue.MISSING)
    if len(offers := distinct(submitted)) > 1:
        return review(
            f"The submittal states different values: {', '.join(r.display() for r in offers)}.", Issue.CONFLICT
        )
    if not all(r.verified for r in required + specified + submitted):
        return review(
            "The evidence is not verified. Check the source and confirm or correct the value.", Issue.UNVERIFIED
        )
    return CHECKS[prop]((required or specified)[0], submitted[0], required_conditions, submitted_conditions, params)
