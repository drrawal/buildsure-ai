from decimal import Decimal

import pytest

from app.extraction.units import find_unit, numbers, show, to_base
from app.rules.engine import Conditions, Reading, Status, evaluate, overall
from app.rules.registry import BUILT_IN

PARAMS = {prop: params for _, prop, _, _, params in BUILT_IN}


def r(value, unit="", verified=True, **conditions):
    return Reading(value, unit, conditions, verified)


ESP = Conditions(esp=r("1.5", "in.wg"))
RATED = Conditions(ambient=r("95", "F"), entering_air=r("80/67", "F"))
NONE = Conditions()


def run(prop, required, submitted, rc=NONE, sc=NONE, specified=(), params=None):
    listed = lambda x: x if isinstance(x, list) else [x] if x else []  # noqa: E731
    return evaluate(prop, listed(required), list(specified), listed(submitted), rc, sc, params or PARAMS[prop])


@pytest.mark.parametrize(
    ("prop", "required", "submitted", "conditions", "status"),
    [
        ("AIRFLOW", r("5000", "cfm"), r("4800", "cfm"), ESP, "FAIL"),
        ("AIRFLOW", r("5000", "cfm"), r("4999.99", "cfm"), ESP, "FAIL"),
        ("AIRFLOW", r("5000", "cfm"), r("5000", "cfm"), ESP, "PASS"),
        ("AIRFLOW", r("5000", "cfm"), r("5500", "cfm"), ESP, "PASS"),
        ("AIRFLOW", r("5000", "cfm"), r("5501", "cfm"), ESP, "NEEDS_REVIEW"),
        ("AIRFLOW", r("5000", "cfm"), r("5000", ""), ESP, "NEEDS_REVIEW"),
        ("AIRFLOW", r("0", "cfm"), r("5000", "cfm"), ESP, "NEEDS_REVIEW"),
        ("ESP", r("1.5", "in.wg"), r("1.25", "in.wg"), NONE, "FAIL"),
        ("COOLING_TOTAL", r("180", "MBH"), r("15", "ton"), RATED, "PASS"),
        ("COOLING_TOTAL", r("181", "MBH"), r("15", "ton"), RATED, "FAIL"),
        ("COOLING_TOTAL", r("180", "MBH"), r("180", "MBH"), NONE, "NEEDS_REVIEW"),
        ("HEATING_CAPACITY", r("200", "MBH", basis="OUTPUT"), r("200", "MBH", basis="OUTPUT"), NONE, "PASS"),
        ("HEATING_CAPACITY", r("200", "MBH", basis="OUTPUT"), r("250", "MBH", basis="INPUT"), NONE, "NEEDS_REVIEW"),
        ("HEATING_CAPACITY", r("200", "MBH", basis="UNSTATED"), r("200", "MBH", basis="OUTPUT"), NONE, "NEEDS_REVIEW"),
        ("EFFICIENCY", r("14.6", metric="IEER"), r("14.6", metric="IEER"), NONE, "PASS"),
        ("EFFICIENCY", r("14.6", metric="IEER"), r("14.5", metric="IEER"), NONE, "FAIL"),
        ("EFFICIENCY", r("11", metric="EER"), r("15", metric="IEER"), NONE, "NEEDS_REVIEW"),
        ("VOLTAGE", r("480", "V"), r("460", "V"), NONE, "PASS"),
        ("VOLTAGE", r("208", "V"), r("460", "V"), NONE, "FAIL"),
        ("VOLTAGE", r("208", "V"), r("230", "V"), NONE, "FAIL"),
        ("PHASE", r("3"), r("1"), NONE, "FAIL"),
        ("FREQUENCY", r("60", "Hz"), r("60", "Hz"), NONE, "PASS"),
        ("MCA", r("40", "A"), r("41", "A"), NONE, "NEEDS_REVIEW"),
        ("MOCP", r("50", "A"), r("50", "A"), NONE, "PASS"),
        ("WEIGHT", r("2200", "lb"), r("998", "kg"), NONE, "FAIL"),
        ("WEIGHT", r("2200", "lb"), r("997", "kg"), NONE, "PASS"),
        ("LENGTH", r("100", "in"), r("9", "ft"), NONE, "FAIL"),
        ("REFRIGERANT", r("R-454B"), r("R-454B"), NONE, "PASS"),
        ("REFRIGERANT", r("R-454B"), r("R-410A"), NONE, "FAIL"),
    ],
)
def test_outcomes(prop, required, submitted, conditions, status):
    assert run(prop, required, submitted, conditions, conditions).status == status


def test_airflow_at_lower_static_pressure_is_not_passed():
    low = Conditions(esp=r("1.0", "in.wg"))
    assert run("AIRFLOW", r("5000", "cfm"), r("6000", "cfm"), ESP, low).status is Status.NEEDS_REVIEW


def test_cooling_at_a_different_ambient_is_not_compared():
    hot = Conditions(ambient=r("105", "F"), entering_air=r("80/67", "F"))
    assert run("COOLING_TOTAL", r("180", "MBH"), r("190", "MBH"), RATED, hot).status is Status.NEEDS_REVIEW


@pytest.mark.parametrize("prop", [p for p in PARAMS if p not in {"EQUIPMENT_TAG", "REQUIRED_DOCUMENT"}])
def test_uncertain_input_never_passes(prop):
    """For every rule: missing, unverified, unreadable or conflicting data must not return PASS."""
    unit = {"AIRFLOW": "cfm", "ESP": "in.wg", "VOLTAGE": "V", "FREQUENCY": "Hz", "MCA": "A", "MOCP": "A",
            "WEIGHT": "lb", "LENGTH": "in", "WIDTH": "in", "HEIGHT": "in", "COOLING_TOTAL": "MBH",
            "COOLING_SENSIBLE": "MBH", "HEATING_CAPACITY": "MBH"}.get(prop, "")  # fmt: skip
    text = "R-32" if prop == "REFRIGERANT" else "60"
    extra = {"EFFICIENCY": {"metric": "IEER"}, "HEATING_CAPACITY": {"basis": "OUTPUT"}}.get(prop, {})
    both = Conditions(ESP.esp, RATED.ambient, RATED.entering_air)
    good = r(text, unit, **extra)
    other = r("R-410A" if prop == "REFRIGERANT" else "61", unit, **extra)
    unverified = r(text, unit, False, **extra)

    assert run(prop, good, good, both, both).status is Status.PASS  # the cases below differ only in one way
    assert run(prop, good, None, both, both).status is Status.NEEDS_REVIEW
    assert run(prop, good, unverified, both, both).status is Status.NEEDS_REVIEW
    assert run(prop, unverified, good, both, both).status is Status.NEEDS_REVIEW
    assert run(prop, good, [good, other], both, both).status is Status.NEEDS_REVIEW
    assert run(prop, good, good, both, both, specified=[other]).status is Status.NEEDS_REVIEW
    assert run(prop, None, good, both, both).status is Status.NOT_APPLICABLE
    if prop != "REFRIGERANT":
        assert run(prop, good, r("n/a", unit, **extra), both, both).status is Status.NEEDS_REVIEW


def test_unverified_operating_condition_blocks_a_pass():
    doubtful = Conditions(esp=r("1.5", "in.wg", False))
    assert run("AIRFLOW", r("5000", "cfm"), r("5000", "cfm"), ESP, doubtful).status is Status.NEEDS_REVIEW


@pytest.mark.parametrize(
    ("statuses", "expected"),
    [
        (["PASS", "NEEDS_REVIEW", "FAIL"], "FAIL"),
        (["PASS", "NEEDS_REVIEW"], "NEEDS_REVIEW"),
        (["PASS", "NOT_APPLICABLE"], "PASS"),
        (["NOT_APPLICABLE"], "NEEDS_REVIEW"),
        ([], "NEEDS_REVIEW"),
    ],
)
def test_overall(statuses, expected):
    assert overall([Status(s) for s in statuses]) == expected


def test_units():
    assert to_base(Decimal(15), "ton") == 180
    assert to_base(Decimal(1), "furlong") is None
    assert numbers("4,800 CFM @ 1.5 in. w.g.") == ["4800", "1.5"]
    assert numbers("R-454B, RTU-1") == []
    assert find_unit("1.5 in. w.g.", "pressure") == "in.wg"
    assert find_unit("(IN. W.G.)", "length") in {"", "in"}  # never a pressure unit
    assert find_unit('0.75" w.c.', "pressure") == "in.wg"
    assert show(Decimal("2200.4567")) == "≈2,200.46"
    assert show(Decimal("5000")) == "5,000"
