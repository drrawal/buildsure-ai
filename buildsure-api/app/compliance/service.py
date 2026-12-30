"""Compares a submittal with its project requirements and records findings.

Findings are versioned: evaluating again adds a new finding only where something changed, and links it to
the one it replaces. Decisions stay attached to the exact version the reviewer saw.
"""

import re
from collections import Counter
from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.compliance.values import Effective, current_values, on_schedule_page
from app.core.config import get_settings
from app.core.context import notify
from app.core.errors import conflict
from app.extraction.properties import PROPERTIES, normalize_tag
from app.models import (
    ComplianceRun,
    EquipmentMatch,
    Finding,
    FindingEvidence,
    RuleVersion,
    Submittal,
    SubmittalDocument,
)
from app.rules import engine
from app.rules.engine import Conditions, Outcome, Reading, Status

SETTLED = {"READY", "NEEDS_REVIEW"}
APPROVED = {"APPROVED", "APPROVED_AS_NOTED"}
OFFICIAL = APPROVED | {"REJECTED", "RESUBMISSION_REQUIRED"}
CONDITION_LABELS = {"ESP": "External static pressure", "AMBIENT": "Outdoor ambient", "ENTERING_AIR": "Entering air"}

# Properties that can legitimately appear more than once for a unit, split by this condition.
VARIANT_KEYS = {"EFFICIENCY": "metric", "HEATING_CAPACITY": "basis"}


@dataclass
class Draft:
    tag: str | None
    property: str
    outcome: Outcome
    variant: str = ""
    required: str = ""
    submitted: str = ""
    conditions: dict = field(default_factory=dict)
    evidence: list[tuple[str, Effective]] = field(default_factory=list)

    @property
    def key(self) -> tuple[str | None, str, str]:
        return self.tag, self.property, self.variant


@dataclass
class Sources:
    required: list[Effective]
    specified: list[Effective]
    submitted: list[Effective]


def load_sources(db: Session, submittal: Submittal) -> Sources:
    def values(*roles: str) -> list[Effective]:
        return current_values(db, [d.revision_id for d in submittal.documents if d.role in roles])

    submitted = [v for v in values("PRODUCT_DATA") if not on_schedule_page(v)]
    return Sources(values("SCHEDULE", "DRAWING"), values("SPECIFICATION"), submitted)


def tags_in(values: list[Effective]) -> list[str]:
    return list(dict.fromkeys(v.source.equipment_tag for v in values if v.source.equipment_tag))


def unit_type(tag: str) -> str:
    return re.match(r"[A-Z]*", tag.upper()).group()


def scheduled_units(submittal: Submittal, sources: Sources) -> tuple[list[str], list[str]]:
    """(units to check, units left out). A schedule often lists the whole building; a submittal covers one type."""
    if submittal.equipment_tags:
        return submittal.equipment_tags, []
    scheduled = tags_in(sources.required)
    types = {unit_type(t) for t in tags_in(sources.submitted)}
    inside = [t for t in scheduled if unit_type(t) in types]
    return (inside, [t for t in scheduled if t not in inside]) if inside else (scheduled, [])


def _left_out_draft(tags: list[str]) -> Draft:
    """Leaving units out is a choice a person must see, so it is never silent."""
    shown = ", ".join(tags[:12]) + (f" and {len(tags) - 12} more" if len(tags) > 12 else "")
    outcome = engine.review(
        f"The schedule also lists {shown}. The submittal has no units of these types, so they were not checked. "
        "Accept if they belong to another submittal.", engine.Issue.MISSING
    )  # fmt: skip
    return Draft(None, "EQUIPMENT_TAG", outcome, "left-out", required=f"{len(tags)} more scheduled units")


# --- Equipment matching ---------------------------------------------------------------------------


def update_matches(db: Session, submittal: Submittal, sources: Sources) -> list[EquipmentMatch]:
    scheduled, _ = scheduled_units(submittal, sources)
    offered = tags_in(sources.submitted)
    known = {
        m.scheduled_tag: m
        for m in db.scalars(select(EquipmentMatch).where(EquipmentMatch.submittal_id == submittal.id))
    }
    for tag in set(known) - set(scheduled):
        db.delete(known.pop(tag))
    for tag in scheduled:
        match = known.get(tag)
        if match and match.status == "CONFIRMED" and match.submitted_tag in offered:
            continue
        if match is None:
            match = known[tag] = EquipmentMatch(submittal_id=submittal.id, scheduled_tag=tag)
            db.add(match)
        similar = [o for o in offered if normalize_tag(o) == normalize_tag(tag)]
        match.confirmed_by_id = match.confirmed_at = None
        if tag in offered:
            match.submitted_tag, match.status = tag, "EXACT"
        elif len(similar) == 1:
            match.submitted_tag, match.status = similar[0], "SUGGESTED"
        else:
            match.submitted_tag, match.status = None, "UNMATCHED"
    db.flush()
    return [known[t] for t in scheduled]


def _tag_draft(match: EquipmentMatch, sources: Sources) -> Draft:
    def find(values: list[Effective], tag: str | None) -> list[Effective]:
        return [v for v in values if v.source.property == "EQUIPMENT_TAG" and v.source.equipment_tag == tag][:1]

    required, submitted = find(sources.required, match.scheduled_tag), find(sources.submitted, match.submitted_tag)
    if not required:
        outcome = engine.review(f"{match.scheduled_tag} was not found in the schedule.", engine.Issue.MISSING)
    elif match.status == "UNMATCHED" or not submitted:
        outcome = engine.review(
            f"{match.scheduled_tag} was not found in the submittal. Choose the unit it matches.", engine.Issue.MATCH
        )
    elif match.status == "SUGGESTED":
        outcome = engine.review(
            f"{match.submitted_tag} looks like {match.scheduled_tag}. Confirm the match.", engine.Issue.MATCH
        )
    elif match.status == "CONFIRMED":
        outcome = engine.passed(f"{match.submitted_tag} was matched to {match.scheduled_tag} by a reviewer.")
    elif not (required[0].verified and submitted[0].verified):
        outcome = engine.review(
            "The tag could not be verified. Check the source and confirm the match.", engine.Issue.UNVERIFIED
        )
    else:
        outcome = engine.passed("The submitted tag matches the schedule.")
    return Draft(
        match.scheduled_tag, "EQUIPMENT_TAG", outcome,
        required=match.scheduled_tag, submitted=match.submitted_tag or "",
        evidence=[("REQUIRED", v) for v in required] + [("SUBMITTED", v) for v in submitted],
    )  # fmt: skip


# --- Property checks ------------------------------------------------------------------------------


def _condition(values: list[Effective], prop: str) -> tuple[Reading | None, list[Effective]]:
    """The single stated operating condition. Two different values count as no usable condition."""
    found = [v for v in values if v.source.property == prop]
    if len({(v.reading.base() if v.reading.number is not None else v.value) for v in found}) != 1:
        return None, found
    return found[0].reading, found[:1]


def _conditions(prop: str, own: list[Effective], unit_values: list[Effective]) -> tuple[Conditions, list[Effective]]:
    if prop == "AIRFLOW":
        stated = next((v for v in own if "esp" in v.conditions), None)
        if stated:
            reading = Reading(stated.conditions["esp"], stated.conditions["esp_unit"], {}, stated.verified)
            return Conditions(esp=reading), []
        reading, used = _condition(unit_values, "ESP")
        return Conditions(esp=reading), used
    if prop in {"COOLING_TOTAL", "COOLING_SENSIBLE"}:
        ambient, used_ambient = _condition(unit_values, "AMBIENT")
        entering, used_entering = _condition(unit_values, "ENTERING_AIR")
        return Conditions(ambient=ambient, entering_air=entering), used_ambient + used_entering
    return Conditions(), []


def _show_conditions(conditions: Conditions) -> dict[str, str]:
    pairs = {"ESP": conditions.esp, "AMBIENT": conditions.ambient, "ENTERING_AIR": conditions.entering_air}
    return {CONDITION_LABELS[k]: r.display() for k, r in pairs.items() if r}


def _show(values: list[Effective]) -> str:
    return " / ".join(dict.fromkeys(v.reading.display() for v in values))


def _property_drafts(prop: str, rule: RuleVersion, match: EquipmentMatch, sources: Sources) -> list[Draft]:
    unit_required = [v for v in sources.required if v.source.equipment_tag == match.scheduled_tag]
    unit_submitted = [
        v for v in sources.submitted if match.submitted_tag and v.source.equipment_tag == match.submitted_tag
    ]
    required = [v for v in unit_required if v.source.property == prop]
    specified = [
        v for v in sources.specified
        if v.source.property == prop and v.source.equipment_tag in (None, match.scheduled_tag)
    ]  # fmt: skip
    submitted = [v for v in unit_submitted if v.source.property == prop]

    by = VARIANT_KEYS.get(prop)
    variants = list(dict.fromkeys(v.conditions.get(by, "") for v in required + specified)) if by else [""]
    drafts = []
    for variant in variants or [""]:
        req = [v for v in required if not by or v.conditions.get(by, "") == variant]
        spec = [v for v in specified if not by or v.conditions.get(by, "") == variant]
        # Fall back to every submitted value, so the rule can say that only another metric was given.
        sub = [v for v in submitted if by and v.conditions.get(by, "") == variant] or submitted
        rc, used_required = _conditions(prop, req, unit_required)
        sc, used_submitted = _conditions(prop, sub, unit_submitted)
        outcome = engine.evaluate(
            prop, [v.reading for v in req], [v.reading for v in spec], [v.reading for v in sub], rc, sc, rule.params
        )
        if match.status in {"SUGGESTED", "UNMATCHED"} and outcome.status in {Status.PASS, Status.FAIL}:
            outcome = engine.review(
                f"The equipment match is not confirmed yet. If it is correct: {outcome.reason}", engine.Issue.MATCH
            )
        shown = {"required": _show_conditions(rc), "submitted": _show_conditions(sc)}
        if by and variant:
            shown[by] = variant
        drafts.append(
            Draft(
                match.scheduled_tag, prop, outcome, variant,
                required=_show(req + spec), submitted=_show(sub), conditions=shown,
                evidence=[("REQUIRED", v) for v in req] + [("SPECIFICATION", v) for v in spec]
                + [("SUBMITTED", v) for v in sub] + [("REQUIRED_CONDITION", v) for v in used_required]
                + [("SUBMITTED_CONDITION", v) for v in used_submitted],
            )
        )  # fmt: skip
    return drafts


def _document_key(text: str) -> str:
    return " ".join(w.rstrip("s") for w in re.findall(r"[a-z0-9]+", text.lower()))


def _document_drafts(sources: Sources) -> list[Draft]:
    headings = [v for v in sources.submitted if v.source.property == "DOCUMENT_HEADING"]
    drafts = []
    for need in (v for v in sources.specified if v.source.property == "REQUIRED_DOCUMENT"):
        wanted = _document_key(need.value)
        found = [h for h in headings if wanted and wanted in _document_key(h.value)][:1]
        if not found:
            outcome = engine.review("No heading for this document was found in the submittal.", engine.Issue.MISSING)
        elif not (need.verified and found[0].verified):
            outcome = engine.review("The evidence is not verified. Check the source.", engine.Issue.UNVERIFIED)
        else:
            outcome = engine.passed("Present in the submittal. Its content has not been checked.")
        drafts.append(
            Draft(
                None, "REQUIRED_DOCUMENT", outcome, need.value, required=need.value,
                submitted=found[0].value if found else "",
                evidence=[("SPECIFICATION", need)] + [("SUBMITTED", h) for h in found],
            )
        )  # fmt: skip
    return drafts


# --- Recording ------------------------------------------------------------------------------------


def check_ready(submittal: Submittal) -> bool:
    """Raise when a required document is missing; return False while documents are still processing."""
    roles = {d.role for d in submittal.documents}
    if not roles & {"SCHEDULE", "DRAWING"}:
        raise conflict("Attach the equipment schedule before running the review.", "missing_schedule")
    if "PRODUCT_DATA" not in roles:
        raise conflict("Attach the manufacturer's product data before running the review.", "missing_product_data")
    if any(d.revision.document.purged_at for d in submittal.documents):
        raise conflict("An attached document was permanently deleted. Attach a replacement.", "document_purged")
    failed = [d.revision.document.title for d in submittal.documents if d.revision.status == "FAILED"]
    if failed:
        raise conflict(f"Processing failed for: {', '.join(failed)}.", "document_failed")
    return all(d.revision.status in SETTLED for d in submittal.documents)


def draft_findings(
    submittal: Submittal, matches: list[EquipmentMatch], sources: Sources, rules: dict[str, RuleVersion]
) -> list[Draft]:
    """Every check of a submittal, before anything is saved."""
    drafts: list[Draft] = []
    for match in matches:
        drafts.append(_tag_draft(match, sources))
        for prop in engine.CHECKS:
            if prop in rules:
                drafts += _property_drafts(prop, rules[prop], match, sources)
    if left_out := scheduled_units(submittal, sources)[1]:
        drafts.append(_left_out_draft(left_out))
    drafts += _document_drafts(sources)
    return [d for d in {d.key: d for d in drafts}.values() if d.property in rules]


def save_findings(
    db: Session, submittal: Submittal, user_id: str, trigger: str, drafts: list[Draft], rules: dict[str, RuleVersion]
) -> ComplianceRun:
    """Records the results. A finding that did not change keeps its history and its decisions."""
    allow_unapproved = get_settings().allow_unapproved_rules
    current = {
        (f.equipment_tag, f.property, f.variant): f
        for f in db.scalars(
            select(Finding)
            .where(Finding.submittal_id == submittal.id, Finding.is_current)
            .options(selectinload(Finding.evidence))
        )
    }
    run = ComplianceRun(submittal_id=submittal.id, trigger=trigger, overall="", created_by_id=user_id)
    db.add(run)
    db.flush()

    statuses: list[Status] = []
    for draft in drafts:
        rule = rules[draft.property]
        provisional = rule.approved_at is None
        outcome = draft.outcome
        if provisional and not allow_unapproved and outcome.status is not Status.NOT_APPLICABLE:
            outcome = engine.review("This rule has not been approved by a domain expert yet.")
        statuses.append(outcome.status)
        old = current.pop(draft.key, None)
        evidence = {(side, v.source.id) for side, v in draft.evidence}
        if old and (
            old.status == outcome.status
            and old.reason == outcome.reason
            and old.required_value == draft.required
            and old.submitted_value == draft.submitted
            and old.conditions == draft.conditions
            and old.rule_version_id == rule.id
            and old.provisional == provisional
            and {(e.side, e.value_id) for e in old.evidence} == evidence
        ):
            continue
        if old:
            old.is_current = False
        finding = Finding(
            submittal_id=submittal.id, run_id=run.id, previous_id=old.id if old else None,
            equipment_tag=draft.tag, property=draft.property, variant=draft.variant,
            rule_version_id=rule.id, provisional=provisional, status=outcome.status, issue=outcome.issue,
            reason=outcome.reason,
            required_value=draft.required, submitted_value=draft.submitted, conditions=draft.conditions,
        )  # fmt: skip
        finding.evidence = [FindingEvidence(side=side, value_id=vid) for side, vid in sorted(evidence)]
        db.add(finding)
    for stale in current.values():
        stale.is_current = False

    run.overall = engine.overall(statuses)
    run.counts = {s.value: n for s, n in Counter(statuses).items()}
    submittal.status = "PENDING_HUMAN_REVIEW" if submittal.reviewer_id else "AI_REVIEW_COMPLETE"
    db.flush()
    return run


def submittals_using(db: Session, revision_id: str) -> list[Submittal]:
    return list(
        db.scalars(select(Submittal).join(SubmittalDocument).where(SubmittalDocument.revision_id == revision_id))
    )


def notify_review_ready(db: Session, submittal: Submittal) -> None:
    if submittal.reviewer_id:
        notify(
            db, submittal.project.organization_id, submittal.reviewer_id, "review_assigned",
            f"{submittal.number} is ready for your review", f"/submittals/{submittal.id}/review",
        )  # fmt: skip


def property_label(prop: str, variant: str = "") -> str:
    label = PROPERTIES[prop].label
    if prop == "EFFICIENCY" and variant:
        return f"{label} ({variant})"
    if prop == "HEATING_CAPACITY" and variant and variant != "UNSTATED":
        return f"{label} ({variant.lower()})"
    return variant if prop == "REQUIRED_DOCUMENT" and variant else label
