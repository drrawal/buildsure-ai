from datetime import date
from typing import Literal

from fastapi import APIRouter
from pydantic import Field
from sqlalchemy import select

from app.agents.hvac_compliance_agent.agent import review_submittal
from app.compliance.queries import (
    FINDING_LOAD,
    FindingOut,
    ValueOut,
    current_findings,
    finding_out,
    unresolved,
    value_out,
)
from app.compliance.service import OFFICIAL, SETTLED, check_ready, submittals_using
from app.compliance.values import effective
from app.core.context import CtxDep
from app.core.db import utcnow
from app.core.errors import conflict, invalid, not_found
from app.core.permissions import Perm
from app.core.schemas import In, Out, UserRef
from app.extraction.properties import PROPERTIES
from app.extraction.units import UNITS, to_base, to_decimal
from app.models import Decision, ExtractedValue, Finding, FindingEvidence, Submittal, ValueCorrection
from app.submittals.router import SubmittalOut, submittal_outs

router = APIRouter(tags=["compliance"])


class EvaluateIn(In):
    submittal_id: str


class ResultsOut(Out):
    submittal: SubmittalOut
    findings: list[FindingOut]
    unresolved_count: int


def _results(ctx: CtxDep, submittal: Submittal) -> ResultsOut:
    findings = current_findings(ctx.db, [submittal.id])
    return ResultsOut(
        submittal=submittal_outs(ctx, [submittal])[0],
        findings=[finding_out(f) for f in findings],
        unresolved_count=len(unresolved(findings)),
    )


@router.post("/compliance/evaluate", response_model=ResultsOut)
def evaluate(body: EvaluateIn, ctx: CtxDep):
    """Run the rules again. POST, not GET, because it records a new run."""
    submittal = ctx.submittal(body.submittal_id, Perm.COMPLIANCE_RUN)
    if submittal.status in {"DRAFT", "PROCESSING"} or submittal.status in OFFICIAL:
        raise conflict("The review can run only on a submittal that is submitted and has no official decision.")
    if not check_ready(submittal):
        raise conflict("Some documents are still being processed.", "processing")
    review_submittal(ctx.db, submittal, ctx.user.id, "EVALUATE")
    ctx.audit("compliance.evaluated", f"Ran the compliance rules on {submittal.number}",
              project_id=submittal.project_id, target=("SUBMITTAL", submittal.id))  # fmt: skip
    ctx.db.commit()
    return _results(ctx, submittal)


@router.get("/compliance/results", response_model=ResultsOut)
def results(submittal_id: str, ctx: CtxDep):
    return _results(ctx, ctx.submittal(submittal_id))


def _finding(ctx: CtxDep, finding_id: str, perm: Perm | None = None) -> Finding:
    finding = ctx.db.scalar(select(Finding).where(Finding.id == finding_id).options(*FINDING_LOAD))
    if finding is None:
        raise not_found("Finding")
    ctx.submittal(finding.submittal_id, perm)
    return finding


@router.get("/compliance/findings/{finding_id}/history", response_model=list[FindingOut])
def finding_history(finding_id: str, ctx: CtxDep):
    """Every version of this finding, newest first. The newest one may have replaced the one asked for."""
    finding = _finding(ctx, finding_id)
    while newer := ctx.db.scalar(select(Finding).where(Finding.previous_id == finding.id)):
        finding = newer
    chain = [finding]
    while chain[-1].previous_id:
        chain.append(ctx.db.get(Finding, chain[-1].previous_id))
    return [finding_out(f) for f in chain]


# --- Evidence and corrections ---------------------------------------------------------------------


class EvidenceDetail(Out):
    value: ValueOut
    project_id: str
    findings: list[FindingOut]


def _value(ctx: CtxDep, value_id: str, perm: Perm | None = None) -> ExtractedValue:
    value = ctx.db.get(ExtractedValue, value_id)
    if value is None:
        raise not_found("Extracted value")
    ctx.revision(value.revision_id, perm)
    return value


@router.get("/evidence/{value_id}", response_model=EvidenceDetail)
def get_evidence(value_id: str, ctx: CtxDep):
    value = _value(ctx, value_id)
    findings = ctx.db.scalars(
        select(Finding)
        .join(FindingEvidence)
        .where(FindingEvidence.value_id == value.id, Finding.is_current)
        .distinct()
        .options(*FINDING_LOAD)
    )
    return EvidenceDetail(
        value=value_out(value),
        project_id=value.revision.document.project_id,
        findings=[finding_out(f) for f in findings],
    )


class CorrectionIn(In):
    value: str = Field(min_length=1, max_length=200)
    unit: str = ""
    conditions: dict[str, str] | None = None  # omitted: keep the conditions as they are
    reason: str = Field(min_length=3, max_length=1000)


def _check_correction(value: ExtractedValue, body: CorrectionIn) -> str:
    """Return the cleaned value, or raise when it cannot be used by a rule."""
    prop = PROPERTIES[value.property]
    if not prop.correctable:
        raise invalid("This value cannot be corrected here. Use equipment matching instead.")
    if body.unit and body.unit not in UNITS:
        raise invalid("Unknown unit.", {"unit": "Unknown"})
    if prop.dimension and (body.unit not in UNITS or UNITS[body.unit][0] != prop.dimension):
        raise invalid(f"Choose a unit that fits {prop.label.lower()}.", {"unit": "Does not fit this property"})
    if not prop.dimension and body.unit:
        raise invalid(f"{prop.label} has no unit.", {"unit": "Leave empty"})
    if body.conditions is not None and set(body.conditions) - {"metric", "basis", "esp", "esp_unit"}:
        raise invalid("Unknown operating condition.")
    if value.property == "ENTERING_AIR":
        parts = [to_decimal(p) for p in body.value.split("/")]
        if len(parts) != 2 or None in parts:
            raise invalid("Enter dry bulb and wet bulb, such as 80/67.", {"value": "Use the form 80/67"})
        return "/".join(p.strip() for p in body.value.split("/"))
    if prop.plausible is None:
        return body.value
    number = to_decimal(body.value)
    if number is None:
        raise invalid("Enter a number.", {"value": "Not a number"})
    base = to_base(number, body.unit) if prop.dimension else number
    low, high = prop.plausible
    if not low <= base <= high:
        raise invalid("That value is outside the range expected for this property.", {"value": "Out of range"})
    return body.value.replace(",", "")


@router.post("/evidence/{value_id}/corrections", response_model=EvidenceDetail)
def correct_value(value_id: str, body: CorrectionIn, ctx: CtxDep):
    """Correct a value, or confirm it by sending it unchanged. Affected reviews run again."""
    value = _value(ctx, value_id, Perm.VALUE_CORRECT)
    if value.revision.document.purged_at or not value.revision.pages:
        raise conflict("This document's content was permanently deleted.")
    if value.revision.status not in SETTLED:
        raise conflict("This document is still being processed.")
    now = effective(value)
    cleaned = _check_correction(value, body)
    ctx.db.add(
        ValueCorrection(
            value_id=value.id, user_id=ctx.user.id, reason=body.reason,
            old_value=now.value, old_unit=now.unit, old_conditions=now.conditions,
            new_value=cleaned, new_unit=body.unit,
            new_conditions=now.conditions if body.conditions is None else body.conditions,
        )
    )  # fmt: skip
    ctx.db.flush()
    ctx.db.refresh(value)
    changed = (now.value, now.unit) != (cleaned, body.unit)
    project_id = value.revision.document.project_id
    # Finished reviews keep the values they were decided on.
    for submittal in submittals_using(ctx.db, value.revision_id):
        if submittal.status in {"AI_REVIEW_COMPLETE", "PENDING_HUMAN_REVIEW"}:
            review_submittal(ctx.db, submittal, ctx.user.id, "VALUE_CORRECTED")
    label = PROPERTIES[value.property].label.lower()
    where = f" for {value.equipment_tag}" if value.equipment_tag else ""
    ctx.audit("value.corrected" if changed else "value.confirmed",
              f"{'Corrected' if changed else 'Confirmed'} {label}{where} in {value.revision.document.title}",
              project_id=project_id, target=("VALUE", value.id))  # fmt: skip
    ctx.db.commit()
    return get_evidence(value.id, ctx)


# --- Review queue and decisions -------------------------------------------------------------------


class QueueItem(Out):
    finding: FindingOut
    submittal_id: str
    submittal_number: str
    submittal_title: str
    project_id: str
    project_name: str
    priority: Literal["LOW", "NORMAL", "HIGH"]
    reviewer: UserRef | None
    due_date: date | None
    overdue: bool


@router.get("/reviews", response_model=list[QueueItem])
def review_queue(ctx: CtxDep, project_id: str | None = None):
    """Every failed or uncertain finding that still needs a person's decision."""
    submittals = {
        s.id: s
        for s in ctx.db.scalars(
            select(Submittal).where(
                Submittal.project_id.in_(ctx.project_ids(project_id)),
                Submittal.status.in_(["AI_REVIEW_COMPLETE", "PENDING_HUMAN_REVIEW"]),
            )
        )
    }
    today = utcnow().date()
    items = []
    for finding in unresolved(current_findings(ctx.db, list(submittals))):
        s = submittals[finding.submittal_id]
        items.append(
            QueueItem(
                finding=finding_out(finding), submittal_id=s.id, submittal_number=s.number,
                submittal_title=s.title, project_id=s.project_id, project_name=s.project.name,
                priority=s.priority, reviewer=UserRef.model_validate(s.reviewer) if s.reviewer else None,
                due_date=s.due_date, overdue=bool(s.due_date and s.due_date < today),
            )
        )  # fmt: skip
    return items


class DecisionIn(In):
    action: Literal["ACCEPT", "REJECT", "CLARIFY", "DEFER"]
    comment: str = Field(default="", max_length=5000)


@router.post("/reviews/{finding_id}/decision", response_model=FindingOut)
def decide(finding_id: str, body: DecisionIn, ctx: CtxDep):
    """Record a reviewer's decision on one exact finding version. This is not an engineering approval."""
    finding = _finding(ctx, finding_id, Perm.FINDING_DECIDE)
    submittal = finding.submittal
    if not finding.is_current:
        raise conflict("This finding was just checked again. Look at the newest version, then decide.", "stale_finding")
    if submittal.status not in {"AI_REVIEW_COMPLETE", "PENDING_HUMAN_REVIEW"}:
        raise conflict("This submittal is not open for review.")
    needs_reason = body.action in {"REJECT", "CLARIFY"} or (
        body.action == "ACCEPT" and finding.status == "NEEDS_REVIEW"
    )
    if needs_reason and not body.comment:
        raise invalid("Explain this decision.", {"comment": "Required"})
    ctx.db.add(Decision(finding_id=finding.id, user_id=ctx.user.id, action=body.action, comment=body.comment))
    if submittal.status == "AI_REVIEW_COMPLETE":
        submittal.status = "PENDING_HUMAN_REVIEW"
    if body.action == "CLARIFY":
        ctx.notify(submittal.created_by_id, "clarification", f"Clarification requested on {submittal.number}",
                   f"/submittals/{submittal.id}/review?finding={finding.id}")  # fmt: skip
    words = {"ACCEPT": "Accepted", "REJECT": "Rejected", "CLARIFY": "Asked for clarification on", "DEFER": "Deferred"}
    ctx.audit("finding.decided", f"{words[body.action]} a finding on {submittal.number}",
              project_id=submittal.project_id, target=("FINDING", finding.id))  # fmt: skip
    ctx.db.commit()
    ctx.db.refresh(finding)
    return finding_out(finding)
