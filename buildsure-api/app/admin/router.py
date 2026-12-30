"""Team, settings, rules, audit log and service status."""

import socket
from datetime import datetime, timedelta
from typing import Any

import httpx
from fastapi import APIRouter, Query
from pydantic import EmailStr, Field
from redis.exceptions import RedisError
from sqlalchemy import delete, func, select

from app.assistant.skills import SKILLS
from app.auth.router import create_password_link
from app.core import wake
from app.core.config import Settings, get_settings
from app.core.context import Ctx, CtxDep
from app.core.db import utcnow
from app.core.errors import conflict, invalid, not_found
from app.core.permissions import ORG_ONLY, ROLE_PERMISSIONS, Perm, Role
from app.core.schemas import In, Out, UserRef
from app.documents.storage import get_storage
from app.models import (
    AuditEvent,
    Document,
    Job,
    OrgMembership,
    Project,
    ProjectMember,
    RuleVersion,
    User,
    UserSession,
)

router = APIRouter(tags=["administration"])

# --- Team -----------------------------------------------------------------------------------------


class TeamMemberOut(Out):
    id: str
    name: str
    email: str
    title: str
    role: Role
    mfa_enabled: bool
    has_password: bool
    projects: list[str]


class InviteIn(In):
    email: EmailStr
    name: str = Field(min_length=1, max_length=200)
    title: str = Field(default="", max_length=200)
    role: Role


class LinkOut(Out):
    member_id: str
    link: str | None  # None when the person already has an account


class RoleIn(In):
    role: Role


def _members(ctx: Ctx) -> list[OrgMembership]:
    return list(
        ctx.db.scalars(
            select(OrgMembership).join(User).where(OrgMembership.organization_id == ctx.org.id).order_by(User.name)
        )
    )


def _member(ctx: Ctx, user_id: str) -> OrgMembership:
    found = next((m for m in _members(ctx) if m.user_id == user_id), None)
    if found is None:
        raise not_found("Team member")
    return found


def _keep_an_admin(ctx: Ctx, member: OrgMembership) -> None:
    others = [m for m in _members(ctx) if m.role == Role.ORG_ADMIN and m.user_id != member.user_id]
    if member.role == Role.ORG_ADMIN and not others:
        raise conflict("The organization needs at least one administrator.", "last_admin")


@router.get("/people", response_model=list[UserRef])
def people(ctx: CtxDep):
    """Names only, for assignment lists."""
    return [m.user for m in _members(ctx)]


@router.get("/team", response_model=list[TeamMemberOut])
def team(ctx: CtxDep):
    ctx.require(Perm.TEAM_MANAGE)
    names: dict[str, list[str]] = {}
    rows = ctx.db.execute(
        select(ProjectMember.user_id, Project.number)
        .join(Project)
        .where(Project.organization_id == ctx.org.id)
        .order_by(Project.number)
    )
    for user_id, number in rows:
        names.setdefault(user_id, []).append(number)
    return [
        TeamMemberOut(
            id=m.user.id, name=m.user.name, email=m.user.email, title=m.user.title, role=m.role,
            mfa_enabled=m.user.mfa_enabled, has_password=m.user.password_hash is not None,
            projects=names.get(m.user_id, []),
        )
        for m in _members(ctx)
    ]  # fmt: skip


@router.post("/team", response_model=LinkOut, status_code=201)
def invite(body: InviteIn, ctx: CtxDep):
    ctx.require(Perm.TEAM_MANAGE)
    user = ctx.db.scalar(select(User).where(func.lower(User.email) == body.email.lower()))
    if user and any(m.user_id == user.id for m in _members(ctx)):
        raise conflict("That person is already on the team.", "duplicate")
    link = None
    if user is None:
        user = User(email=body.email.lower(), name=body.name, title=body.title)
        ctx.db.add(user)
        ctx.db.flush()
        link = create_password_link(ctx.db, user, hours=72)
    ctx.db.add(OrgMembership(organization_id=ctx.org.id, user_id=user.id, role=body.role))
    ctx.audit("team.added", f"Added {user.name} as {body.role}", target=("USER", user.id))
    ctx.db.commit()
    return LinkOut(member_id=user.id, link=link)


@router.post("/team/{user_id}/password-link", response_model=LinkOut)
def password_link(user_id: str, ctx: CtxDep):
    """A one-time link to choose a new password, for installations without email."""
    ctx.require(Perm.TEAM_MANAGE)
    member = _member(ctx, user_id)
    elsewhere = ctx.db.scalar(
        select(func.count()).where(OrgMembership.user_id == user_id, OrgMembership.organization_id != ctx.org.id)
    )
    if elsewhere:  # otherwise one organization's administrator could take over another's account
        raise conflict("This person also belongs to another organization, so they must reset it themselves.")
    link = create_password_link(ctx.db, member.user, hours=72)
    ctx.audit("team.password_link", f"Created a password link for {member.user.name}", target=("USER", user_id))
    ctx.db.commit()
    return LinkOut(member_id=user_id, link=link)


@router.put("/team/{user_id}/role", response_model=list[TeamMemberOut])
def change_role(user_id: str, body: RoleIn, ctx: CtxDep):
    ctx.require(Perm.TEAM_MANAGE)
    member = _member(ctx, user_id)
    if body.role is not Role.ORG_ADMIN:
        _keep_an_admin(ctx, member)
    member.role = body.role
    ctx.audit("team.role_changed", f"Changed {member.user.name} to {body.role}", target=("USER", user_id))
    ctx.db.commit()
    return team(ctx) if ctx.user.id != user_id or body.role is Role.ORG_ADMIN else []


@router.delete("/team/{user_id}", response_model=list[TeamMemberOut])
def remove_from_team(user_id: str, ctx: CtxDep):
    ctx.require(Perm.TEAM_MANAGE)
    member = _member(ctx, user_id)
    _keep_an_admin(ctx, member)
    if user_id == ctx.user.id:
        raise conflict("You cannot remove yourself.")
    own_projects = select(Project.id).where(Project.organization_id == ctx.org.id)
    ctx.db.execute(
        delete(ProjectMember).where(ProjectMember.user_id == user_id, ProjectMember.project_id.in_(own_projects))
    )
    ctx.db.execute(delete(UserSession).where(UserSession.user_id == user_id, UserSession.organization_id == ctx.org.id))
    ctx.audit("team.removed", f"Removed {member.user.name} from the team", target=("USER", user_id))
    ctx.db.delete(member)
    ctx.db.commit()
    return team(ctx)


class RoleOut(Out):
    role: Role
    permissions: list[str]


class PermissionsOut(Out):
    permissions: list[str]
    organization_only: list[str]
    roles: list[RoleOut]


@router.get("/permissions", response_model=PermissionsOut)
def permissions(ctx: CtxDep):
    return PermissionsOut(
        permissions=[p.value for p in Perm],
        organization_only=sorted(ORG_ONLY),
        roles=[RoleOut(role=r, permissions=sorted(p)) for r, p in ROLE_PERMISSIONS.items()],
    )


# --- Settings -------------------------------------------------------------------------------------


class SkillOut(Out):
    key: str
    title: str
    description: str
    enabled: bool


class SettingsOut(Out):
    organization_name: str
    require_admin_mfa: bool
    retention_days: int | None
    past_retention: int
    manual_review_minutes: int | None
    cloud_models: str
    skills: list[SkillOut]


class SettingsIn(In):
    organization_name: str = Field(min_length=1, max_length=200)
    require_admin_mfa: bool
    retention_days: int | None = Field(default=None, ge=30, le=36500)
    disabled_skills: list[str]
    manual_review_minutes: int | None = Field(default=None, ge=1, le=10000)


@router.get("/settings", response_model=SettingsOut)
def read_settings(ctx: CtxDep):
    saved = ctx.org.settings
    days, past = saved.get("retention_days"), 0
    if days:
        past = ctx.db.scalar(
            select(func.count())
            .select_from(Document)
            .join(Project)
            .where(
                Project.organization_id == ctx.org.id,
                Document.purged_at.is_(None),
                Document.created_at < utcnow() - timedelta(days=days),
            )
        )
    off = set(saved.get("disabled_skills", []))
    return SettingsOut(
        organization_name=ctx.org.name, require_admin_mfa=saved.get("require_admin_mfa", False),
        retention_days=days, past_retention=past,
        manual_review_minutes=saved.get("manual_review_minutes"), cloud_models="NOT_INSTALLED",
        skills=[
            SkillOut(key=s.key, title=s.title, description=s.description, enabled=s.key not in off) for s in SKILLS
        ],
    )  # fmt: skip


@router.put("/settings", response_model=SettingsOut)
def save_settings(body: SettingsIn, ctx: CtxDep):
    ctx.require(Perm.SETTINGS_MANAGE)
    if set(body.disabled_skills) - {s.key for s in SKILLS}:
        raise invalid("Unknown assistant skill.")
    if body.require_admin_mfa and not ctx.user.mfa_enabled:
        raise conflict("Turn on two-step verification for your own account first.", "mfa_required")
    ctx.org.name = body.organization_name
    ctx.org.settings = {**ctx.org.settings, **body.model_dump(exclude={"organization_name"})}
    ctx.audit("settings.changed", "Changed organization settings")
    ctx.db.commit()
    return read_settings(ctx)


class ServiceOut(Out):
    key: str
    title: str
    state: str  # OK | OFF | ERROR
    detail: str


@router.get("/services", response_model=list[ServiceOut])
def services(ctx: CtxDep):
    """Real state of each part of this installation."""
    ctx.require(Perm.SETTINGS_MANAGE)
    config = get_settings()
    kind = "SQLite (development only)" if config.database_url.startswith("sqlite") else "PostgreSQL"
    waiting = ctx.db.scalar(select(func.count()).where(Job.status == "QUEUED"))
    failed = ctx.db.scalar(select(func.count()).where(Job.status == "FAILED"))
    result = [
        ServiceOut(key="database", title="Database", state="OK", detail=kind),
        ServiceOut(key="jobs", title="Document processing", state="ERROR" if failed else "OK",
                   detail=f"{waiting} waiting, {failed} failed"),
        ServiceOut(key="image_check", title="Page image verification",
                   state="OK" if config.require_image_verification else "OFF",
                   detail="Values are re-read from the page image with local OCR"
                   if config.require_image_verification else "Values are checked in the text layer only"),
    ]  # fmt: skip
    if config.storage == "s3":
        try:
            get_storage()
            result.append(ServiceOut(key="files", title="Files", state="OK", detail=f"S3 bucket {config.s3_bucket}"))
        except Exception:  # any network, name or key problem
            result.append(ServiceOut(key="files", title="Files", state="ERROR", detail="The S3 server is not usable"))
    else:
        result.append(ServiceOut(key="files", title="Files", state="OK", detail="A folder on this server"))
    if bell := wake.client():
        try:
            bell.ping()
            result.append(ServiceOut(key="redis", title="Redis", state="OK", detail="Workers start at once"))
        except RedisError:
            result.append(
                ServiceOut(
                    key="redis",
                    title="Redis",
                    state="ERROR",
                    detail="Does not respond. Workers look for work every second instead.",
                )
            )
    else:
        result.append(ServiceOut(key="redis", title="Redis", state="OFF", detail="Workers look for work every second"))
    result += [
        ServiceOut(key="meaning", title="Search by meaning", state="OK" if config.embedding_model else "OFF",
                   detail=config.embedding_model or "Search uses exact words"),
        ServiceOut(key="deep_agent", title="Deep agent", state="OK" if config.deep_agent else "OFF",
                   detail="Answers open questions with read-only tools" if config.deep_agent
                   else "Open questions are answered with document search"),
        ServiceOut(key="mcp", title="MCP server", state="OK" if config.mcp_enabled else "OFF",
                   detail="Read-only, with personal access tokens" if config.mcp_enabled
                   else "Other AI programs cannot connect"),
    ]  # fmt: skip
    if config.ollama_url:
        try:
            tags = httpx.get(f"{config.ollama_url.rstrip('/')}/api/tags", timeout=3).raise_for_status().json()
            ready = any(m.get("name") == config.ollama_model for m in tags.get("models", []))
            detail = config.ollama_model if ready else f"{config.ollama_model} is not downloaded"
            result.append(ServiceOut(key="model", title="Local model", state="OK" if ready else "ERROR", detail=detail))
        except (httpx.HTTPError, ValueError):
            result.append(ServiceOut(key="model", title="Local model", state="ERROR", detail="Ollama does not respond"))
    else:
        result.append(ServiceOut(key="model", title="Local model", state="OFF",
                                 detail="Not configured. The assistant lists records and sources only."))  # fmt: skip
    result.append(
        ServiceOut(key="email", title="Email", state="OK" if config.smtp_host else "OFF",
                   detail=config.smtp_host or "Not configured. Administrators create password links instead.")
    )  # fmt: skip
    result.append(_scanner(config))
    return result


def _scanner(config: Settings) -> ServiceOut:
    if not config.clamav_host:
        return ServiceOut(key="malware", title="Malware scanning", state="OFF",
                          detail="Not configured. Accept files from trusted people only.")  # fmt: skip
    try:
        with socket.create_connection((config.clamav_host, config.clamav_port), timeout=3) as link:
            link.sendall(b"zPING\0")
            ready = link.recv(16).startswith(b"PONG")
    except OSError:
        ready = False
    detail = "ClamAV checks every upload" if ready else "ClamAV does not respond. Uploads are refused."
    return ServiceOut(key="malware", title="Malware scanning", state="OK" if ready else "ERROR", detail=detail)


# --- Rules ----------------------------------------------------------------------------------------


class RuleOut(Out):
    id: str
    rule_id: str
    version: int
    is_active: bool
    property: str
    title: str
    description: str
    params: dict[str, Any]
    change_reason: str
    created_at: datetime
    approved_by: UserRef | None
    approved_at: datetime | None
    approval_note: str


@router.get("/rules", response_model=list[RuleOut])
def rules(ctx: CtxDep):
    return ctx.db.scalars(
        select(RuleVersion)
        .where(RuleVersion.organization_id == ctx.org.id)
        .order_by(RuleVersion.rule_id, RuleVersion.version.desc())
    )


class RuleVersionIn(In):
    params: dict[str, Any]
    change_reason: str = Field(min_length=3, max_length=2000)


def _check_params(old: dict, new: dict) -> None:
    if set(old) != set(new):
        raise invalid("The settings of this rule do not match.")
    for key, value in new.items():
        if key.endswith("_percent"):
            if isinstance(value, bool) or not isinstance(value, int | float) or not 0 <= value <= 100:
                raise invalid("Enter a percentage between 0 and 100.", {key: "0 to 100"})
        elif key == "compatible":
            if not isinstance(value, dict) or not all(
                k.isdigit() and isinstance(v, list) and all(type(n) is int and 100 <= n <= 15000 for n in v)
                for k, v in value.items()
            ):
                raise invalid("List equipment voltages for each system voltage.", {key: "Not valid"})
        elif key == "approved_alternatives" and (
            not isinstance(value, dict)
            or not all(isinstance(v, list) and all(isinstance(r, str) for r in v) for v in value.values())
        ):
            raise invalid("List alternatives for each refrigerant.", {key: "Not valid"})


def _active(ctx: Ctx, rule_id: str) -> RuleVersion:
    rule = ctx.db.scalar(
        select(RuleVersion).where(
            RuleVersion.organization_id == ctx.org.id, RuleVersion.rule_id == rule_id, RuleVersion.is_active
        )
    )
    if rule is None:
        raise not_found("Rule")
    return rule


@router.post("/rules/{rule_id}/versions", response_model=RuleOut, status_code=201)
def new_rule_version(rule_id: str, body: RuleVersionIn, ctx: CtxDep):
    """Earlier versions are kept unchanged. The new one starts unapproved."""
    ctx.require(Perm.RULES_MANAGE)
    old = _active(ctx, rule_id)
    _check_params(old.params, body.params)
    if body.params == old.params:
        raise invalid("Nothing was changed.")
    old.is_active = False
    new = RuleVersion(
        organization_id=ctx.org.id, rule_id=rule_id, version=old.version + 1, property=old.property,
        title=old.title, description=old.description, params=body.params, change_reason=body.change_reason,
        created_by_id=ctx.user.id,
    )  # fmt: skip
    ctx.db.add(new)
    ctx.audit("rule.changed", f"Created {rule_id} version {new.version}", target=("RULE", rule_id))
    ctx.db.commit()
    return new


class ApproveIn(In):
    note: str = Field(min_length=3, max_length=2000)


@router.post("/rules/{rule_id}/approve", response_model=RuleOut)
def approve_rule(rule_id: str, body: ApproveIn, ctx: CtxDep):
    """Record that a domain expert has approved the active version."""
    ctx.require(Perm.RULES_MANAGE)
    rule = _active(ctx, rule_id)
    if rule.approved_at:
        raise conflict("This version is already approved.")
    rule.approved_by_id, rule.approved_at, rule.approval_note = ctx.user.id, utcnow(), body.note
    ctx.audit("rule.approved", f"Recorded approval of {rule_id} version {rule.version}", target=("RULE", rule_id))
    ctx.db.commit()
    ctx.db.refresh(rule)
    return rule


# --- Audit log ------------------------------------------------------------------------------------


class AuditOut(Out):
    id: str
    action: str
    summary: str
    target_type: str
    target_id: str
    project_id: str | None
    user: UserRef | None
    created_at: datetime


class AuditPage(Out):
    items: list[AuditOut]
    total: int


@router.get("/audit", response_model=AuditPage)
def audit_log(
    ctx: CtxDep, action: str = "", page: int = Query(default=1, ge=1), page_size: int = Query(default=50, le=200)
):
    ctx.require(Perm.AUDIT_VIEW)
    where = [AuditEvent.organization_id == ctx.org.id]
    if action:
        where.append(AuditEvent.action.startswith(action, autoescape=True))
    return AuditPage(
        total=ctx.db.scalar(select(func.count()).select_from(AuditEvent).where(*where)),
        items=list(
            ctx.db.scalars(
                select(AuditEvent)
                .where(*where)
                .order_by(AuditEvent.created_at.desc())
                .offset((page - 1) * page_size)
                .limit(page_size)
            )
        ),
    )
