"""Request context: who is calling, for which organization, and what they may do."""

from dataclasses import dataclass
from datetime import timedelta
from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.db import get_db, utcnow
from app.core.errors import ApiError, not_found
from app.core.permissions import ORG_ONLY, ROLE_PERMISSIONS, Perm, Role
from app.core.security import hash_token
from app.models import (
    AuditEvent,
    Document,
    DocumentRevision,
    Notification,
    Organization,
    OrgMembership,
    Project,
    ProjectMember,
    Rfi,
    Submittal,
    User,
    UserSession,
)

SESSION_COOKIE = "buildsure_session"
Db = Annotated[Session, Depends(get_db)]


def get_session(request: Request, db: Db) -> UserSession:
    """A valid session cookie. MFA and organization may still be outstanding."""
    token = request.cookies.get(SESSION_COOKIE)
    session = db.scalar(select(UserSession).where(UserSession.token_hash == hash_token(token))) if token else None
    now = utcnow()
    idle = timedelta(minutes=get_settings().session_idle_minutes)
    if session is None or session.expires_at < now or session.last_seen_at + idle < now or not session.user.is_active:
        raise ApiError(401, "not_authenticated", "Your session has ended. Sign in again.")
    if now - session.last_seen_at > timedelta(minutes=1):
        session.last_seen_at = now
        db.commit()
    return session


CurrentSession = Annotated[UserSession, Depends(get_session)]


@dataclass
class Ctx:
    db: Session
    user: User
    org: Organization
    role: Role

    # --- authorization ---

    def require(self, perm: Perm) -> None:
        if perm not in ROLE_PERMISSIONS[self.role]:
            raise ApiError(403, "forbidden", "Your role does not allow this action.")
        if (
            perm in {Perm.TEAM_MANAGE, Perm.SETTINGS_MANAGE, Perm.RULES_MANAGE}
            and self.org.settings.get("require_admin_mfa")
            and not self.user.mfa_enabled
        ):
            raise ApiError(403, "mfa_required", "Your organization requires two-step verification for administrators.")

    def project_role(self, project_id: str) -> Role | None:
        if self.role is Role.ORG_ADMIN:
            return Role.ORG_ADMIN
        value = self.db.scalar(
            select(ProjectMember.role).where(
                ProjectMember.project_id == project_id, ProjectMember.user_id == self.user.id
            )
        )
        return Role(value) if value else None

    def project(self, project_id: str, perm: Perm | None = None) -> Project:
        """Load a project the caller may see. Anything else looks like it does not exist."""
        project = self.db.get(Project, project_id)
        if project is None or project.organization_id != self.org.id:
            raise not_found("Project")
        role = self.project_role(project_id)
        if role is None:
            raise not_found("Project")
        if perm and (perm in ORG_ONLY or perm not in ROLE_PERMISSIONS[role]):
            raise ApiError(403, "forbidden", "Your role on this project does not allow this action.")
        return project

    def project_ids(self, only: str | None = None) -> list[str]:
        """Projects the caller may see; `only` narrows to one and fails if it is not visible."""
        if only:
            return [self.project(only).id]
        query = select(Project.id).where(Project.organization_id == self.org.id)
        if self.role is not Role.ORG_ADMIN:
            query = query.join(ProjectMember).where(ProjectMember.user_id == self.user.id)
        return list(self.db.scalars(query))

    def document(self, document_id: str, perm: Perm | None = None) -> Document:
        document = self.db.get(Document, document_id)
        if document is None:
            raise not_found("Document")
        self._visible(document.project_id, "Document", perm)
        return document

    def revision(self, revision_id: str, perm: Perm | None = None) -> DocumentRevision:
        revision = self.db.get(DocumentRevision, revision_id)
        if revision is None:
            raise not_found("Document revision")
        self._visible(revision.document.project_id, "Document revision", perm)
        return revision

    def submittal(self, submittal_id: str, perm: Perm | None = None) -> Submittal:
        submittal = self.db.get(Submittal, submittal_id)
        if submittal is None:
            raise not_found("Submittal")
        self._visible(submittal.project_id, "Submittal", perm)
        return submittal

    def rfi(self, rfi_id: str, perm: Perm | None = None) -> Rfi:
        rfi = self.db.get(Rfi, rfi_id)
        if rfi is None:
            raise not_found("RFI")
        self._visible(rfi.project_id, "RFI", perm)
        return rfi

    def _visible(self, project_id: str, what: str, perm: Perm | None) -> None:
        try:
            self.project(project_id, perm)
        except ApiError as exc:
            raise not_found(what) if exc.status == 404 else exc from None

    def member(self, project_id: str, user_id: str | None) -> str | None:
        """Check that a person being assigned work can actually open the project."""
        if not user_id:
            return None
        membership = self.db.scalar(
            select(OrgMembership).where(OrgMembership.organization_id == self.org.id, OrgMembership.user_id == user_id)
        )
        on_project = self.db.scalar(
            select(ProjectMember.id).where(ProjectMember.project_id == project_id, ProjectMember.user_id == user_id)
        )
        if membership is None or (membership.role != Role.ORG_ADMIN and on_project is None):
            raise ApiError(422, "invalid", "That person is not a member of this project.")
        return user_id

    # --- records ---

    def audit(
        self, action: str, summary: str, *, project_id: str | None = None, target: tuple[str, str] = ("", "")
    ) -> None:
        self.db.add(
            AuditEvent(
                organization_id=self.org.id,
                project_id=project_id,
                user_id=self.user.id,
                action=action,
                target_type=target[0],
                target_id=target[1],
                summary=summary,
            )
        )

    def notify(self, user_id: str | None, kind: str, title: str, link: str) -> None:
        if user_id and user_id != self.user.id:
            notify(self.db, self.org.id, user_id, kind, title, link)


NOTIFICATION_KINDS = {
    "review_assigned": "A submittal is assigned to me for review",
    "clarification": "A reviewer asks for clarification on my submittal",
    "submittal_decided": "An official decision is recorded on my submittal",
    "rfi": "An RFI is assigned to me or answered",
    "revision": "A document used by my submittal gets a new revision",
    "processing": "A document I uploaded finishes processing or fails",
}


def notify(db: Session, org_id: str, user_id: str, kind: str, title: str, link: str) -> None:
    user = db.get(User, user_id)
    if user is None or kind in user.preferences.get("muted_notifications", []):
        return
    db.add(Notification(organization_id=org_id, user_id=user_id, kind=kind, title=title, link=link))


def get_ctx(session: CurrentSession, db: Db) -> Ctx:
    if session.user.mfa_enabled and not session.mfa_passed:
        raise ApiError(401, "mfa_pending", "Enter your verification code to continue.")
    if session.organization_id is None:
        raise ApiError(403, "organization_required", "Choose an organization to continue.")
    membership = db.scalar(
        select(OrgMembership).where(
            OrgMembership.organization_id == session.organization_id,
            OrgMembership.user_id == session.user_id,
        )
    )
    if membership is None:
        raise ApiError(403, "organization_required", "You no longer have access to this organization.")
    return Ctx(db, session.user, membership.organization, Role(membership.role))


CtxDep = Annotated[Ctx, Depends(get_ctx)]
