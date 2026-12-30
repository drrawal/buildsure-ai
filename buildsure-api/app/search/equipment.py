"""Equipment register, built from extracted values rather than entered by hand."""

from collections import defaultdict

from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.compliance.queries import ValueOut, value_out
from app.compliance.values import Effective, current_values, on_schedule_page
from app.core.context import Ctx
from app.core.schemas import Out
from app.models import Document, DocumentRevision
from app.rules.engine import distinct

_SKIP = {"EQUIPMENT_TAG", "DOCUMENT_HEADING", "REQUIRED_DOCUMENT", "AMBIENT", "ENTERING_AIR"}
_VARIANTS = ("metric", "basis")


class EquipmentOut(Out):
    project_id: str
    tag: str
    required: list[ValueOut]  # from schedules and drawings
    submitted: list[ValueOut]  # from product data


class ConflictOut(Out):
    project_id: str
    equipment_tag: str
    property_label: str
    values: list[ValueOut]


def _latest_values(ctx: Ctx, project_ids: list[str]) -> list[tuple[Document, Effective]]:
    documents = list(
        ctx.db.scalars(
            select(Document)
            .where(Document.project_id.in_(project_ids), Document.purged_at.is_(None))
            .options(selectinload(Document.revisions).selectinload(DocumentRevision.document))
        )
    )
    owner = {d.revisions[-1].id: d for d in documents}
    return [(owner[v.source.revision_id], v) for v in current_values(ctx.db, owner)]


def equipment(ctx: Ctx, project_ids: list[str]) -> list[EquipmentOut]:
    """Units and values in the latest revision of every document."""
    found: dict[tuple[str, str], dict[str, list[ValueOut]]] = defaultdict(lambda: {"required": [], "submitted": []})
    for document, value in _latest_values(ctx, project_ids):
        tag = value.source.equipment_tag
        if not tag or value.source.property in {"DOCUMENT_HEADING"}:
            continue
        submitted = document.category == "PRODUCT_DATA" and not on_schedule_page(value)
        side = "submitted" if submitted else "required"
        sides = found[(document.project_id, tag)]
        if value.source.property != "EQUIPMENT_TAG":
            sides[side].append(value_out(value))
    return [EquipmentOut(project_id=p, tag=t, **sides) for (p, t), sides in sorted(found.items())]


def requirement_conflicts(ctx: Ctx, project_ids: list[str]) -> list[ConflictOut]:
    """Requirement documents (schedules, drawings, specifications) that disagree with each other."""
    by_tag: dict[tuple, list[Effective]] = defaultdict(list)
    general: dict[tuple, list[Effective]] = defaultdict(list)
    for document, value in _latest_values(ctx, project_ids):
        source = value.source
        if document.category == "PRODUCT_DATA" or source.property in _SKIP:
            continue
        kind = (source.property, *(value.conditions.get(k, "") for k in _VARIANTS))
        if source.equipment_tag:
            by_tag[(document.project_id, source.equipment_tag, kind)].append(value)
        else:
            general[(document.project_id, kind)].append(value)
    conflicts = []
    for (project_id, tag, kind), values in sorted(by_tag.items()):
        together = values + general.get((project_id, kind), [])
        if len(distinct([v.reading for v in together])) > 1:
            outs = [value_out(v) for v in together]
            conflicts.append(
                ConflictOut(
                    project_id=project_id, equipment_tag=tag, property_label=outs[0].property_label, values=outs
                )
            )
    return conflicts
