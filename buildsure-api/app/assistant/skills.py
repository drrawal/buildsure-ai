"""What the assistant can do. Each skill reads recorded data and returns its sources.

Requests are routed by plain patterns, so the same question always runs the same skill. Anything else
falls through to document search.
"""

import re
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import timedelta

from sqlalchemy import select

from app.assistant.model import write_from_sources
from app.compliance.queries import SourceRef, ValueOut, current_findings
from app.compliance.service import property_label
from app.core.config import get_settings
from app.core.context import Ctx
from app.core.db import utcnow
from app.core.permissions import ROLE_PERMISSIONS, Perm
from app.extraction.properties import normalize_tag
from app.models import Document, Submittal
from app.requirements.router import register
from app.rfis.router import draft, similar_rfis
from app.search.equipment import EquipmentOut, equipment, requirement_conflicts
from app.search.service import Citation, search_pages
from app.takeoff.detect import CLASSES
from app.takeoff.service import class_title, current, natural

TAG = re.compile(r"\b(?!R-?\d{2,3}[A-Z]?\b)([A-Z]{2,5}(?:-[A-Z])?[- ]?\d{1,4}(?:[-.]\d{1,3}){0,2}[A-Z]?)\b", re.I)


RELEASED = {"APPROVED", "APPROVED_AS_NOTED"}


@dataclass
class Table:
    columns: list[str]
    rows: list[list[str]]
    links: list[str]  # one app path per row; may be empty


@dataclass
class Answer:
    body: str
    mode: str = "RECORDS"  # RECORDS | SEARCH | model name
    table: Table | None = None
    citations: list[Citation] = field(default_factory=list)


@dataclass(frozen=True)
class Skill:
    key: str
    title: str
    description: str
    example: str
    pattern: re.Pattern
    run: Callable[[Ctx, str, str], Answer]


def _cite(values: list[ValueOut], limit: int = 12) -> list[Citation]:
    seen, citations = set(), []
    for v in values:
        spot = (v.source.revision_id, v.source.page_number, v.raw_text)
        if spot not in seen:
            seen.add(spot)
            label = f"{v.equipment_tag} " if v.equipment_tag else ""
            citations.append(Citation(source=v.source, excerpt=f"{label}{v.property_label}: {v.raw_text}"))
    return citations[:limit]


def _count(n: int, one: str, many: str = "") -> str:
    return f"{n} {one if n == 1 else many or one + 's'}"


def _tag_values(item: EquipmentOut) -> list[ValueOut]:
    return item.required + item.submitted


def list_equipment(ctx: Ctx, project_id: str, _: str) -> Answer:
    items = equipment(ctx, [project_id])
    if not items:
        return Answer("No equipment tags have been extracted from this project's documents yet.")
    rows, links = [], []
    for item in items:
        flow = next((v.display for v in _tag_values(item) if v.property == "AIRFLOW"), "")
        cooling = next((v.display for v in _tag_values(item) if v.property == "COOLING_TOTAL"), "")
        rows.append([item.tag, "Yes" if item.required else "No", "Yes" if item.submitted else "No", flow, cooling])
        links.append(f"/projects/{project_id}/equipment?tag={item.tag}")
    table = Table(["Tag", "Scheduled", "Submitted", "Airflow", "Total cooling"], rows, links)
    firsts = [_tag_values(i)[0] for i in items if _tag_values(i)]
    return Answer(
        f"{_count(len(items), 'equipment tag')} found in the latest documents. Scheduled values are shown where "
        "both exist.",
        table=table, citations=_cite(firsts),
    )  # fmt: skip


def compare_unit(ctx: Ctx, project_id: str, text: str) -> Answer:
    match = TAG.search(text)
    if not match:
        return Answer("Name the unit to compare, such as RTU-1.")
    wanted = normalize_tag(match.group(1))
    items = [i for i in equipment(ctx, [project_id]) if normalize_tag(i.tag) == wanted]
    if not items:
        return Answer(f"{match.group(1).upper()} was not found in this project's extracted equipment.")
    required = [v for i in items for v in i.required]
    submitted = [v for i in items for v in i.submitted]
    labels = list(dict.fromkeys(v.property_label for v in required + submitted))

    def show(values: list[ValueOut], label: str) -> str:
        return " / ".join(dict.fromkeys(v.display for v in values if v.property_label == label)) or "not stated"

    table = Table(
        ["Property", "Scheduled", "Submitted"],
        [[label, show(required, label), show(submitted, label)] for label in labels],
        [],
    )
    names = " and ".join(dict.fromkeys(i.tag for i in items))
    return Answer(
        f"Extracted values for {names}. This is a side-by-side listing, not a compliance result; "
        "see the compliance review for rule outcomes.",
        table=table, citations=_cite(required + submitted),
    )  # fmt: skip


def _finding_answer(ctx: Ctx, project_id: str, keep: Callable, empty: str, intro: str) -> Answer:
    submittals = {s.id: s for s in ctx.db.scalars(select(Submittal).where(Submittal.project_id == project_id))}
    findings = [f for f in current_findings(ctx.db, list(submittals)) if keep(f)]
    if not findings:
        return Answer(empty)
    table = Table(
        ["Submittal", "Unit", "Check", "Required", "Submitted", "Reason"],
        [
            [submittals[f.submittal_id].number, f.equipment_tag or "All", property_label(f.property, f.variant),
             f.required_value or "not stated", f.submitted_value or "not stated", f.reason]
            for f in findings[:50]
        ],
        [f"/submittals/{f.submittal_id}/review?finding={f.id}" for f in findings[:50]],
    )  # fmt: skip
    more = f" Showing the first 50 of {len(findings)}." if len(findings) > 50 else ""
    return Answer(f"{_count(len(findings), 'finding')} {intro}{more}", table=table)


def failed_findings(ctx: Ctx, project_id: str, _: str) -> Answer:
    return _finding_answer(
        ctx, project_id, lambda f: f.status == "FAIL", "No recorded finding has failed in this project.",
        "failed a rule. A reviewer still decides what happens with each one.",
    )  # fmt: skip


def missing_information(ctx: Ctx, project_id: str, _: str) -> Answer:
    return _finding_answer(
        ctx, project_id, lambda f: f.issue == "MISSING", "No missing values or documents are recorded.",
        "could not be checked because something is missing.",
    )  # fmt: skip


def conflicts(ctx: Ctx, project_id: str, _: str) -> Answer:
    found = requirement_conflicts(ctx, [project_id])
    if not found:
        return Answer(
            "The extracted requirements in the latest schedules, drawings and specifications do not disagree. "
            "Requirements that were not extracted are not covered."
        )
    table = Table(
        ["Unit", "Property", "Values found"],
        [
            [c.equipment_tag, c.property_label,
             "; ".join(f"{v.display} ({v.source.document_title}, p. {v.source.page_number})" for v in c.values)]
            for c in found
        ],
        [],
    )  # fmt: skip
    return Answer(
        f"{_count(len(found), 'potential conflict')} between requirement documents. Confirm which source governs.",
        table=table, citations=_cite([v for c in found for v in c.values]),
    )  # fmt: skip


def revision_summary(ctx: Ctx, project_id: str, _: str) -> Answer:
    documents = [
        d
        for d in ctx.db.scalars(select(Document).where(Document.project_id == project_id, Document.purged_at.is_(None)))
        if len(d.revisions) > 1
    ]
    if not documents:
        return Answer("No document in this project has more than one revision.")
    from app.compliance.values import current_values
    from app.revisions.router import value_changes  # avoids a circular import

    rows, links, cited = [], [], []
    for d in documents:
        old, new = d.revisions[-2:]
        changes = value_changes(current_values(ctx.db, [old.id]), current_values(ctx.db, [new.id]))
        cited += [c.new for c in changes if c.new]
        words = [
            f"{c.equipment_tag or 'All units'} {c.property_label}: {c.old.display if c.old else 'none'} to "
            f"{c.new.display if c.new else 'none'}"
            for c in changes
        ]
        rows.append([d.title, f"{old.label} to {new.label}", "; ".join(words) or "No extracted values changed"])
        links.append(f"/projects/{project_id}/revisions?document={d.id}")
    return Answer(
        f"{_count(len(documents), 'document')} with revisions. Only extracted values are listed; open the "
        "comparison for all text changes.",
        table=Table(["Document", "Revisions", "Changed values"], rows, links), citations=_cite(cited),
    )  # fmt: skip


def draft_rfi(ctx: Ctx, project_id: str, text: str) -> Answer:
    if Perm.RFI_EDIT not in ROLE_PERMISSIONS[ctx.project_role(project_id)]:
        return Answer("Your role on this project does not allow creating RFIs.")
    subject = re.sub(
        r"^.*?\brfi\b\s*(?:with (?:supporting )?references?)?\s*(?:about|for|on|regarding|asking)?\s*[:,]?\s*",
        "", text, flags=re.I,
    ).strip(" .")  # fmt: skip
    if len(subject) < 5:
        return Answer("Say what the RFI should ask about, such as “Draft an RFI about the RTU-3 heating capacity”.")
    rfi = draft(ctx, project_id, None, subject)
    ctx.audit("rfi.drafted", f"Prepared a draft for {rfi.number}", project_id=project_id, target=("RFI", rfi.id))
    alike = similar_rfis(ctx, rfi)
    answered = [s.number for s in alike if s.status in {"ANSWERED", "CLOSED"}]
    hint = f" Read {', '.join(answered)} first: the question may already be answered." if answered else ""
    return Answer(
        f"{rfi.number} was saved as a draft. Review and edit it before submitting; it has not been sent.{hint}",
        table=Table(
            ["RFI", "Subject", "Note"],
            [
                [rfi.number, rfi.subject, "New draft"],
                *([s.number, s.subject, f"Similar, {s.status.lower()}"] for s in alike),
            ],
            [f"/rfis/{r.id}" for r in (rfi, *alike)],
        ),
    )


LEVEL = re.compile(r"\b(?:level|floor)\s+(\w{1,3})\b", re.I)


def count_units(ctx: Ctx, project_id: str, text: str) -> Answer:
    """Counts that are recorded. It never starts a new count: that is a person's action on the takeoff page."""
    now = current(ctx.db, project_id)
    if not now.items:
        return Answer("No drawing in this project has been counted yet. Start a count on the Takeoff page.",
                      table=Table(["Page"], [["Takeoff"]], [f"/projects/{project_id}/takeoff"]))  # fmt: skip
    asked = {w.upper().removesuffix("S") for w in re.findall(r"[A-Za-z]+", text)}
    kinds = {k for k, (title, prefixes) in CLASSES.items() if asked & {k, *prefixes} or title.lower() in text.lower()}
    level = match[1].lower() if (match := LEVEL.search(text)) else None
    chosen = [i for i in now.items if i.state != "REJECTED" and (not kinds or i.symbol_class in kinds)
              and (level is None or i.level.lower().split()[-1:] == [level])]  # fmt: skip
    groups: dict[tuple[str, str], list] = {}
    for i in chosen:
        groups.setdefault((i.symbol_class, i.level), []).append(i)
    rows, links = [], []
    for (kind, at), items in sorted(groups.items(), key=lambda g: (g[0][0], natural(g[0][1]))):
        done = sum(i.state == "ACCEPTED" for i in items)
        rows.append([class_title(kind), at or "Not stated", str(done), str(len(items) - done)])
        links.append(f"/projects/{project_id}/takeoff?class={kind}")
    accepted = sum(i.state == "ACCEPTED" for i in chosen)
    newer = ", ".join(d.title for d in now.outdated)
    late = f" A newer revision has not been counted: {newer}." if newer else ""
    cited = [
        Citation(
            source=SourceRef(document_id=i.revision.document_id, document_title=i.revision.document.title,
                             revision_id=i.revision_id, revision_label=i.revision.label, page_number=i.page_number),
            excerpt=f"{i.count_id} {i.tag}".strip(),
        )
        for i in chosen[:12]
    ]  # fmt: skip
    return Answer(
        f"{accepted} accepted and {len(chosen) - accepted} waiting for review. Only accepted counts are quantities. "
        f"Units drawn without a tag must be added by a person.{late}",
        table=Table(["Equipment", "Level", "Accepted", "Not reviewed"], rows, links), citations=cited,
    )  # fmt: skip


def requirement_list(ctx: Ctx, project_id: str, text: str) -> Answer:
    from app.requirements.clauses import TOPIC_TITLES, topic_of

    rows = register(ctx.db, [project_id])
    if not rows:
        return Answer("No clause has been read from this project's specifications yet.")
    topic = topic_of(re.sub(r"\b(?:requirements?|submittals?|require)\b", " ", text, flags=re.I))
    chosen = [r for r in rows if topic == "GENERAL" or r.topic == topic]
    name = "" if topic == "GENERAL" else f" about {TOPIC_TITLES[topic].lower()}"
    table = Table(
        ["Section", "Clause", "Requirement", "Review"],
        [[r.section, r.clause, r.text, r.status.replace("_", " ").capitalize()] for r in chosen[:50]],
        [f"/projects/{project_id}/requirements?item={r.id}" for r in chosen[:50]],
    )
    more = f" Showing the first 50 of {len(chosen)}." if len(chosen) > 50 else ""
    return Answer(f"{_count(len(chosen), 'clause')}{name}, as printed in the latest specifications.{more}",
                  table=table if chosen else None)  # fmt: skip


def coordination_status(ctx: Ctx, project_id: str, _: str) -> Answer:
    from app.coordination.router import SETTLED, issues_of

    issues = [i for i in issues_of(ctx, project_id)[1] if i.status not in SETTLED]
    if not issues:
        return Answer("No open coordination issue is recorded for this project.")
    issues.sort(key=lambda i: ({"HIGH": 0, "NORMAL": 1, "LOW": 2}[i.priority], i.number))
    table = Table(
        ["Issue", "Title", "Location", "Priority", "Assigned to"],
        [[str(i.number), i.title, i.location, i.priority.capitalize(), i.assignee.name if i.assignee else "Nobody"]
         for i in issues[:50]],
        [f"/projects/{project_id}/coordination?issue={i.id}" for i in issues[:50]],
    )  # fmt: skip
    return Answer(f"{_count(len(issues), 'coordination issue')} not settled yet, the most urgent first.", table=table)


def late_release(ctx: Ctx, project_id: str, _: str) -> Answer:
    """Equipment whose order date has passed or is near, and what is holding it."""
    submittals = list(ctx.db.scalars(select(Submittal).where(Submittal.project_id == project_id)))
    replaced = {s.supersedes_id for s in submittals}
    waiting = []
    for s in submittals:
        if s.id not in replaced and s.needed_on_site and s.lead_time_weeks is not None and s.status not in RELEASED:
            waiting.append((s.needed_on_site - timedelta(weeks=s.lead_time_weeks), s))
    if not waiting:
        return Answer("No submittal without approval has both a date needed on site and a lead time. "
                      "Without them it cannot be said which equipment is late.")  # fmt: skip
    waiting.sort(key=lambda w: w[0])
    today = utcnow().date()
    rows = []
    for order, s in waiting:
        failed = sum(f.status == "FAIL" for f in current_findings(ctx.db, [s.id]))
        days = (order - today).days
        rows.append([s.number, s.title, order.isoformat(), f"{-days} days late" if days < 0 else f"{days} days left",
                     s.status.replace("_", " ").capitalize(), str(failed)])  # fmt: skip
    late = sum(order < today for order, _s in waiting)
    return Answer(
        f"{_count(late, 'submittal')} past the date to order. The date is the day needed on site less the lead time.",
        table=Table(["Submittal", "Title", "Order by", "Time", "Status", "Failed checks"], rows,
                    [f"/submittals/{s.id}/review" for _o, s in waiting]),
    )  # fmt: skip


def _p(pattern: str) -> re.Pattern:
    return re.compile(pattern, re.I)


SKILLS: list[Skill] = [
    Skill("draft_rfi", "Draft an RFI", "Prepares a draft RFI with document references for a person to review.",
          "Draft an RFI about RTU-3 heating capacity", _p(r"\bdraft\b.*\brfi\b|\b(?:write|create|prepare)\b.*\brfi\b"),
          draft_rfi),
    Skill("late_release", "Equipment release", "Lists equipment that must be ordered soon but is not approved.",
          "Which equipment release is late?", _p(r"\b(?:release|order(?:ed|ing)?|procure\w*|lead time)\b"),
          late_release),
    Skill("coordination_status", "Coordination issues", "Lists open clashes and issues from BIM programs.",
          "Show open coordination issues", _p(r"\bcoordination\b|\bclash"), coordination_status),
    Skill("count_units", "Count equipment", "Gives the recorded counts from drawings, by level.",
          "How many VAVs are on Level 4?", 
          _p(r"\bhow many\b.*(?:units?|equipment|\b[A-Z]{2,4}s?\b)|\bcount\b|\btakeoff\b"),
          count_units),
    Skill("requirement_list", "List requirements", "Lists clauses of the specifications by topic.",
          "What are the requirements for filters?",
          _p(r"^(?!.*\b(?:missing|conflict)).*(?:\brequirements?\b.*\b(?:for|about|on)\b|\bspec\w* requirements\b)"),
          requirement_list),
    Skill("compare_unit", "Compare a unit", "Lists scheduled and submitted values for one unit side by side.",
          "Compare RTU-1 with the schedule", _p(r"\bcompar\w*\b.*[A-Z]{2,5}[- ]?\d"), compare_unit),
    Skill("revision_summary", "Summarize revisions", "Lists extracted values that changed between revisions.",
          "Summarize document revisions", _p(r"\brevision|\bwhat changed\b"), revision_summary),
    Skill("conflicts", "Find document conflicts", "Finds requirement documents that disagree with each other.",
          "Identify potential document conflicts", _p(r"\bconflict|\bdisagree|\bcontradict"), conflicts),
    Skill("missing_information", "Find missing information", "Lists checks that could not run because data is missing.",
          "Find missing requirements", _p(r"\bmissing\b|\bnot stated\b"), missing_information),
    Skill("failed_findings", "Show failed checks", "Lists every current finding that failed a rule.",
          "Show failed submittals", _p(r"\bfail\w*\b|\bnon-?complian"), failed_findings),
    Skill("list_equipment", "List equipment", "Lists the equipment tags extracted from the documents.",
          "Find all HVAC equipment", _p(r"\b(?:list|find|show|all|what)\b.*\b(?:equipment|units|rtus?)\b"),
          list_equipment),
]  # fmt: skip


def disabled_skills(ctx: Ctx) -> set[str]:
    return set(ctx.org.settings.get("disabled_skills", []))


def answer(ctx: Ctx, project_id: str, text: str) -> Answer:
    off = disabled_skills(ctx)
    for skill in SKILLS:
        if skill.key not in off and skill.pattern.search(text):
            return skill.run(ctx, project_id, text)
    if get_settings().deep_agent:
        from app.assistant import deep  # loads the agent libraries only when they are used

        if reply := deep.ask(ctx, project_id, text):
            return reply
    hits = search_pages(ctx, [project_id], text, limit=6)
    if not hits:
        return Answer("Nothing in this project's documents matches that. Try different words.", mode="SEARCH")
    written = write_from_sources(text, [h.excerpt for h in hits])
    if written:
        used = [hits[i - 1] for i in dict.fromkeys(written.sources)]
        return Answer(written.text, mode=get_settings().ollama_model, citations=used)
    return Answer("These pages are the closest matches. Read the source before relying on it.", mode="SEARCH",
                  citations=hits)  # fmt: skip
