"""Report contents. Software findings and people's decisions are always in separate columns."""

from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field
from statistics import median

from sqlalchemy import select

from app.compliance.queries import current_findings
from app.compliance.service import property_label
from app.compliance.values import effective
from app.coordination.router import issues_of
from app.core.context import Ctx
from app.core.db import utcnow
from app.core.errors import invalid
from app.models import (
    ComplianceRun,
    Decision,
    ExtractedValue,
    ExtractionRun,
    Finding,
    Project,
    ReviewTime,
    Rfi,
    Submittal,
    SubmittalDecision,
)
from app.requirements.clauses import TOPIC_TITLES
from app.requirements.router import register
from app.revisions.router import impacts
from app.search.equipment import equipment
from app.takeoff.service import class_title, current, natural

DISCLAIMER = (
    "This report supports, and does not replace, professional review. Findings are produced by software rules "
    "from extracted document values. Only the decisions recorded under a person's name are human decisions."
)


@dataclass
class Section:
    title: str
    columns: list[str]
    rows: list[list[str]]
    numbers: set[int] = field(default_factory=set)  # columns that a spreadsheet stores as numbers


@dataclass
class Report:
    title: str
    subtitle: str
    sections: list[Section]
    notes: list[str] = field(default_factory=lambda: [DISCLAIMER])


@dataclass(frozen=True)
class ReportType:
    key: str
    title: str
    description: str
    needs_submittal: bool
    build: Callable[[Ctx, list[str], Submittal | None], Report]


def words(value: str) -> str:
    return value.replace("_", " ").capitalize()


def _date(value) -> str:  # noqa: ANN001
    return value.strftime("%Y-%m-%d") if value else ""


def _projects(ctx: Ctx, ids: list[str]) -> dict[str, Project]:
    return {p.id: p for p in ctx.db.scalars(select(Project).where(Project.id.in_(ids)))}


def _submittals(ctx: Ctx, ids: list[str]) -> list[Submittal]:
    return list(ctx.db.scalars(select(Submittal).where(Submittal.project_id.in_(ids)).order_by(Submittal.number)))


def _scope(ctx: Ctx, ids: list[str]) -> str:
    projects = list(_projects(ctx, ids).values())
    if len(projects) == 1:
        return f"{projects[0].number} {projects[0].name}"
    return f"{ctx.org.name}, {len(projects)} projects"


def _decision(finding: Finding) -> str:
    if not finding.decisions:
        return "No decision"
    last = finding.decisions[-1]
    text = f"{words(last.action)} by {last.user.name}, {_date(last.created_at)}"
    return f"{text}: {last.comment}" if last.comment else text


def _sources(finding: Finding) -> str:
    places = {}
    for e in finding.evidence:
        r = e.value.revision
        mark = " (value corrected or confirmed by a person)" if effective(e.value).corrected else ""
        places[f"{r.document.title} rev {r.label}, p. {e.value.page_number}{mark}"] = None
    return "; ".join(places)


def submittal_compliance(ctx: Ctx, _: list[str], submittal: Submittal) -> Report:
    findings = current_findings(ctx.db, [submittal.id])
    counts = Counter(f.status for f in findings)
    last_run = ctx.db.scalar(
        select(ComplianceRun)
        .where(ComplianceRun.submittal_id == submittal.id)
        .order_by(ComplianceRun.created_at.desc())
        .limit(1)
    )
    summary = [
        ["Submittal", f"{submittal.number} {submittal.title}"],
        ["Manufacturer", submittal.manufacturer],
        ["Specification section", submittal.spec_section],
        ["Status", words(submittal.status)],
        ["Software result", words(last_run.overall) if last_run else "Not reviewed"],
        ["Checks", ", ".join(f"{words(s)}: {n}" for s, n in counts.items()) or "None"],
        ["Rules last run", _date(last_run.created_at) if last_run else ""],
    ]
    notes = [DISCLAIMER]
    if any(f.provisional for f in findings):
        notes.append("Provisional: at least one rule used here has not been approved by a domain expert.")
    return Report(
        "Submittal compliance report",
        _scope(ctx, [submittal.project_id]),
        [
            Section("Summary", ["Item", "Value"], summary),
            Section(
                "Official decisions", ["Date", "Decision", "By", "Comment"],
                [[_date(d.created_at), words(d.status), d.user.name, d.comment] for d in submittal.official_decisions],
            ),
            Section(
                "Findings",
                ["Unit", "Check", "Required", "Submitted", "Software finding", "Reason", "Reviewer decision",
                 "Rule", "Sources"],
                [
                    [f.equipment_tag or "All", property_label(f.property, f.variant), f.required_value,
                     f.submitted_value, words(f.status), f.reason, _decision(f),
                     f"{f.rule_version.rule_id} v{f.rule_version.version}", _sources(f)]
                    for f in findings if f.status != "NOT_APPLICABLE"
                ],
            ),
        ],
        notes,
    )  # fmt: skip


def project_compliance(ctx: Ctx, ids: list[str], _: Submittal | None) -> Report:
    projects = _projects(ctx, ids)
    rows = []
    for s in _submittals(ctx, ids):
        counts = Counter(f.status for f in current_findings(ctx.db, [s.id]))
        official = s.official_decisions[-1] if s.official_decisions else None
        rows.append(
            [projects[s.project_id].number, s.number, s.title, words(s.status), str(counts["PASS"]),
             str(counts["FAIL"]), str(counts["NEEDS_REVIEW"]),
             f"{words(official.status)} by {official.user.name}" if official else "None", _date(s.due_date),
             _date(s.needed_on_site), str(s.lead_time_weeks) if s.lead_time_weeks is not None else ""]
        )  # fmt: skip
    columns = ["Project", "Submittal", "Title", "Status", "Pass", "Fail", "Needs review", "Official decision", "Due",
               "Needed on site", "Lead time (weeks)"]  # fmt: skip
    return Report("Project compliance report", _scope(ctx, ids), [Section("Submittals", columns, rows)])


def rfi_report(ctx: Ctx, ids: list[str], _: Submittal | None) -> Report:
    projects = _projects(ctx, ids)
    rfis = ctx.db.scalars(select(Rfi).where(Rfi.project_id.in_(ids)).order_by(Rfi.created_at))
    rows = [
        [projects[r.project_id].number, r.number, r.subject, words(r.status), words(r.priority),
         r.assignee.name if r.assignee else "", _date(r.submitted_at), _date(r.due_date), str(len(r.responses)),
         words(r.cost_impact), f"{r.schedule_days} days" if r.schedule_days else words(r.schedule_impact),
         "Person" if r.draft_source == "HUMAN" else "Software draft"]
        for r in rfis
    ]  # fmt: skip
    columns = ["Project", "RFI", "Subject", "Status", "Priority", "Assigned to", "Submitted", "Due", "Responses",
               "Cost impact", "Schedule impact",
               "First written by"]  # fmt: skip
    return Report("RFI report", _scope(ctx, ids), [Section("RFIs", columns, rows)])


def revision_report(ctx: Ctx, ids: list[str], _: Submittal | None) -> Report:
    rows = [
        [i.submittal.project_name, i.submittal.number, words(i.submittal.status), i.document_title,
         i.reviewed_revision_label, i.latest_revision_label]
        for i in impacts(ctx, ids)
    ]  # fmt: skip
    columns = ["Project", "Submittal", "Status", "Document", "Reviewed revision", "Latest revision"]
    return Report(
        "Revision impact report", _scope(ctx, ids),
        [Section("Submittals reviewed against an older revision", columns, rows)],
    )  # fmt: skip


def equipment_report(ctx: Ctx, ids: list[str], _: Submittal | None) -> Report:
    projects = _projects(ctx, ids)
    rows = [
        [projects[item.project_id].number, item.tag, side, v.property_label, v.display, words(v.verification),
         f"{v.source.document_title} rev {v.source.revision_label}, p. {v.source.page_number}"]
        for item in equipment(ctx, ids)
        for side, values in (("Scheduled", item.required), ("Submitted", item.submitted))
        for v in values
    ]  # fmt: skip
    columns = ["Project", "Tag", "Side", "Property", "Value", "Verification", "Source"]
    return Report("Equipment report", _scope(ctx, ids), [Section("Extracted values", columns, rows)])


def reviewer_report(ctx: Ctx, ids: list[str], _: Submittal | None) -> Report:
    found = ctx.db.execute(
        select(Decision, Submittal)
        .join(Finding, Finding.id == Decision.finding_id)
        .join(Submittal, Submittal.id == Finding.submittal_id)
        .where(Submittal.project_id.in_(ids))
        .order_by(Decision.created_at.desc())
    ).all()
    official = ctx.db.execute(
        select(SubmittalDecision, Submittal)
        .join(Submittal, Submittal.id == SubmittalDecision.submittal_id)
        .where(Submittal.project_id.in_(ids))
        .order_by(SubmittalDecision.created_at.desc())
    ).all()
    totals: dict[str, Counter] = {}
    for d, _s in found:
        totals.setdefault(d.user.name, Counter())[d.action] += 1
    actions = ["ACCEPT", "REJECT", "CLARIFY", "DEFER"]
    return Report(
        "Reviewer activity report",
        _scope(ctx, ids),
        [
            Section("Totals", ["Reviewer", "Accepted", "Rejected", "Clarification", "Deferred"],
                    [[name, *(str(c[a]) for a in actions)] for name, c in sorted(totals.items())]),
            Section("Finding decisions", ["Date", "Reviewer", "Submittal", "Decision", "Comment"],
                    [[_date(d.created_at), d.user.name, s.number, words(d.action), d.comment] for d, s in found]),
            Section("Official decisions", ["Date", "By", "Submittal", "Decision", "Comment"],
                    [[_date(d.created_at), d.user.name, s.number, words(d.status), d.comment] for d, s in official]),
        ],
    )  # fmt: skip


def processing_report(ctx: Ctx, ids: list[str], _: Submittal | None) -> Report:
    runs = [
        r
        for r in ctx.db.scalars(select(ExtractionRun).order_by(ExtractionRun.started_at.desc()))
        if r.revision.document.project_id in ids
    ]
    rows = [
        [r.started_at.strftime("%Y-%m-%d %H:%M"), r.revision.document.title, r.revision.label, words(r.status),
         f"{(r.finished_at - r.started_at).total_seconds():.1f}" if r.finished_at else "",
         str(r.summary.get("pages", "")), str(r.summary.get("values", "")), str(r.summary.get("verified", "")),
         str(r.summary.get("needs_check", "")), f"{r.method} {r.method_version}"]
        for r in runs
    ]  # fmt: skip
    columns = ["Started (UTC)", "Document", "Revision", "Result", "Seconds", "Pages", "Values", "Verified",
               "Need a check", "Method"]  # fmt: skip
    return Report("Processing report", _scope(ctx, ids), [Section("Extraction runs", columns, rows)])


def requirement_report(ctx: Ctx, ids: list[str], _: Submittal | None) -> Report:
    projects = _projects(ctx, ids)
    rows = [
        [projects[r.revision.document.project_id].number, r.section, r.clause, TOPIC_TITLES.get(r.topic, r.topic),
         r.text,
         f"{r.revision.document.title} rev {r.revision.label}, p. {r.page_number}", words(r.status),
         f"{r.reviewed_by.name}, {_date(r.reviewed_at)}" if r.reviewed_by else "", r.note]
        for r in register(ctx.db, ids)
    ]  # fmt: skip
    columns = ["Project", "Section", "Clause", "Topic", "Requirement as printed", "Source", "Review", "Reviewed by",
               "Note"]  # fmt: skip
    return Report("Requirement register", _scope(ctx, ids), [Section("Requirements", columns, rows)])


def takeoff_report(ctx: Ctx, ids: list[str], _: Submittal | None) -> Report:
    projects = _projects(ctx, ids)
    totals: Counter = Counter()
    rows = []
    for project_id in ids:
        for i in current(ctx.db, project_id).items:
            totals[projects[project_id].number, class_title(i.symbol_class), i.level, i.state] += 1
            rows.append(
                [projects[project_id].number, i.count_id, class_title(i.symbol_class), i.tag, i.level, i.room, i.sheet,
                 f"{i.revision.document.title} rev {i.revision.label}, p. {i.page_number}",
                 "Added by a person" if i.method == "MANUAL" else "Found by its tag", words(i.state),
                 f"{i.reviewed_by.name}, {_date(i.reviewed_at)}" if i.reviewed_by else "", i.doubt]
            )  # fmt: skip
    groups = sorted({k[:3] for k in totals}, key=lambda k: (k[0], k[1], natural(k[2])))
    summary = [[*g, *(str(totals[(*g, s)]) for s in ("ACCEPTED", "PROPOSED", "REJECTED"))] for g in groups]
    return Report(
        "Equipment takeoff", _scope(ctx, ids),
        [
            Section("Totals", ["Project", "Equipment", "Level", "Accepted", "Not reviewed", "Rejected"], summary,
                    {3, 4, 5}),
            Section("Counts", ["Project", "Count ID", "Equipment", "Tag", "Level", "Room", "Sheet", "Source", "Found",
                               "State", "Reviewed by", "Look at"], rows),
        ],
        [DISCLAIMER, "Units drawn without a tag are not found by the software. Only accepted counts are quantities."],
    )  # fmt: skip


def coordination_report(ctx: Ctx, ids: list[str], _: Submittal | None) -> Report:
    projects = _projects(ctx, ids)
    rows = [
        [projects[p].number, str(i.number), i.title, i.location,
         f"{i.distance_mm:.0f}" if i.distance_mm is not None else "",
         "; ".join(filter(None, (e.name or e.guid for e in i.elements[:4]))), i.source_status, words(i.status),
         words(i.priority), i.assignee.name if i.assignee else "",
         f"{i.resolved_by.name}, {_date(i.resolved_at)}" if i.resolved_by else "", i.note]
        for p in ids for i in issues_of(ctx, p)[1]
    ]  # fmt: skip
    columns = ["Project", "Issue", "Title", "Location", "Distance (mm)", "Parts", "Status in the file", "Status",
               "Priority", "Assigned to", "Settled by", "Note"]  # fmt: skip
    return Report("Coordination issues", _scope(ctx, ids), [Section("Issues", columns, rows, {4})])


def _share(part: int, whole: int) -> str:
    return f"{100 * part / whole:.0f}% ({part} of {whole})" if whole else "No data yet"


def pilot_report(ctx: Ctx, ids: list[str], _: Submittal | None) -> Report:
    """The measures the blueprint uses to judge a pilot. Times are per submittal, never per person."""
    baseline = ctx.org.settings.get("manual_review_minutes")
    rows, minutes = [], []
    checks = uncertain = values = unsure = corrected = decided = rejected = 0
    seen: set[str] = set()
    for s in _submittals(ctx, ids):
        findings = [f for f in current_findings(ctx.db, [s.id]) if f.status != "NOT_APPLICABLE"]
        if not findings:
            continue
        needs = sum(f.status == "NEEDS_REVIEW" for f in findings)
        checks, uncertain = checks + len(findings), uncertain + needs
        last = [f.decisions[-1].action for f in findings if f.decisions]
        settled = [a for a in last if a in {"ACCEPT", "REJECT"}]
        decided, rejected = decided + len(settled), rejected + settled.count("REJECT")
        own_corrected = 0
        revisions = {d.revision_id for d in s.documents}
        for v in ctx.db.scalars(
            select(ExtractedValue)
            .join(ExtractionRun)
            .where(ExtractionRun.revision_id.in_(revisions), ExtractionRun.is_current)
        ):
            if v.property == "DOCUMENT_HEADING":
                continue
            now = effective(v)
            changed = now.corrected and (now.value, now.unit) != (v.value, v.unit)
            own_corrected += changed
            if v.id not in seen:
                seen.add(v.id)
                values += 1
                corrected += changed
                unsure += v.verification != "VERIFIED"
        seconds = sum(ctx.db.scalars(select(ReviewTime.seconds).where(ReviewTime.submittal_id == s.id)))
        finished = bool(s.official_decisions)
        if finished and seconds:
            minutes.append(seconds / 60)
        saved = f"{100 * (1 - seconds / 60 / baseline):.0f}%" if baseline and finished and seconds else ""
        rows.append(
            [s.number, s.title, words(s.status), str(len({f.equipment_tag for f in findings if f.equipment_tag})),
             str(len(findings)), str(needs), str(own_corrected), f"{seconds / 60:.0f}" if seconds else "", saved]
        )  # fmt: skip
    typical = median(minutes) if minutes else None
    time_saved = "No finished, timed reviews yet"
    if typical is not None:
        time_saved = (
            f"{100 * (1 - typical / baseline):.0f}%" if baseline else "Set the manual review time in Settings first"
        )
    summary = [
        ["Median active review time", f"{typical:.0f} minutes ({len(minutes)} finished reviews)" if minutes
         else "No finished, timed reviews yet", "", "Time with the review open and in use"],
        ["Time saved against manual review", time_saved, "30% or more",
         f"Manual review takes {baseline} minutes, as entered in Settings" if baseline else ""],
        ["Values sent to review", _share(unsure, values), "20% or less", "Values that two readings did not confirm"],
        ["Checks that needed judgement", _share(uncertain, checks), "", "Findings with the result Needs review"],
        ["Values corrected by a person", _share(corrected, values), "", "A rough sign of wrong readings"],
        ["Findings rejected by a reviewer", _share(rejected, decided), "", "Of the findings accepted or rejected"],
    ]  # fmt: skip
    note = (
        "Extraction accuracy and false passes cannot be measured from normal use, because nobody records the values "
        "that everyone missed. Measure them on labelled packages with the evaluate command."
    )
    return Report(
        "Pilot results", _scope(ctx, ids),
        [
            Section("Measures", ["Measure", "Result", "Target before pilot", "Meaning"], summary),
            Section(
                "By submittal",
                ["Submittal", "Title", "Status", "Units", "Checks", "Needs review", "Values corrected",
                 "Active minutes", "Time saved"],
                rows,
            ),
        ],
        [note],
    )  # fmt: skip


REPORTS = {
    r.key: r
    for r in [
        ReportType("submittal-compliance", "Submittal compliance",
                   "Every finding for one submittal, with sources, decisions and rule versions.", True,
                   submittal_compliance),
        ReportType("project-compliance", "Project compliance", "Review status and result counts for each submittal.",
                   False, project_compliance),
        ReportType("rfis", "RFIs", "All RFIs with status, assignment and responses.", False, rfi_report),
        ReportType("revision-impact", "Revision impact", "Submittals reviewed against a superseded document.", False,
                   revision_report),
        ReportType("equipment", "Equipment", "Every extracted equipment value with its source.", False,
                   equipment_report),
        ReportType("reviewer-activity", "Reviewer activity", "Decisions recorded by each reviewer.", False,
                   reviewer_report),
        ReportType("processing", "Document processing", "Extraction runs, duration and verification counts.", False,
                   processing_report),
        ReportType("pilot-results", "Pilot results", "Review time, uncertainty and corrections against the targets.",
                   False, pilot_report),
        ReportType("requirements", "Requirement register", "Every clause read from the latest specifications, with its "
                   "review.", False, requirement_report),
        ReportType("takeoff", "Equipment takeoff", "Counts by level, with each unit's place on the drawing.", False,
                   takeoff_report),
        ReportType("coordination", "Coordination issues",
                   "Clashes and issues from BIM programs, and how they were settled.", False, coordination_report),
    ]
}  # fmt: skip


def build(ctx: Ctx, key: str, project_id: str | None, submittal_id: str | None) -> Report:
    report = REPORTS.get(key)
    if report is None:
        raise invalid("Unknown report.")
    if report.needs_submittal:
        if not submittal_id:
            raise invalid("Choose a submittal for this report.")
        return report.build(ctx, [], ctx.submittal(submittal_id))
    return report.build(ctx, ctx.project_ids(project_id), None)


def generated_line(ctx: Ctx) -> str:
    return f"Generated {utcnow():%Y-%m-%d %H:%M} UTC by {ctx.user.name}"
