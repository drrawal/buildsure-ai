"""Read-side helpers and response shapes shared by several routers."""

from collections import defaultdict
from datetime import datetime
from typing import Literal

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.compliance.service import property_label
from app.compliance.values import Effective, effective
from app.core.schemas import Out, UserRef
from app.extraction.properties import PROPERTIES
from app.models import (
    Decision,
    Document,
    DocumentRevision,
    ExtractedValue,
    Finding,
    FindingEvidence,
    Submittal,
    SubmittalDocument,
)

FindingStatus = Literal["PASS", "FAIL", "NEEDS_REVIEW", "NOT_APPLICABLE"]
Verification = Literal["VERIFIED", "TEXT_ONLY", "DISAGREEMENT", "UNVERIFIED", "HUMAN_CHECKED"]
RESOLVED = {"ACCEPT", "REJECT"}


class SourceRef(Out):
    document_id: str
    document_title: str
    revision_id: str
    revision_label: str
    page_number: int


class CorrectionOut(Out):
    id: str
    old_value: str
    old_unit: str
    new_value: str
    new_unit: str
    reason: str
    created_at: datetime
    user: UserRef


class ValueOut(Out):
    id: str
    property: str
    property_label: str
    equipment_tag: str | None
    display: str
    value: str
    unit: str
    dimension: str
    conditions: dict[str, str]
    raw_text: str
    source: SourceRef
    bbox: list[float]
    method: str
    model_confidence: float | None
    verification: Verification
    verification_method: str
    verification_detail: str
    corrected: bool
    correctable: bool
    corrections: list[CorrectionOut]


def source_ref(revision: DocumentRevision, page: int) -> SourceRef:
    return SourceRef(
        document_id=revision.document_id,
        document_title=revision.document.title,
        revision_id=revision.id,
        revision_label=revision.label,
        page_number=page,
    )


def value_out(value: ExtractedValue | Effective) -> ValueOut:
    item = value if isinstance(value, Effective) else effective(value)
    source = item.source
    return ValueOut(
        id=source.id,
        property=source.property,
        property_label=property_label(source.property, item.conditions.get("metric", "")),
        equipment_tag=source.equipment_tag,
        display=item.reading.display(),
        value=item.value,
        unit=item.unit,
        dimension=PROPERTIES[source.property].dimension,
        conditions=item.conditions,
        raw_text=source.raw_text,
        source=source_ref(source.revision, source.page_number),
        bbox=source.bbox,
        method=source.method,
        model_confidence=source.model_confidence,
        verification=item.verification,
        verification_method=source.verification_method,
        verification_detail=source.verification_detail,
        corrected=item.corrected,
        correctable=PROPERTIES[source.property].correctable,
        corrections=[CorrectionOut.model_validate(c) for c in source.corrections],
    )


class DecisionOut(Out):
    id: str
    action: Literal["ACCEPT", "REJECT", "CLARIFY", "DEFER"]
    comment: str
    created_at: datetime
    user: UserRef


class EvidenceOut(Out):
    side: Literal["REQUIRED", "SPECIFICATION", "SUBMITTED", "REQUIRED_CONDITION", "SUBMITTED_CONDITION"]
    value: ValueOut


class RuleRef(Out):
    id: str
    rule_id: str
    version: int
    title: str
    description: str


class FindingOut(Out):
    id: str
    submittal_id: str
    equipment_tag: str | None
    property: str
    property_label: str
    status: FindingStatus
    issue: str
    reason: str
    required_value: str
    submitted_value: str
    conditions: dict
    provisional: bool
    is_current: bool
    previous_id: str | None
    rule: RuleRef
    created_at: datetime
    evidence: list[EvidenceOut]
    decisions: list[DecisionOut]
    decision: DecisionOut | None


def finding_out(finding: Finding) -> FindingOut:
    order = ["REQUIRED", "SPECIFICATION", "SUBMITTED", "REQUIRED_CONDITION", "SUBMITTED_CONDITION"]
    decisions = [DecisionOut.model_validate(d) for d in finding.decisions]
    return FindingOut(
        id=finding.id,
        submittal_id=finding.submittal_id,
        equipment_tag=finding.equipment_tag,
        property=finding.property,
        property_label=property_label(finding.property, finding.variant),
        status=finding.status,
        issue=finding.issue,
        reason=finding.reason,
        required_value=finding.required_value,
        submitted_value=finding.submitted_value,
        conditions=finding.conditions,
        provisional=finding.provisional,
        is_current=finding.is_current,
        previous_id=finding.previous_id,
        rule=RuleRef.model_validate(finding.rule_version),
        created_at=finding.created_at,
        evidence=[
            EvidenceOut(side=e.side, value=value_out(e.value))
            for e in sorted(finding.evidence, key=lambda e: order.index(e.side))
        ],
        decisions=decisions,
        decision=decisions[-1] if decisions else None,
    )


FINDING_LOAD = (
    selectinload(Finding.rule_version),
    selectinload(Finding.decisions).selectinload(Decision.user),
    selectinload(Finding.evidence)
    .selectinload(FindingEvidence.value)
    .options(
        selectinload(ExtractedValue.corrections),
        selectinload(ExtractedValue.revision).selectinload(DocumentRevision.document),
    ),
)

_SEVERITY = {"FAIL": 0, "NEEDS_REVIEW": 1, "PASS": 2, "NOT_APPLICABLE": 3}
_PROPERTY_ORDER = {key: i for i, key in enumerate(["EQUIPMENT_TAG", *PROPERTIES])}


def current_findings(db: Session, submittal_ids: list[str]) -> list[Finding]:
    """Failures first, then uncertain items, then the rest."""
    rows = db.scalars(
        select(Finding).where(Finding.submittal_id.in_(submittal_ids), Finding.is_current).options(*FINDING_LOAD)
    )
    return sorted(
        rows, key=lambda f: (_SEVERITY[f.status], f.equipment_tag or "~", _PROPERTY_ORDER.get(f.property, 99))
    )


def finding_counts(db: Session, ids: list[str], *, by: Literal["project", "submittal"]) -> dict[str, dict]:
    key = Submittal.project_id if by == "project" else Submittal.id
    rows = db.execute(
        select(key, Finding.status, func.count())
        .join(Submittal, Submittal.id == Finding.submittal_id)
        .where(key.in_(ids), Finding.is_current)
        .group_by(key, Finding.status)
    )
    result: dict[str, dict] = defaultdict(dict)
    for owner, status, number in rows:
        result[owner][status] = number
    return result


def unresolved(findings: list[Finding]) -> list[Finding]:
    """Failures and uncertain items that no reviewer has accepted or rejected yet."""
    return [
        f
        for f in findings
        if f.status in {"FAIL", "NEEDS_REVIEW"} and (not f.decisions or f.decisions[-1].action not in RESOLVED)
    ]


def latest_revision(document: Document) -> DocumentRevision:
    return document.revisions[-1]


def outdated_links(db: Session, project_ids: list[str]) -> list[tuple[Submittal, SubmittalDocument]]:
    """Submittals that were reviewed against a revision that is no longer the latest."""
    rows = db.execute(
        select(Submittal, SubmittalDocument)
        .join(SubmittalDocument, SubmittalDocument.submittal_id == Submittal.id)
        .where(Submittal.project_id.in_(project_ids))
        .options(
            selectinload(SubmittalDocument.revision)
            .selectinload(DocumentRevision.document)
            .selectinload(Document.revisions)
        )
    )
    return [(s, d) for s, d in rows if d.revision.document.revisions[-1].id != d.revision_id]
