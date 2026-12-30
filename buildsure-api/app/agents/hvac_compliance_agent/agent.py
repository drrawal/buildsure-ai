"""Matches equipment and checks a submittal with versioned rules. Results only: people make every decision."""

from sqlalchemy.orm import Session

from app.compliance.service import (
    APPROVED,
    SETTLED,
    draft_findings,
    load_sources,
    notify_review_ready,
    save_findings,
    submittals_using,
    update_matches,
)
from app.core.errors import conflict
from app.models import ComplianceRun, Submittal
from app.rules.registry import active_rules


def review_submittal(db: Session, submittal: Submittal, user_id: str, trigger: str) -> ComplianceRun:
    if submittal.status in APPROVED:
        raise conflict("This submittal is approved. Its review record cannot be changed.", "already_approved")
    rules = active_rules(db, submittal.project.organization_id)
    sources = load_sources(db, submittal)
    matches = update_matches(db, submittal, sources)
    drafts = draft_findings(submittal, matches, sources, rules)
    return save_findings(db, submittal, user_id, trigger, drafts, rules)


def review_waiting_submittals(db: Session, revision_id: str) -> int:
    """Called when a document finishes processing: run reviews that were waiting only for it."""
    reviewed = 0
    for submittal in submittals_using(db, revision_id):
        if submittal.status != "PROCESSING" or not all(d.revision.status in SETTLED for d in submittal.documents):
            continue
        review_submittal(db, submittal, submittal.created_by_id, "EVALUATE")
        notify_review_ready(db, submittal)
        reviewed += 1
    return reviewed
