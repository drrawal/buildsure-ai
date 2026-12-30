"""Built-in rules and their starting parameters.

These parameters are proposals. A mechanical domain expert must approve each version before it is used on
real projects; until then findings are marked provisional (or NEEDS_REVIEW in production).
"""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import RuleVersion

_UNDER = {"under_tolerance_percent": 0}
_OVER = {"over_tolerance_percent": 0}

# rule_id, property, title, description, params
BUILT_IN: list[tuple[str, str, str, str, dict]] = [
    ("HVAC-TAG", "EQUIPMENT_TAG", "Equipment tag",
     "Every scheduled unit must be matched to a submitted unit. Uncertain matches need confirmation.", {}),
    ("HVAC-AIRFLOW", "AIRFLOW", "Supply airflow",
     "Submitted airflow must meet the requirement at the same or higher external static pressure.",
     {**_UNDER, "over_review_percent": 10}),
    ("HVAC-ESP", "ESP", "External static pressure",
     "Submitted external static pressure must meet the requirement. Confirm which component losses are included.",
     {**_UNDER}),
    ("HVAC-COOL-TOTAL", "COOLING_TOTAL", "Total cooling capacity",
     "Submitted capacity must meet the requirement at the same entering air and ambient temperatures.",
     {**_UNDER, "over_review_percent": 15}),
    ("HVAC-COOL-SENSIBLE", "COOLING_SENSIBLE", "Sensible cooling capacity",
     "Submitted capacity must meet the requirement at the same entering air and ambient temperatures.",
     {**_UNDER, "over_review_percent": 15}),
    ("HVAC-HEAT", "HEATING_CAPACITY", "Heating capacity",
     "Submitted capacity must meet the requirement. Input and output capacity are never compared.",
     {**_UNDER, "over_review_percent": 25}),
    ("HVAC-EFFICIENCY", "EFFICIENCY", "Efficiency",
     "Submitted efficiency must meet the requirement, using the same metric.", {**_UNDER}),
    ("HVAC-VOLTAGE", "VOLTAGE", "Voltage",
     "Equipment voltage must suit the scheduled system voltage, using the approved table.",
     {"compatible": {"120": [115], "208": [200], "240": [230], "480": [460], "600": [575]}}),
    ("HVAC-PHASE", "PHASE", "Phase", "Submitted phase must match the schedule.", {}),
    ("HVAC-FREQUENCY", "FREQUENCY", "Frequency", "Submitted frequency must match the schedule.", {}),
    ("HVAC-MCA", "MCA", "Minimum circuit ampacity",
     "An increase over the schedule is sent to review because it may affect wiring.", {}),
    ("HVAC-MOCP", "MOCP", "Maximum overcurrent protection",
     "An increase over the schedule is sent to review because it may affect breakers.", {}),
    ("HVAC-WEIGHT", "WEIGHT", "Operating weight", "Submitted weight must be within the scheduled limit.", {**_OVER}),
    ("HVAC-LENGTH", "LENGTH", "Length", "Submitted length must be within the scheduled limit.", {**_OVER}),
    ("HVAC-WIDTH", "WIDTH", "Width", "Submitted width must be within the scheduled limit.", {**_OVER}),
    ("HVAC-HEIGHT", "HEIGHT", "Height", "Submitted height must be within the scheduled limit.", {**_OVER}),
    ("HVAC-REFRIGERANT", "REFRIGERANT", "Refrigerant",
     "Submitted refrigerant must match the requirement or an approved alternative.", {"approved_alternatives": {}}),
    ("HVAC-DOCUMENTS", "REQUIRED_DOCUMENT", "Required documents",
     "Each document listed in the specification must be present. Presence does not prove the content is correct.", {}),
]  # fmt: skip


def install_rules(db: Session, organization_id: str) -> None:
    """Add any built-in rule that is not in the database yet."""
    known = set(db.scalars(select(RuleVersion.rule_id).where(RuleVersion.organization_id == organization_id)))
    for rule_id, prop, title, description, params in BUILT_IN:
        if rule_id not in known:
            db.add(
                RuleVersion(
                    organization_id=organization_id, rule_id=rule_id, version=1, property=prop, title=title,
                    description=description,
                    params=params, change_reason="Starting proposal",
                )
            )  # fmt: skip


def active_rules(db: Session, organization_id: str) -> dict[str, RuleVersion]:
    query = select(RuleVersion).where(RuleVersion.organization_id == organization_id, RuleVersion.is_active)
    return {rule.property: rule for rule in db.scalars(query)}
