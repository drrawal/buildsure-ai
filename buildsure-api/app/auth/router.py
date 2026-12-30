import logging
import smtplib
from datetime import timedelta
from email.message import EmailMessage
from typing import Annotated

import pyotp
from fastapi import APIRouter, Response
from pydantic import EmailStr, Field, StringConstraints
from sqlalchemy import delete, func, select, update

from app.core.config import get_settings
from app.core.context import NOTIFICATION_KINDS, SESSION_COOKIE, CtxDep, CurrentSession, Db
from app.core.db import utcnow
from app.core.errors import ApiError, conflict, invalid, not_found
from app.core.permissions import ROLE_PERMISSIONS, Role
from app.core.schemas import In, Ok, Out, datetime
from app.core.security import hash_password, hash_token, new_token, verify_password
from app.models import AccessToken, Organization, OrgMembership, PasswordToken, User, UserSession

router = APIRouter(prefix="/auth", tags=["auth"])
log = logging.getLogger("buildsure.auth")

# Passwords are not trimmed: spaces may be intentional.
Password = Annotated[str, StringConstraints(strip_whitespace=False, min_length=12, max_length=200)]
Code = Annotated[str, StringConstraints(pattern=r"^\d{6}$")]


class LoginIn(In):
    email: EmailStr
    password: Annotated[str, StringConstraints(strip_whitespace=False, min_length=1, max_length=200)]


class OrgOut(Out):
    id: str
    name: str
    is_demo: bool


class MembershipOut(Out):
    organization: OrgOut
    role: Role


class SessionOut(Out):
    """`next_step` tells the UI which screen is still outstanding."""

    next_step: str  # MFA | ORGANIZATION | READY
    organizations: list[MembershipOut] = []


class MeOut(Out):
    id: str
    email: str
    name: str
    title: str
    mfa_enabled: bool
    organization: OrgOut
    role: Role
    permissions: list[str]
    muted_notifications: list[str]
    notification_kinds: dict[str, str]


def _memberships(db: Db, user_id: str) -> list[OrgMembership]:
    return list(db.scalars(select(OrgMembership).where(OrgMembership.user_id == user_id)))


def _state(db: Db, session: UserSession) -> SessionOut:
    if session.user.mfa_enabled and not session.mfa_passed:
        return SessionOut(next_step="MFA")
    orgs = [MembershipOut.model_validate(m) for m in _memberships(db, session.user_id)]
    return SessionOut(next_step="READY" if session.organization_id else "ORGANIZATION", organizations=orgs)


def _record_failure(db: Db, user: User) -> None:
    settings = get_settings()
    db.execute(update(User).where(User.id == user.id).values(failed_logins=User.failed_logins + 1))
    db.refresh(user)
    if user.failed_logins >= settings.max_failed_logins:
        user.locked_until = utcnow() + timedelta(minutes=settings.lockout_minutes)
        user.failed_logins = 0
    db.commit()


def _check_lock(user: User) -> None:
    if user.locked_until and user.locked_until > utcnow():
        raise ApiError(429, "locked", "Too many attempts. Wait a few minutes and try again.")


@router.post("/login", response_model=SessionOut)
def login(body: LoginIn, response: Response, db: Db):
    user = db.scalar(select(User).where(func.lower(User.email) == body.email.lower()))
    if user:
        _check_lock(user)
    if not verify_password(user.password_hash if user else None, body.password) or not user.is_active:
        if user:
            _record_failure(db, user)
        raise ApiError(401, "bad_credentials", "The email or password is not correct.")
    if not user.mfa_enabled:
        user.failed_logins = 0

    settings = get_settings()
    token = new_token()
    memberships = _memberships(db, user.id)
    session = UserSession(
        token_hash=hash_token(token),
        user_id=user.id,
        organization_id=memberships[0].organization_id if len(memberships) == 1 else None,
        expires_at=utcnow() + timedelta(hours=settings.session_hours),
    )
    db.add(session)
    db.execute(delete(UserSession).where(UserSession.expires_at < utcnow()))
    db.commit()
    response.set_cookie(
        SESSION_COOKIE,
        token,
        max_age=settings.session_hours * 3600,
        httponly=True,
        secure=settings.cookie_secure,
        samesite="lax",
        path="/api",
    )
    return _state(db, session)


class CodeIn(In):
    code: Code


def _check_code(db: Db, user: User, secret: str, code: str) -> None:
    """Accept the current code or one 30-second step either side, and never the same step twice."""
    _check_lock(user)
    totp = pyotp.TOTP(secret)
    now_step = int(utcnow().timestamp()) // 30
    for step in (now_step - 1, now_step, now_step + 1):
        if step > user.mfa_last_step and pyotp.utils.strings_equal(totp.at(step * 30), code):
            user.mfa_last_step, user.failed_logins = step, 0
            return
    _record_failure(db, user)
    raise ApiError(422, "bad_code", "That code is not correct or has expired.")


@router.post("/mfa/verify", response_model=SessionOut)
def verify_mfa(body: CodeIn, session: CurrentSession, db: Db):
    if session.user.mfa_enabled and not session.mfa_passed:
        _check_code(db, session.user, session.user.mfa_secret, body.code)
        session.mfa_passed = True
        db.commit()
    return _state(db, session)


@router.get("/session", response_model=SessionOut)
def session_state(session: CurrentSession, db: Db):
    return _state(db, session)


class OrgSelectIn(In):
    organization_id: str


@router.post("/organization", response_model=SessionOut)
def select_organization(body: OrgSelectIn, session: CurrentSession, db: Db):
    if session.user.mfa_enabled and not session.mfa_passed:
        raise ApiError(401, "mfa_pending", "Enter your verification code to continue.")
    if body.organization_id not in {m.organization_id for m in _memberships(db, session.user_id)}:
        raise ApiError(403, "forbidden", "You are not a member of that organization.")
    session.organization_id = body.organization_id
    db.commit()
    return _state(db, session)


@router.post("/logout", response_model=Ok)
def logout(response: Response, session: CurrentSession, db: Db):
    db.delete(session)
    db.commit()
    response.delete_cookie(SESSION_COOKIE, path="/api")
    return Ok()


@router.get("/me", response_model=MeOut)
def me(ctx: CtxDep):
    return MeOut(
        id=ctx.user.id,
        email=ctx.user.email,
        name=ctx.user.name,
        title=ctx.user.title,
        mfa_enabled=ctx.user.mfa_enabled,
        organization=OrgOut.model_validate(ctx.org),
        role=ctx.role,
        permissions=sorted(ROLE_PERMISSIONS[ctx.role]),
        muted_notifications=ctx.user.preferences.get("muted_notifications", []),
        notification_kinds=NOTIFICATION_KINDS,
    )


class ProfileIn(In):
    name: str = Field(min_length=1, max_length=200)
    title: str = Field(default="", max_length=200)
    muted_notifications: list[str] = []


@router.patch("/me", response_model=MeOut)
def update_me(body: ProfileIn, ctx: CtxDep):
    if unknown := set(body.muted_notifications) - set(NOTIFICATION_KINDS):
        raise invalid(f"Unknown notification type: {', '.join(sorted(unknown))}")
    ctx.user.name, ctx.user.title = body.name, body.title
    ctx.user.preferences = {**ctx.user.preferences, "muted_notifications": body.muted_notifications}
    ctx.db.commit()
    return me(ctx)


# --- Passwords ------------------------------------------------------------------------------------


class ForgotIn(In):
    email: EmailStr


class ForgotOut(Out):
    email_configured: bool


def create_password_link(db: Db, user: User, hours: int) -> str:
    token = new_token()
    db.add(PasswordToken(token_hash=hash_token(token), user_id=user.id, expires_at=utcnow() + timedelta(hours=hours)))
    # The token goes in the fragment so it is never sent to a server or written to an access log.
    return f"{get_settings().public_ui_url}/reset-password#{token}"


def _send_reset(to: str, link: str) -> None:
    settings = get_settings()
    message = EmailMessage()
    message["Subject"], message["From"], message["To"] = "Reset your password", settings.smtp_from, to
    message.set_content(f"Use this link within one hour to choose a new password:\n\n{link}\n")
    with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=15) as smtp:
        smtp.starttls()
        if settings.smtp_user:
            smtp.login(settings.smtp_user, settings.smtp_password)
        smtp.send_message(message)


@router.post("/forgot-password", response_model=ForgotOut)
def forgot_password(body: ForgotIn, db: Db):
    """The answer is the same whether or not the account exists."""
    settings = get_settings()
    user = db.scalar(select(User).where(func.lower(User.email) == body.email.lower()))
    if user and user.is_active:
        link = create_password_link(db, user, hours=1)
        db.commit()
        if settings.smtp_host:
            try:
                _send_reset(user.email, link)
            except (OSError, smtplib.SMTPException):
                log.exception("password reset email could not be sent")
        elif settings.env == "development":
            log.warning("Email is not configured. Password reset link: %s", link)
    return ForgotOut(email_configured=bool(settings.smtp_host))


class ResetIn(In):
    token: str = Field(min_length=20, max_length=200)
    password: Password


@router.post("/reset-password", response_model=Ok)
def reset_password(body: ResetIn, db: Db):
    row = db.scalar(select(PasswordToken).where(PasswordToken.token_hash == hash_token(body.token)))
    if row is None or row.used_at or row.expires_at < utcnow():
        raise ApiError(422, "bad_token", "This link has expired or was already used. Request a new one.")
    user = db.get(User, row.user_id)
    user.password_hash, user.failed_logins, user.locked_until = hash_password(body.password), 0, None
    row.used_at = utcnow()
    db.execute(delete(UserSession).where(UserSession.user_id == user.id))
    db.commit()
    return Ok()


class ChangePasswordIn(In):
    current_password: Annotated[str, StringConstraints(strip_whitespace=False, max_length=200)]
    new_password: Password


@router.post("/change-password", response_model=Ok)
def change_password(body: ChangePasswordIn, ctx: CtxDep, session: CurrentSession):
    _check_lock(ctx.user)
    if not verify_password(ctx.user.password_hash, body.current_password):
        _record_failure(ctx.db, ctx.user)
        raise invalid("Your current password is not correct.", {"current_password": "Not correct"})
    ctx.user.password_hash = hash_password(body.new_password)
    ctx.db.execute(delete(UserSession).where(UserSession.user_id == ctx.user.id, UserSession.id != session.id))
    ctx.audit("user.password_changed", "Changed their password")
    ctx.db.commit()
    return Ok()


# --- Two-step verification ------------------------------------------------------------------------


class MfaSetupOut(Out):
    secret: str
    uri: str


@router.post("/mfa/setup", response_model=MfaSetupOut)
def mfa_setup(ctx: CtxDep):
    if ctx.user.mfa_enabled:
        raise invalid("Two-step verification is already on.")
    ctx.user.mfa_secret = pyotp.random_base32()
    ctx.db.commit()
    uri = pyotp.TOTP(ctx.user.mfa_secret).provisioning_uri(ctx.user.email, issuer_name="BuildSure AI")
    return MfaSetupOut(secret=ctx.user.mfa_secret, uri=uri)


@router.post("/mfa/enable", response_model=Ok)
def mfa_enable(body: CodeIn, ctx: CtxDep, session: CurrentSession):
    if ctx.user.mfa_enabled or not ctx.user.mfa_secret:
        raise invalid("Start setup again.")
    _check_code(ctx.db, ctx.user, ctx.user.mfa_secret, body.code)
    ctx.user.mfa_enabled, session.mfa_passed = True, True
    ctx.audit("user.mfa_enabled", "Turned on two-step verification")
    ctx.db.commit()
    return Ok()


class MfaDisableIn(In):
    password: Annotated[str, StringConstraints(strip_whitespace=False, max_length=200)]


@router.post("/mfa/disable", response_model=Ok)
def mfa_disable(body: MfaDisableIn, ctx: CtxDep):
    _check_lock(ctx.user)
    if not verify_password(ctx.user.password_hash, body.password):
        _record_failure(ctx.db, ctx.user)
        raise invalid("Your password is not correct.", {"password": "Not correct"})
    ctx.user.mfa_enabled, ctx.user.mfa_secret, ctx.user.mfa_last_step = False, None, 0
    ctx.audit("user.mfa_disabled", "Turned off two-step verification")
    ctx.db.commit()
    return Ok()


org_router = APIRouter(tags=["auth"])


@org_router.get("/organizations", response_model=list[MembershipOut])
def organizations(ctx: CtxDep):
    return ctx.db.scalars(
        select(OrgMembership).join(Organization).where(OrgMembership.user_id == ctx.user.id).order_by(Organization.name)
    )


# --- Access for other programs ---------------------------------------------------------------------


class TokenOut(Out):
    id: str
    name: str
    created_at: datetime
    expires_at: datetime
    last_used_at: datetime | None


class TokensOut(Out):
    enabled: bool  # whether this installation offers MCP
    url: str
    tokens: list[TokenOut]


class TokenIn(In):
    name: str = Field(min_length=1, max_length=80)
    days: int = Field(default=90, ge=1, le=365)


class NewTokenOut(TokenOut):
    token: str  # shown once


@router.get("/tokens", response_model=TokensOut)
def access_tokens(ctx: CtxDep):
    settings = get_settings()
    rows = ctx.db.scalars(
        select(AccessToken)
        .where(
            AccessToken.user_id == ctx.user.id, AccessToken.organization_id == ctx.org.id,
            AccessToken.revoked_at.is_(None), AccessToken.expires_at > utcnow(),
        )
        .order_by(AccessToken.created_at.desc())
    )  # fmt: skip
    return TokensOut(
        enabled=settings.mcp_enabled, url=f"{settings.public_ui_url.rstrip('/')}/mcp",
        tokens=[TokenOut.model_validate(t) for t in rows],
    )  # fmt: skip


@router.post("/tokens", response_model=NewTokenOut, status_code=201)
def create_access_token(body: TokenIn, ctx: CtxDep):
    """A token reads what its owner may read, through MCP only. It cannot sign in or change anything."""
    if not get_settings().mcp_enabled:
        raise conflict("Access for other programs is turned off on this installation.")
    secret = f"bsr_{new_token()}"
    row = AccessToken(
        token_hash=hash_token(secret), name=body.name, user_id=ctx.user.id, organization_id=ctx.org.id,
        expires_at=utcnow() + timedelta(days=body.days),
    )  # fmt: skip
    ctx.db.add(row)
    ctx.audit("token.created", f"Created the access token “{body.name}”")
    ctx.db.commit()
    return NewTokenOut(**TokenOut.model_validate(row).model_dump(), token=secret)


@router.delete("/tokens/{token_id}", response_model=Ok)
def revoke_access_token(token_id: str, ctx: CtxDep):
    row = ctx.db.get(AccessToken, token_id)
    if row is None or row.user_id != ctx.user.id or row.organization_id != ctx.org.id:
        raise not_found("Access token")
    row.revoked_at = row.revoked_at or utcnow()
    ctx.audit("token.revoked", f"Revoked the access token “{row.name}”")
    ctx.db.commit()
    return Ok()
