from fastapi import APIRouter, Query

from app.core.context import CtxDep
from app.core.schemas import Out
from app.search.equipment import ConflictOut, EquipmentOut, equipment, requirement_conflicts
from app.search.service import Citation, RecordHit, search_pages, search_rfis, search_submittals

router = APIRouter(tags=["search"])


class SearchOut(Out):
    pages: list[Citation]
    submittals: list[RecordHit]
    rfis: list[RecordHit]


@router.get("/search", response_model=SearchOut)
def search(ctx: CtxDep, q: str = Query(min_length=2, max_length=200), project_id: str | None = None):
    ids = ctx.project_ids(project_id)
    return SearchOut(
        pages=search_pages(ctx, ids, q), submittals=search_submittals(ctx, ids, q), rfis=search_rfis(ctx, ids, q)
    )


@router.get("/equipment", response_model=list[EquipmentOut])
def list_equipment(ctx: CtxDep, project_id: str | None = None):
    return equipment(ctx, ctx.project_ids(project_id))


@router.get("/equipment/conflicts", response_model=list[ConflictOut])
def list_conflicts(ctx: CtxDep, project_id: str | None = None):
    return requirement_conflicts(ctx, ctx.project_ids(project_id))
