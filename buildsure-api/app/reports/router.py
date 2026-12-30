from typing import Literal

from fastapi import APIRouter, Response

from app.core.context import CtxDep
from app.core.db import utcnow
from app.core.permissions import Perm
from app.core.schemas import Out
from app.reports.builder import REPORTS, build, generated_line
from app.reports.render import DOCX, XLSX, to_csv, to_docx, to_pdf, to_xlsx

router = APIRouter(prefix="/reports", tags=["reports"])


class ReportTypeOut(Out):
    key: str
    title: str
    description: str
    needs_submittal: bool


class SectionOut(Out):
    title: str
    columns: list[str]
    rows: list[list[str]]


class ReportOut(Out):
    title: str
    subtitle: str
    notes: list[str]
    sections: list[SectionOut]


FORMATS = {
    "pdf": ("application/pdf", to_pdf),
    "csv": ("text/csv; charset=utf-8", to_csv),
    "xlsx": (XLSX, to_xlsx),
    "docx": (DOCX, to_docx),
}


@router.get("", response_model=list[ReportTypeOut])
def list_reports(ctx: CtxDep):
    return list(REPORTS.values())


@router.get("/{key}", response_model=ReportOut)
def preview(key: str, ctx: CtxDep, project_id: str | None = None, submittal_id: str | None = None):
    return build(ctx, key, project_id, submittal_id)


@router.get("/{key}/export", response_class=Response)
def export(
    key: str, format: Literal["pdf", "csv", "xlsx", "docx"], ctx: CtxDep, project_id: str | None = None,
    submittal_id: str | None = None,
):  # fmt: skip
    scope = project_id
    if submittal_id:
        scope = ctx.submittal(submittal_id, Perm.REPORT_EXPORT).project_id
    elif project_id:
        ctx.project(project_id, Perm.REPORT_EXPORT)
    else:
        ctx.require(Perm.REPORT_EXPORT)
    report = build(ctx, key, project_id, submittal_id)
    media, render = FORMATS[format]
    body = render(report, generated_line(ctx))
    ctx.audit("report.exported", f"Exported {report.title.lower()} as {format.upper()}", project_id=scope,
              target=("REPORT", key))  # fmt: skip
    ctx.db.commit()
    name = f"{key}-{utcnow():%Y%m%d}.{format}"
    return Response(body, media_type=media, headers={"Content-Disposition": f'attachment; filename="{name}"'})
