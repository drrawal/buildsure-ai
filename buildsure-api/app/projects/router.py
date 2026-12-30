from datetime import date
from typing import Literal

from fastapi import APIRouter
from pydantic import Field, model_validator
from sqlalchemy import func, select

from app.compliance.queries import finding_counts
from app.core.context import Ctx, CtxDep
from app.core.errors import conflict, invalid
from app.core.permissions import ROLE_PERMISSIONS, Perm, Role
from app.core.schemas import In, Out, UserRef
from app.models import Document, OrgMembership, Project, ProjectMember, Rfi, Submittal

router = APIRouter(prefix="/projects", tags=["projects"])

ProjectType = Literal["HEALTHCARE", "COMMERCIAL", "INDUSTRIAL", "EDUCATION", "RESIDENTIAL", "GOVERNMENT", "OTHER"]
ProjectStatus = Literal["PLANNING", "ACTIVE", "ON_HOLD", "COMPLETED"]


class ProjectIn(In):
    number: str = Field(min_length=1, max_length=50)
    name: str = Field(min_length=1, max_length=200)
    type: ProjectType
    status: ProjectStatus = "ACTIVE"
    location: str = Field(default="", max_length=200)
    description: str = Field(default="", max_length=5000)
    manager_id: str | None = None
    start_date: date | None = None
    completion_date: date | None = None

    @model_validator(mode="after")
    def dates(self) -> "ProjectIn":
        if self.start_date and self.completion_date and self.completion_date < self.start_date:
            raise ValueError("The completion date is before the start date.")
        return self


class MemberOut(Out):
    user: UserRef
    role: Role


class ProjectOut(Out):
    id: str
    number: str
    name: str
    type: ProjectType
    status: ProjectStatus
    location: str
    description: str
    manager: UserRef | None
    start_date: date | None
    completion_date: date | None
    document_count: int = 0
    submittal_count: int = 0
    open_rfi_count: int = 0
    finding_counts: dict[str, int] = {}


class ProjectDetail(ProjectOut):
    members: list[MemberOut]
    my_role: Role
    permissions: list[str]


class MemberIn(In):
    user_id: str
    role: Role


def _counted(ctx: Ctx, projects: list[Project]) -> list[ProjectOut]:
    ids = [p.id for p in projects]

    def count(model, *where) -> dict[str, int]:  # noqa: ANN001
        query = select(model.project_id, func.count()).where(model.project_id.in_(ids), *where)
        return dict(ctx.db.execute(query.group_by(model.project_id)).all())

    documents = count(Document, Document.purged_at.is_(None))
    submittals = count(Submittal)
    rfis = count(Rfi, Rfi.status.in_(["OPEN", "ANSWERED"]))
    findings = finding_counts(ctx.db, ids, by="project")
    results = []
    for project in projects:
        out = ProjectOut.model_validate(project)
        out.document_count = documents.get(project.id, 0)
        out.submittal_count = submittals.get(project.id, 0)
        out.open_rfi_count = rfis.get(project.id, 0)
        out.finding_counts = findings.get(project.id, {})
        results.append(out)
    return results


def _detail(ctx: Ctx, project: Project) -> ProjectDetail:
    role = ctx.project_role(project.id)
    return ProjectDetail(
        **_counted(ctx, [project])[0].model_dump(),
        members=[MemberOut.model_validate(m) for m in project.members],
        my_role=role,
        permissions=sorted(ROLE_PERMISSIONS[role]),
    )


def _check(ctx: Ctx, body: ProjectIn, current: Project | None = None) -> None:
    taken = ctx.db.scalar(
        select(Project.id).where(Project.organization_id == ctx.org.id, Project.number == body.number)
    )
    if taken and (current is None or taken != current.id):
        raise conflict(f"Project number {body.number} is already in use.", "duplicate")
    if body.manager_id and not _in_org(ctx, body.manager_id):
        raise invalid("The project manager is not in your organization.", {"manager_id": "Not a member"})


def _in_org(ctx: Ctx, user_id: str) -> OrgMembership | None:
    return ctx.db.scalar(
        select(OrgMembership).where(OrgMembership.organization_id == ctx.org.id, OrgMembership.user_id == user_id)
    )


def _ensure_member(ctx: Ctx, project: Project, user_id: str | None, role: Role) -> None:
    if user_id and all(m.user_id != user_id for m in project.members):
        project.members.append(ProjectMember(user_id=user_id, role=role))


@router.get("", response_model=list[ProjectOut])
def list_projects(ctx: CtxDep):
    rows = ctx.db.scalars(select(Project).where(Project.id.in_(ctx.project_ids())).order_by(Project.name))
    return _counted(ctx, list(rows))


@router.post("", response_model=ProjectDetail, status_code=201)
def create_project(body: ProjectIn, ctx: CtxDep):
    ctx.require(Perm.PROJECT_CREATE)
    _check(ctx, body)
    project = Project(organization_id=ctx.org.id, **body.model_dump())
    ctx.db.add(project)
    creator_role = Role.PROJECT_ADMIN if ctx.role is Role.ORG_ADMIN else ctx.role
    _ensure_member(ctx, project, ctx.user.id, creator_role)
    _ensure_member(ctx, project, body.manager_id, Role.PROJECT_MANAGER)
    ctx.db.flush()
    ctx.audit("project.created", f"Created project {project.number}", project_id=project.id,
              target=("PROJECT", project.id))  # fmt: skip
    ctx.db.commit()
    ctx.db.refresh(project)
    return _detail(ctx, project)


@router.get("/{project_id}", response_model=ProjectDetail)
def get_project(project_id: str, ctx: CtxDep):
    return _detail(ctx, ctx.project(project_id))


@router.put("/{project_id}", response_model=ProjectDetail)
def update_project(project_id: str, body: ProjectIn, ctx: CtxDep):
    project = ctx.project(project_id, Perm.PROJECT_EDIT)
    _check(ctx, body, project)
    for key, value in body.model_dump().items():
        setattr(project, key, value)
    _ensure_member(ctx, project, body.manager_id, Role.PROJECT_MANAGER)
    ctx.audit("project.updated", f"Edited project {project.number}", project_id=project.id,
              target=("PROJECT", project.id))  # fmt: skip
    ctx.db.commit()
    ctx.db.refresh(project)
    return _detail(ctx, project)


@router.put("/{project_id}/members", response_model=ProjectDetail)
def set_member(project_id: str, body: MemberIn, ctx: CtxDep):
    project = ctx.project(project_id, Perm.PROJECT_MEMBERS)
    mine = ctx.project_role(project_id)
    membership = _in_org(ctx, body.user_id)
    if membership is None:
        raise invalid("That person is not in your organization.")
    existing = next((m for m in project.members if m.user_id == body.user_id), None)
    # Nobody can grant, or take away, permissions they do not hold themselves.
    touched = {body.role} | ({Role(existing.role)} if existing else set())
    if body.role is Role.ORG_ADMIN or any(ROLE_PERMISSIONS[r] - ROLE_PERMISSIONS[mine] for r in touched):
        raise conflict("You cannot assign a role with more access than your own.", "role_too_high")
    if existing:
        existing.role = body.role
    else:
        project.members.append(ProjectMember(user_id=body.user_id, role=body.role))
    ctx.audit("project.member_set", f"Set {membership.user.name} as {body.role} on {project.number}",
              project_id=project.id, target=("USER", body.user_id))  # fmt: skip
    ctx.db.commit()
    ctx.db.refresh(project)
    return _detail(ctx, project)


@router.delete("/{project_id}/members/{user_id}", response_model=ProjectDetail)
def remove_member(project_id: str, user_id: str, ctx: CtxDep):
    project = ctx.project(project_id, Perm.PROJECT_MEMBERS)
    mine = ctx.project_role(project_id)
    member = next((m for m in project.members if m.user_id == user_id), None)
    if member is None:
        raise invalid("That person is not on this project.")
    if ROLE_PERMISSIONS[Role(member.role)] - ROLE_PERMISSIONS[mine]:
        raise conflict("You cannot remove someone with more access than your own.", "role_too_high")
    if user_id == ctx.user.id and ctx.role is not Role.ORG_ADMIN:
        raise conflict("Ask another administrator to remove you from the project.")
    project.members.remove(member)
    ctx.audit("project.member_removed", f"Removed {member.user.name} from {project.number}",
              project_id=project.id, target=("USER", user_id))  # fmt: skip
    ctx.db.commit()
    ctx.db.refresh(project)
    return _detail(ctx, project)
