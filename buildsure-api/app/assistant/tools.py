"""Read-only tools for the deep agent and for MCP clients.

They run the same code as the assistant's fixed skills, with the caller's own permissions. None of them writes, and
drafting an RFI is left out on purpose: only a person's own request starts one.
"""

from collections.abc import Callable
from dataclasses import dataclass

from app.assistant import skills
from app.assistant.skills import Answer
from app.core.context import Ctx
from app.search.service import Citation, search_pages

NOT_AN_APPROVAL = "Recorded software results. They are not an engineering approval."


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    takes: str  # what the text argument means; empty when there is none
    run: Callable[[Ctx, str, str], Answer]


def _search(ctx: Ctx, project_id: str, text: str) -> Answer:
    hits = search_pages(ctx, [project_id], text, limit=8)
    return Answer(f"{len(hits)} pages match." if hits else "No page matches.", citations=hits)


TOOLS = [
    Tool("search_documents", "Finds pages in the project's documents and returns the matching text with its page.",
         "Words to look for", _search),
    Tool("list_equipment", "Lists equipment tags with scheduled and submitted airflow and cooling.", "",
         skills.list_equipment),
    Tool("compare_unit", "Shows every scheduled and submitted value of one unit.", "The unit's tag, such as RTU-1",
         skills.compare_unit),
    Tool("failed_findings", "Lists checks that failed a rule, with the reason.", "", skills.failed_findings),
    Tool("missing_information", "Lists checks that could not run because something is missing.", "",
         skills.missing_information),
    Tool("document_conflicts", "Lists requirement documents that disagree with each other.", "", skills.conflicts),
    Tool("revision_changes", "Lists extracted values that changed between document revisions.", "",
         skills.revision_summary),
    Tool("equipment_counts", "Gives recorded counts of equipment on drawings, by level.",
         "The kind of equipment and the level, such as VAV level 4", skills.count_units),
    Tool("specification_requirements", "Lists specification clauses by topic.",
         "The topic, such as filters or warranty", skills.requirement_list),
    Tool("coordination_issues", "Lists open clashes and issues from BIM programs.", "", skills.coordination_status),
    Tool("equipment_release", "Lists equipment that is not approved and must be ordered soon.", "",
         skills.late_release),
]  # fmt: skip


def source_line(c: Citation) -> dict:
    return {
        "document": c.source.document_title, "revision": c.source.revision_label, "page": c.source.page_number,
        "text": c.excerpt, "superseded": c.superseded,
    }  # fmt: skip


def as_data(answer: Answer) -> dict:
    rows = [dict(zip(answer.table.columns, row, strict=True)) for row in answer.table.rows] if answer.table else []
    return {
        "summary": answer.body, "rows": rows, "sources": [source_line(c) for c in answer.citations],
        "note": NOT_AN_APPROVAL,
    }  # fmt: skip
