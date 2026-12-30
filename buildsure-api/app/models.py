"""Database schema. Extracted values, findings and decisions are append-only: corrections and
re-evaluations add rows and never change what an earlier reviewer saw."""

from datetime import date, datetime
from typing import Any

from sqlalchemy import JSON, Boolean, Date, ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.db import Base, UtcDateTime, Vector, new_id, utcnow


def pk() -> Mapped[str]:
    return mapped_column(String(36), primary_key=True, default=new_id)


def fk(target: str, *, nullable: bool = False, index: bool = True, cascade: bool = False) -> Any:
    return mapped_column(
        String(36),
        ForeignKey(target, ondelete="CASCADE" if cascade else None),
        nullable=nullable,
        index=index,
    )


def created() -> Mapped[datetime]:
    return mapped_column(UtcDateTime, default=utcnow, index=True)


# --- Identity -------------------------------------------------------------------------------------


class Organization(Base):
    __tablename__ = "organizations"
    id: Mapped[str] = pk()
    name: Mapped[str] = mapped_column(String(200))
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False)
    settings: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = created()


class User(Base):
    __tablename__ = "users"
    id: Mapped[str] = pk()
    email: Mapped[str] = mapped_column(String(320), unique=True)
    name: Mapped[str] = mapped_column(String(200))
    title: Mapped[str] = mapped_column(String(200), default="")
    password_hash: Mapped[str | None] = mapped_column(String(255))
    mfa_secret: Mapped[str | None] = mapped_column(String(64))
    mfa_enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    mfa_last_step: Mapped[int] = mapped_column(Integer, default=0)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    preferences: Mapped[dict] = mapped_column(JSON, default=dict)
    failed_logins: Mapped[int] = mapped_column(Integer, default=0)
    locked_until: Mapped[datetime | None] = mapped_column(UtcDateTime)
    created_at: Mapped[datetime] = created()


class OrgMembership(Base):
    __tablename__ = "org_memberships"
    __table_args__ = (UniqueConstraint("organization_id", "user_id"),)
    id: Mapped[str] = pk()
    organization_id: Mapped[str] = fk("organizations.id")
    user_id: Mapped[str] = fk("users.id")
    role: Mapped[str] = mapped_column(String(32))
    organization: Mapped[Organization] = relationship()
    user: Mapped[User] = relationship()


class UserSession(Base):
    __tablename__ = "user_sessions"
    id: Mapped[str] = pk()
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    user_id: Mapped[str] = fk("users.id")
    organization_id: Mapped[str | None] = fk("organizations.id", nullable=True)
    mfa_passed: Mapped[bool] = mapped_column(Boolean, default=False)
    expires_at: Mapped[datetime] = mapped_column(UtcDateTime)
    last_seen_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow)
    created_at: Mapped[datetime] = created()
    user: Mapped[User] = relationship()


class PasswordToken(Base):
    """One-time link used for password resets and for new members choosing their first password."""

    __tablename__ = "password_tokens"
    id: Mapped[str] = pk()
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    user_id: Mapped[str] = fk("users.id")
    expires_at: Mapped[datetime] = mapped_column(UtcDateTime)
    used_at: Mapped[datetime | None] = mapped_column(UtcDateTime)


# --- Projects -------------------------------------------------------------------------------------


class Project(Base):
    __tablename__ = "projects"
    __table_args__ = (UniqueConstraint("organization_id", "number"),)
    id: Mapped[str] = pk()
    organization_id: Mapped[str] = fk("organizations.id")
    number: Mapped[str] = mapped_column(String(50))
    name: Mapped[str] = mapped_column(String(200))
    type: Mapped[str] = mapped_column(String(50))
    location: Mapped[str] = mapped_column(String(200), default="")
    status: Mapped[str] = mapped_column(String(20), default="ACTIVE")
    description: Mapped[str] = mapped_column(Text, default="")
    manager_id: Mapped[str | None] = fk("users.id", nullable=True)
    start_date: Mapped[date | None] = mapped_column(Date)
    completion_date: Mapped[date | None] = mapped_column(Date)
    created_at: Mapped[datetime] = created()
    manager: Mapped[User | None] = relationship()
    members: Mapped[list["ProjectMember"]] = relationship(cascade="all, delete-orphan")


class ProjectMember(Base):
    __tablename__ = "project_members"
    __table_args__ = (UniqueConstraint("project_id", "user_id"),)
    id: Mapped[str] = pk()
    project_id: Mapped[str] = fk("projects.id")
    user_id: Mapped[str] = fk("users.id")
    role: Mapped[str] = mapped_column(String(32))
    user: Mapped[User] = relationship()


# --- Documents and extraction ---------------------------------------------------------------------


class Document(Base):
    __tablename__ = "documents"
    id: Mapped[str] = pk()
    project_id: Mapped[str] = fk("projects.id")
    title: Mapped[str] = mapped_column(String(300))
    number: Mapped[str] = mapped_column(String(80), default="")
    category: Mapped[str] = mapped_column(String(32), index=True)
    created_by_id: Mapped[str] = fk("users.id", index=False)
    created_at: Mapped[datetime] = created()
    purged_at: Mapped[datetime | None] = mapped_column(UtcDateTime)
    project: Mapped[Project] = relationship()
    revisions: Mapped[list["DocumentRevision"]] = relationship(
        back_populates="document", order_by="DocumentRevision.sequence"
    )


class DocumentRevision(Base):
    __tablename__ = "document_revisions"
    __table_args__ = (UniqueConstraint("document_id", "sequence"),)
    id: Mapped[str] = pk()
    document_id: Mapped[str] = fk("documents.id")
    sequence: Mapped[int] = mapped_column(Integer)
    label: Mapped[str] = mapped_column(String(40))
    filename: Mapped[str] = mapped_column(String(255))
    sha256: Mapped[str] = mapped_column(String(64), index=True)
    size_bytes: Mapped[int] = mapped_column(Integer)
    page_count: Mapped[int] = mapped_column(Integer, default=0)
    storage_key: Mapped[str] = mapped_column(String(300))
    status: Mapped[str] = mapped_column(String(20), default="UPLOADED")
    status_detail: Mapped[str] = mapped_column(Text, default="")
    uploaded_by_id: Mapped[str] = fk("users.id", index=False)
    created_at: Mapped[datetime] = created()
    document: Mapped[Document] = relationship(back_populates="revisions")
    uploaded_by: Mapped[User] = relationship()
    pages: Mapped[list["Page"]] = relationship(order_by="Page.number")


class Page(Base):
    __tablename__ = "pages"
    __table_args__ = (UniqueConstraint("revision_id", "number"),)
    id: Mapped[str] = pk()
    revision_id: Mapped[str] = fk("document_revisions.id")
    number: Mapped[int] = mapped_column(Integer)
    width: Mapped[float]  # unrotated page size in PDF points
    height: Mapped[float]
    rotation: Mapped[int] = mapped_column(Integer, default=0)
    text: Mapped[str] = mapped_column(Text, default="")
    text_source: Mapped[str] = mapped_column(String(16), default="TEXT_LAYER")  # TEXT_LAYER | OCR | NONE
    included: Mapped[bool] = mapped_column(Boolean, default=True)  # reviewers can leave pages out


class ExtractionRun(Base):
    __tablename__ = "extraction_runs"
    id: Mapped[str] = pk()
    revision_id: Mapped[str] = fk("document_revisions.id")
    is_current: Mapped[bool] = mapped_column(Boolean, default=True)
    status: Mapped[str] = mapped_column(String(20), default="RUNNING")  # RUNNING | SUCCEEDED | FAILED
    method: Mapped[str] = mapped_column(String(80))
    method_version: Mapped[str] = mapped_column(String(40))
    summary: Mapped[dict] = mapped_column(JSON, default=dict)
    error: Mapped[str] = mapped_column(Text, default="")
    started_at: Mapped[datetime] = created()
    finished_at: Mapped[datetime | None] = mapped_column(UtcDateTime)
    revision: Mapped[DocumentRevision] = relationship()


class ExtractedValue(Base):
    """One value as read from a document. Never updated; see ValueCorrection."""

    __tablename__ = "extracted_values"
    __table_args__ = (Index("ix_values_lookup", "revision_id", "property"),)
    id: Mapped[str] = pk()
    run_id: Mapped[str] = fk("extraction_runs.id")
    revision_id: Mapped[str] = fk("document_revisions.id", index=False)
    equipment_tag: Mapped[str | None] = mapped_column(String(80), index=True)  # None = whole document
    property: Mapped[str] = mapped_column(String(40))
    raw_text: Mapped[str] = mapped_column(Text)
    value: Mapped[str] = mapped_column(String(200))  # decimal kept as text, exactly as printed
    unit: Mapped[str] = mapped_column(String(30), default="")
    conditions: Mapped[dict] = mapped_column(JSON, default=dict)
    page_number: Mapped[int] = mapped_column(Integer)
    bbox: Mapped[list] = mapped_column(JSON)  # [x0, top, x1, bottom], points, unrotated, origin top left
    method: Mapped[str] = mapped_column(String(40))
    model_confidence: Mapped[float | None]
    verification: Mapped[str] = mapped_column(String(20), default="UNVERIFIED")
    verification_method: Mapped[str] = mapped_column(String(80), default="")
    verification_detail: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = created()
    revision: Mapped[DocumentRevision] = relationship()
    run: Mapped["ExtractionRun"] = relationship()
    corrections: Mapped[list["ValueCorrection"]] = relationship(order_by="ValueCorrection.created_at")


class ValueCorrection(Base):
    __tablename__ = "value_corrections"
    id: Mapped[str] = pk()
    value_id: Mapped[str] = fk("extracted_values.id")
    user_id: Mapped[str] = fk("users.id", index=False)
    old_value: Mapped[str] = mapped_column(String(200))
    old_unit: Mapped[str] = mapped_column(String(30))
    old_conditions: Mapped[dict] = mapped_column(JSON, default=dict)
    new_value: Mapped[str] = mapped_column(String(200))
    new_unit: Mapped[str] = mapped_column(String(30))
    new_conditions: Mapped[dict] = mapped_column(JSON, default=dict)
    reason: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = created()
    user: Mapped[User] = relationship()


# --- Submittals and compliance --------------------------------------------------------------------


class Submittal(Base):
    __tablename__ = "submittals"
    __table_args__ = (UniqueConstraint("project_id", "number"),)
    id: Mapped[str] = pk()
    project_id: Mapped[str] = fk("projects.id")
    number: Mapped[str] = mapped_column(String(50))
    title: Mapped[str] = mapped_column(String(300))
    spec_section: Mapped[str] = mapped_column(String(80), default="")
    manufacturer: Mapped[str] = mapped_column(String(120), default="")
    status: Mapped[str] = mapped_column(String(32), default="DRAFT")
    equipment_tags: Mapped[list] = mapped_column(JSON, default=list)
    due_date: Mapped[date | None] = mapped_column(Date)
    priority: Mapped[str] = mapped_column(String(10), default="NORMAL")
    needed_on_site: Mapped[date | None] = mapped_column(Date)
    lead_time_weeks: Mapped[int | None] = mapped_column(Integer)  # from approval to delivery
    revision: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    supersedes_id: Mapped[str | None] = fk("submittals.id", nullable=True)  # the version that was sent back
    reviewer_id: Mapped[str | None] = fk("users.id", nullable=True)
    created_by_id: Mapped[str] = fk("users.id", index=False)
    created_at: Mapped[datetime] = created()
    project: Mapped[Project] = relationship()
    reviewer: Mapped[User | None] = relationship(foreign_keys=[reviewer_id])
    created_by: Mapped[User] = relationship(foreign_keys=[created_by_id])
    documents: Mapped[list["SubmittalDocument"]] = relationship(cascade="all, delete-orphan")
    official_decisions: Mapped[list["SubmittalDecision"]] = relationship(order_by="SubmittalDecision.created_at")


class SubmittalDocument(Base):
    __tablename__ = "submittal_documents"
    __table_args__ = (UniqueConstraint("submittal_id", "revision_id"),)
    id: Mapped[str] = pk()
    submittal_id: Mapped[str] = fk("submittals.id")
    revision_id: Mapped[str] = fk("document_revisions.id")
    role: Mapped[str] = mapped_column(String(20))  # PRODUCT_DATA | SCHEDULE | SPECIFICATION | DRAWING
    revision: Mapped[DocumentRevision] = relationship()


class ReviewTime(Base):
    """Active time spent in the review workspace, one row per person and submittal."""

    __tablename__ = "review_times"
    __table_args__ = (UniqueConstraint("submittal_id", "user_id"),)
    id: Mapped[str] = pk()
    submittal_id: Mapped[str] = fk("submittals.id")
    user_id: Mapped[str] = fk("users.id", index=False)
    seconds: Mapped[int] = mapped_column(Integer, default=0)
    updated_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow)


class EquipmentMatch(Base):
    __tablename__ = "equipment_matches"
    __table_args__ = (UniqueConstraint("submittal_id", "scheduled_tag"),)
    id: Mapped[str] = pk()
    submittal_id: Mapped[str] = fk("submittals.id")
    scheduled_tag: Mapped[str] = mapped_column(String(80))
    submitted_tag: Mapped[str | None] = mapped_column(String(80))
    status: Mapped[str] = mapped_column(String(16))  # EXACT | SUGGESTED | CONFIRMED | UNMATCHED
    confirmed_by_id: Mapped[str | None] = fk("users.id", nullable=True, index=False)
    confirmed_at: Mapped[datetime | None] = mapped_column(UtcDateTime)
    confirmed_by: Mapped[User | None] = relationship()


class RuleVersion(Base):
    """Published versions are never edited. Changing a parameter creates the next version."""

    __tablename__ = "rule_versions"
    __table_args__ = (UniqueConstraint("organization_id", "rule_id", "version"),)
    id: Mapped[str] = pk()
    organization_id: Mapped[str] = fk("organizations.id")
    rule_id: Mapped[str] = mapped_column(String(60), index=True)
    version: Mapped[int] = mapped_column(Integer)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    property: Mapped[str] = mapped_column(String(40))
    title: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(Text)
    params: Mapped[dict] = mapped_column(JSON, default=dict)
    change_reason: Mapped[str] = mapped_column(Text, default="")
    created_by_id: Mapped[str | None] = fk("users.id", nullable=True, index=False)
    approved_by_id: Mapped[str | None] = fk("users.id", nullable=True, index=False)
    approved_at: Mapped[datetime | None] = mapped_column(UtcDateTime)
    approval_note: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = created()
    approved_by: Mapped[User | None] = relationship(foreign_keys=[approved_by_id])


class ComplianceRun(Base):
    __tablename__ = "compliance_runs"
    id: Mapped[str] = pk()
    submittal_id: Mapped[str] = fk("submittals.id")
    trigger: Mapped[str] = mapped_column(String(40))  # EVALUATE | VALUE_CORRECTED | MATCH_CONFIRMED
    overall: Mapped[str] = mapped_column(String(20))
    counts: Mapped[dict] = mapped_column(JSON, default=dict)
    created_by_id: Mapped[str] = fk("users.id", index=False)
    created_at: Mapped[datetime] = created()
    created_by: Mapped[User] = relationship()


class Finding(Base):
    __tablename__ = "findings"
    __table_args__ = (Index("ix_findings_current", "submittal_id", "is_current"),)
    id: Mapped[str] = pk()
    submittal_id: Mapped[str] = fk("submittals.id", index=False)
    run_id: Mapped[str] = fk("compliance_runs.id")
    previous_id: Mapped[str | None] = fk("findings.id", nullable=True)
    is_current: Mapped[bool] = mapped_column(Boolean, default=True)
    equipment_tag: Mapped[str | None] = mapped_column(String(80))
    property: Mapped[str] = mapped_column(String(40))
    variant: Mapped[str] = mapped_column(String(200), default="")  # metric, heating basis or document name
    rule_version_id: Mapped[str] = fk("rule_versions.id")
    provisional: Mapped[bool] = mapped_column(Boolean, default=False)  # rule not approved by an expert
    status: Mapped[str] = mapped_column(String(20), index=True)
    issue: Mapped[str] = mapped_column(String(16), default="")  # see rules.engine.Issue
    reason: Mapped[str] = mapped_column(Text)
    required_value: Mapped[str] = mapped_column(Text, default="")
    submitted_value: Mapped[str] = mapped_column(Text, default="")
    conditions: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = created()
    submittal: Mapped[Submittal] = relationship()
    rule_version: Mapped[RuleVersion] = relationship()
    evidence: Mapped[list["FindingEvidence"]] = relationship()
    decisions: Mapped[list["Decision"]] = relationship(order_by="Decision.created_at")


class FindingEvidence(Base):
    __tablename__ = "finding_evidence"
    id: Mapped[str] = pk()
    finding_id: Mapped[str] = fk("findings.id")
    value_id: Mapped[str] = fk("extracted_values.id")
    side: Mapped[str] = mapped_column(
        String(24)
    )  # REQUIRED | SPECIFICATION | SUBMITTED, or REQUIRED_CONDITION | SUBMITTED_CONDITION
    value: Mapped[ExtractedValue] = relationship()


class Decision(Base):
    """A reviewer's decision about one exact finding version."""

    __tablename__ = "decisions"
    id: Mapped[str] = pk()
    finding_id: Mapped[str] = fk("findings.id")
    user_id: Mapped[str] = fk("users.id", index=False)
    action: Mapped[str] = mapped_column(String(12))  # ACCEPT | REJECT | CLARIFY | DEFER
    comment: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = created()
    user: Mapped[User] = relationship()


class SubmittalDecision(Base):
    """The official outcome, recorded by an authorised person. Never written by software."""

    __tablename__ = "submittal_decisions"
    id: Mapped[str] = pk()
    submittal_id: Mapped[str] = fk("submittals.id")
    user_id: Mapped[str] = fk("users.id", index=False)
    status: Mapped[str] = mapped_column(String(32))
    comment: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = created()
    user: Mapped[User] = relationship()


# --- Collaboration --------------------------------------------------------------------------------


class PagePassage(Base):
    """A piece of page text with its meaning as a vector, for search. Rebuilt whenever the page is read again."""

    __tablename__ = "page_passages"
    id: Mapped[str] = pk()
    revision_id: Mapped[str] = fk("document_revisions.id")
    page_number: Mapped[int] = mapped_column(Integer)
    text: Mapped[str] = mapped_column(Text)
    model: Mapped[str] = mapped_column(String(80))  # vectors of different models cannot be compared
    vector: Mapped[list] = mapped_column(Vector)


class AccessToken(Base):
    """Lets another program read one person's projects. Only its hash is stored."""

    __tablename__ = "access_tokens"
    id: Mapped[str] = pk()
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    name: Mapped[str] = mapped_column(String(80))
    user_id: Mapped[str] = fk("users.id")
    organization_id: Mapped[str] = fk("organizations.id", index=False)
    expires_at: Mapped[datetime] = mapped_column(UtcDateTime)
    last_used_at: Mapped[datetime | None] = mapped_column(UtcDateTime)
    revoked_at: Mapped[datetime | None] = mapped_column(UtcDateTime)
    created_at: Mapped[datetime] = created()
    user: Mapped[User] = relationship()


class RevisionCheck(Base):
    """A person's check of one change between two revisions. Append-only: the latest one counts."""

    __tablename__ = "revision_checks"
    __table_args__ = (Index("ix_revision_checks_pair", "old_revision_id", "new_revision_id"),)
    id: Mapped[str] = pk()
    old_revision_id: Mapped[str] = fk("document_revisions.id", index=False)
    new_revision_id: Mapped[str] = fk("document_revisions.id", index=False)
    old_page: Mapped[int] = mapped_column(Integer)
    new_page: Mapped[int] = mapped_column(Integer)
    change_key: Mapped[str] = mapped_column(String(40))
    summary: Mapped[str] = mapped_column(Text, default="")  # what the person was looking at
    verdict: Mapped[str] = mapped_column(String(16))  # OK | REJECTED | FOLLOW_UP | OPEN (taken back)
    note: Mapped[str] = mapped_column(Text, default="")
    user_id: Mapped[str] = fk("users.id", index=False)
    created_at: Mapped[datetime] = created()
    user: Mapped[User] = relationship()


class Markup(Base):
    """A reviewer's mark on a page. Removed marks are hidden, not deleted, so the record stays complete."""

    __tablename__ = "markups"
    __table_args__ = (UniqueConstraint("revision_id", "number"),)
    id: Mapped[str] = pk()
    revision_id: Mapped[str] = fk("document_revisions.id")
    number: Mapped[int] = mapped_column(Integer)
    page_number: Mapped[int] = mapped_column(Integer)
    kind: Mapped[str] = mapped_column(String(16))  # BOX | CLOUD | ARROW | TEXT | HIGHLIGHT
    points: Mapped[list] = mapped_column(JSON)  # [x0, y0, x1, y1] like other boxes; an arrow runs from first to last
    body: Mapped[str] = mapped_column(Text)
    severity: Mapped[str] = mapped_column(String(16))  # MUST_RESOLVE | ADVISORY
    created_by_id: Mapped[str] = fk("users.id", index=False)
    created_at: Mapped[datetime] = created()
    resolved_by_id: Mapped[str | None] = fk("users.id", nullable=True, index=False)
    resolved_at: Mapped[datetime | None] = mapped_column(UtcDateTime)
    removed_at: Mapped[datetime | None] = mapped_column(UtcDateTime)
    revision: Mapped[DocumentRevision] = relationship()
    created_by: Mapped[User] = relationship(foreign_keys=[created_by_id])
    resolved_by: Mapped[User | None] = relationship(foreign_keys=[resolved_by_id])


class Comment(Base):
    __tablename__ = "comments"
    __table_args__ = (Index("ix_comments_target", "target_type", "target_id"),)
    id: Mapped[str] = pk()
    project_id: Mapped[str] = fk("projects.id")
    target_type: Mapped[str] = mapped_column(String(20))  # DOCUMENT | FINDING | SUBMITTAL | MARKUP
    target_id: Mapped[str] = mapped_column(String(36))
    user_id: Mapped[str] = fk("users.id", index=False)
    body: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = created()
    user: Mapped[User] = relationship()


class Rfi(Base):
    __tablename__ = "rfis"
    __table_args__ = (UniqueConstraint("project_id", "number"),)
    id: Mapped[str] = pk()
    project_id: Mapped[str] = fk("projects.id")
    number: Mapped[str] = mapped_column(String(50))
    subject: Mapped[str] = mapped_column(String(300))
    question: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(16), default="DRAFT")  # DRAFT | OPEN | ANSWERED | CLOSED
    priority: Mapped[str] = mapped_column(String(10), default="NORMAL")
    draft_source: Mapped[str] = mapped_column(String(80), default="HUMAN")  # HUMAN | TEMPLATE | model name
    reviewed_by_id: Mapped[str | None] = fk("users.id", nullable=True, index=False)
    equipment_tags: Mapped[list] = mapped_column(JSON, default=list)
    finding_id: Mapped[str | None] = fk("findings.id", nullable=True)
    assignee_id: Mapped[str | None] = fk("users.id", nullable=True)
    due_date: Mapped[date | None] = mapped_column(Date)
    proposed_answer: Mapped[str] = mapped_column(Text, default="", server_default="")
    cost_impact: Mapped[str] = mapped_column(String(10), default="UNKNOWN", server_default="UNKNOWN")  # | NONE | YES
    schedule_impact: Mapped[str] = mapped_column(String(10), default="UNKNOWN", server_default="UNKNOWN")
    schedule_days: Mapped[int | None] = mapped_column(Integer)
    created_by_id: Mapped[str] = fk("users.id", index=False)
    created_at: Mapped[datetime] = created()
    submitted_at: Mapped[datetime | None] = mapped_column(UtcDateTime)
    project: Mapped[Project] = relationship()
    assignee: Mapped[User | None] = relationship(foreign_keys=[assignee_id])
    created_by: Mapped[User] = relationship(foreign_keys=[created_by_id])
    reviewed_by: Mapped[User | None] = relationship(foreign_keys=[reviewed_by_id])
    references: Mapped[list["RfiReference"]] = relationship(cascade="all, delete-orphan")
    responses: Mapped[list["RfiResponse"]] = relationship(order_by="RfiResponse.created_at")


class RfiReference(Base):
    __tablename__ = "rfi_references"
    id: Mapped[str] = pk()
    rfi_id: Mapped[str] = fk("rfis.id")
    revision_id: Mapped[str] = fk("document_revisions.id")
    page_number: Mapped[int] = mapped_column(Integer)
    bbox: Mapped[list | None] = mapped_column(JSON)
    excerpt: Mapped[str] = mapped_column(Text, default="")
    revision: Mapped[DocumentRevision] = relationship()


class RfiResponse(Base):
    __tablename__ = "rfi_responses"
    id: Mapped[str] = pk()
    rfi_id: Mapped[str] = fk("rfis.id")
    user_id: Mapped[str] = fk("users.id", index=False)
    body: Mapped[str] = mapped_column(Text)
    official: Mapped[bool] = mapped_column(Boolean, default=True, server_default="1")  # False is discussion only
    created_at: Mapped[datetime] = created()
    user: Mapped[User] = relationship()


class Requirement(Base):
    """One clause of a specification, with its place in the document and what a person decided about it."""

    __tablename__ = "requirements"
    __table_args__ = (UniqueConstraint("revision_id", "position"),)
    id: Mapped[str] = pk()
    revision_id: Mapped[str] = fk("document_revisions.id")
    position: Mapped[int] = mapped_column(Integer)
    section: Mapped[str] = mapped_column(String(40), default="")  # 23 74 13
    clause: Mapped[str] = mapped_column(String(40), default="")  # 2.1 A.1
    heading: Mapped[str] = mapped_column(String(200), default="")
    topic: Mapped[str] = mapped_column(String(32), index=True)
    text: Mapped[str] = mapped_column(Text)
    page_number: Mapped[int] = mapped_column(Integer)
    bbox: Mapped[list | None] = mapped_column(JSON)  # None on scanned pages: only the page is known
    equipment_tags: Mapped[list] = mapped_column(JSON, default=list)
    status: Mapped[str] = mapped_column(String(16), default="OPEN")  # OPEN | CONFIRMED | NOT_APPLICABLE
    note: Mapped[str] = mapped_column(Text, default="")
    reviewed_by_id: Mapped[str | None] = fk("users.id", nullable=True, index=False)
    reviewed_at: Mapped[datetime | None] = mapped_column(UtcDateTime)
    created_at: Mapped[datetime] = created()
    revision: Mapped[DocumentRevision] = relationship()
    reviewed_by: Mapped[User | None] = relationship()


class TakeoffRun(Base):
    """One count of one drawing revision: what each sheet is, and which tags its schedules list."""

    __tablename__ = "takeoff_runs"
    id: Mapped[str] = pk()
    revision_id: Mapped[str] = fk("document_revisions.id")
    status: Mapped[str] = mapped_column(String(12), default="QUEUED")  # QUEUED | DONE | FAILED
    error: Mapped[str] = mapped_column(Text, default="")
    sheets: Mapped[list] = mapped_column(JSON, default=list)
    listed: Mapped[dict] = mapped_column(JSON, default=dict)  # tag: page of the schedule or detail
    created_by_id: Mapped[str] = fk("users.id", index=False)
    created_at: Mapped[datetime] = created()
    revision: Mapped[DocumentRevision] = relationship()


class TakeoffItem(Base):
    """One counted unit. The same record drives the marked drawing, the spreadsheet and the estimate."""

    __tablename__ = "takeoff_items"
    __table_args__ = (UniqueConstraint("project_id", "count_id"),)
    id: Mapped[str] = pk()
    project_id: Mapped[str] = fk("projects.id")
    revision_id: Mapped[str] = fk("document_revisions.id")
    count_id: Mapped[str] = mapped_column(String(30))  # ME-VAV-014, never reused
    symbol_class: Mapped[str] = mapped_column(String(12), index=True)
    tag: Mapped[str] = mapped_column(String(80), default="")
    page_number: Mapped[int] = mapped_column(Integer)
    sheet: Mapped[str] = mapped_column(String(40), default="")
    level: Mapped[str] = mapped_column(String(60), default="")
    room: Mapped[str] = mapped_column(String(60), default="")
    bbox: Mapped[list] = mapped_column(JSON)
    also_at: Mapped[list] = mapped_column(JSON, default=list)  # the same unit on other sheets: never counted again
    method: Mapped[str] = mapped_column(String(12))  # TAG | STACKED_TAG | MANUAL
    doubt: Mapped[str] = mapped_column(Text, default="")  # why a person should look closely; empty when nothing is odd
    state: Mapped[str] = mapped_column(String(12), default="PROPOSED")  # PROPOSED | ACCEPTED | REJECTED
    created_by_id: Mapped[str] = fk("users.id", index=False)
    reviewed_by_id: Mapped[str | None] = fk("users.id", nullable=True, index=False)
    reviewed_at: Mapped[datetime | None] = mapped_column(UtcDateTime)
    created_at: Mapped[datetime] = created()
    revision: Mapped[DocumentRevision] = relationship()
    reviewed_by: Mapped[User | None] = relationship(foreign_keys=[reviewed_by_id])
    changes: Mapped[list["TakeoffChange"]] = relationship(order_by="TakeoffChange.created_at")


class TakeoffChange(Base):
    """Every correction or decision about a count, in order. Rows are only added."""

    __tablename__ = "takeoff_changes"
    id: Mapped[str] = pk()
    item_id: Mapped[str] = fk("takeoff_items.id")
    user_id: Mapped[str] = fk("users.id", index=False)
    before: Mapped[dict] = mapped_column(JSON, default=dict)
    after: Mapped[dict] = mapped_column(JSON, default=dict)
    reason: Mapped[str] = mapped_column(String(24), default="")  # MISSED_SYMBOL | DUPLICATE | ...
    note: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = created()
    user: Mapped[User] = relationship()


class PriceItem(Base):
    """The company's own price and labor library. Amounts are decimals kept as text."""

    __tablename__ = "price_items"
    __table_args__ = (UniqueConstraint("organization_id", "code"),)
    id: Mapped[str] = pk()
    organization_id: Mapped[str] = fk("organizations.id")
    code: Mapped[str] = mapped_column(String(40))  # a symbol class such as VAV, or the company's own code
    description: Mapped[str] = mapped_column(String(300))
    unit: Mapped[str] = mapped_column(String(12), default="EA")
    equipment: Mapped[str] = mapped_column(String(20), default="0")
    material: Mapped[str] = mapped_column(String(20), default="0")
    labor_hours: Mapped[str] = mapped_column(String(20), default="0")
    subcontract: Mapped[str] = mapped_column(String(20), default="0")
    source: Mapped[str] = mapped_column(String(300), default="")  # quote, price list, date
    updated_by_id: Mapped[str] = fk("users.id", index=False)
    updated_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow)
    updated_by: Mapped[User] = relationship()


class Estimate(Base):
    __tablename__ = "estimates"
    id: Mapped[str] = pk()
    project_id: Mapped[str] = fk("projects.id")
    name: Mapped[str] = mapped_column(String(200))
    status: Mapped[str] = mapped_column(String(12), default="DRAFT")  # DRAFT | APPROVED
    rates: Mapped[dict] = mapped_column(JSON, default=dict)
    notes: Mapped[str] = mapped_column(Text, default="")  # assumptions and exclusions
    created_by_id: Mapped[str] = fk("users.id", index=False)
    approved_by_id: Mapped[str | None] = fk("users.id", nullable=True, index=False)
    approved_at: Mapped[datetime | None] = mapped_column(UtcDateTime)
    created_at: Mapped[datetime] = created()
    project: Mapped[Project] = relationship()
    created_by: Mapped[User] = relationship(foreign_keys=[created_by_id])
    approved_by: Mapped[User | None] = relationship(foreign_keys=[approved_by_id])
    lines: Mapped[list["EstimateLine"]] = relationship(order_by="EstimateLine.position", cascade="all, delete-orphan")


class EstimateLine(Base):
    __tablename__ = "estimate_lines"
    id: Mapped[str] = pk()
    estimate_id: Mapped[str] = fk("estimates.id")
    position: Mapped[int] = mapped_column(Integer)
    description: Mapped[str] = mapped_column(String(300))
    level: Mapped[str] = mapped_column(String(60), default="")
    basis: Mapped[str] = mapped_column(String(12))  # TAKEOFF | MEASURED | MODEL | ALLOWANCE
    symbol_class: Mapped[str] = mapped_column(String(12), default="")  # with TAKEOFF the count gives the quantity
    quantity: Mapped[str] = mapped_column(String(20), default="0")
    unit: Mapped[str] = mapped_column(String(12), default="EA")
    equipment: Mapped[str] = mapped_column(String(20), default="0")  # per unit, like the next three
    material: Mapped[str] = mapped_column(String(20), default="0")
    labor_hours: Mapped[str] = mapped_column(String(20), default="0")
    subcontract: Mapped[str] = mapped_column(String(20), default="0")
    source: Mapped[str] = mapped_column(String(300), default="")


class ModelImport(Base):
    """A file exported from a BIM program. The original is kept unchanged."""

    __tablename__ = "model_imports"
    id: Mapped[str] = pk()
    project_id: Mapped[str] = fk("projects.id")
    kind: Mapped[str] = mapped_column(String(12))  # BCF | NAVISWORKS | IFC
    filename: Mapped[str] = mapped_column(String(255))
    sha256: Mapped[str] = mapped_column(String(64))
    storage_key: Mapped[str] = mapped_column(String(300))
    summary: Mapped[dict] = mapped_column(JSON, default=dict)
    created_by_id: Mapped[str] = fk("users.id", index=False)
    created_at: Mapped[datetime] = created()
    created_by: Mapped[User] = relationship()


class CoordinationIssue(Base):
    __tablename__ = "coordination_issues"
    __table_args__ = (UniqueConstraint("project_id", "external_id"),)
    id: Mapped[str] = pk()
    project_id: Mapped[str] = fk("projects.id")
    import_id: Mapped[str] = fk("model_imports.id")  # the newest file that holds this issue
    external_id: Mapped[str] = mapped_column(String(120))
    number: Mapped[int] = mapped_column(Integer)
    title: Mapped[str] = mapped_column(String(300))
    description: Mapped[str] = mapped_column(Text, default="")
    location: Mapped[str] = mapped_column(String(200), default="")
    distance_mm: Mapped[float | None]  # negative when the parts overlap
    point: Mapped[list | None] = mapped_column(JSON)  # in the units of the source file
    elements: Mapped[list] = mapped_column(JSON, default=list)  # [{"guid", "name", "system", "file"}]
    source_status: Mapped[str] = mapped_column(String(60), default="")  # as written in the file
    status: Mapped[str] = mapped_column(String(16), default="OPEN")  # OPEN | IN_PROGRESS | RESOLVED | ACCEPTED
    priority: Mapped[str] = mapped_column(String(10), default="NORMAL")
    note: Mapped[str] = mapped_column(Text, default="")
    assignee_id: Mapped[str | None] = fk("users.id", nullable=True)
    rfi_id: Mapped[str | None] = fk("rfis.id", nullable=True)
    resolved_by_id: Mapped[str | None] = fk("users.id", nullable=True, index=False)
    resolved_at: Mapped[datetime | None] = mapped_column(UtcDateTime)
    created_at: Mapped[datetime] = created()
    source: Mapped[ModelImport] = relationship()
    assignee: Mapped[User | None] = relationship(foreign_keys=[assignee_id])
    resolved_by: Mapped[User | None] = relationship(foreign_keys=[resolved_by_id])
    rfi: Mapped["Rfi | None"] = relationship()


class ModelElement(Base):
    """A duct, pipe, fitting or unit from an IFC file, for the read-only parts list."""

    __tablename__ = "model_elements"
    id: Mapped[str] = pk()
    import_id: Mapped[str] = fk("model_imports.id")
    guid: Mapped[str] = mapped_column(String(40), index=True)
    ifc_class: Mapped[str] = mapped_column(String(60))
    name: Mapped[str] = mapped_column(String(300), default="")
    type_name: Mapped[str] = mapped_column(String(300), default="")
    tag: Mapped[str] = mapped_column(String(80), default="")
    system: Mapped[str] = mapped_column(String(200), default="")
    level: Mapped[str] = mapped_column(String(120), default="")
    size: Mapped[str] = mapped_column(String(80), default="")
    length_mm: Mapped[float | None]


class Conversation(Base):
    __tablename__ = "conversations"
    id: Mapped[str] = pk()
    project_id: Mapped[str] = fk("projects.id")
    user_id: Mapped[str] = fk("users.id")
    title: Mapped[str] = mapped_column(String(200))
    created_at: Mapped[datetime] = created()
    messages: Mapped[list["Message"]] = relationship(order_by="Message.created_at", cascade="all, delete-orphan")


class Message(Base):
    __tablename__ = "messages"
    id: Mapped[str] = pk()
    conversation_id: Mapped[str] = fk("conversations.id")
    role: Mapped[str] = mapped_column(String(12))  # USER | ASSISTANT
    body: Mapped[str] = mapped_column(Text)
    mode: Mapped[str] = mapped_column(String(80), default="")  # RECORDS | SEARCH | model name
    table: Mapped[dict | None] = mapped_column(JSON)
    citations: Mapped[list] = mapped_column(JSON, default=list)
    created_at: Mapped[datetime] = created()


class Notification(Base):
    __tablename__ = "notifications"
    id: Mapped[str] = pk()
    organization_id: Mapped[str] = fk("organizations.id")
    user_id: Mapped[str] = fk("users.id")
    kind: Mapped[str] = mapped_column(String(32))
    title: Mapped[str] = mapped_column(String(300))
    link: Mapped[str] = mapped_column(String(300), default="")
    read_at: Mapped[datetime | None] = mapped_column(UtcDateTime)
    created_at: Mapped[datetime] = created()


class SavedFilter(Base):
    __tablename__ = "saved_filters"
    id: Mapped[str] = pk()
    user_id: Mapped[str] = fk("users.id")
    organization_id: Mapped[str] = fk("organizations.id")
    scope: Mapped[str] = mapped_column(String(32))
    name: Mapped[str] = mapped_column(String(80))
    filters: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = created()


# --- Operations -----------------------------------------------------------------------------------


class Job(Base):
    __tablename__ = "jobs"
    id: Mapped[str] = pk()
    kind: Mapped[str] = mapped_column(String(40))
    payload: Mapped[dict] = mapped_column(JSON, default=dict)
    status: Mapped[str] = mapped_column(String(12), default="QUEUED", index=True)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    max_attempts: Mapped[int] = mapped_column(Integer, default=3)
    run_after: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow)
    locked_at: Mapped[datetime | None] = mapped_column(UtcDateTime)
    error: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = created()


class AuditEvent(Base):
    __tablename__ = "audit_events"
    id: Mapped[str] = pk()
    organization_id: Mapped[str] = fk("organizations.id")
    project_id: Mapped[str | None] = fk("projects.id", nullable=True)
    user_id: Mapped[str | None] = fk("users.id", nullable=True)
    action: Mapped[str] = mapped_column(String(60), index=True)
    target_type: Mapped[str] = mapped_column(String(30), default="")
    target_id: Mapped[str] = mapped_column(String(36), default="")
    summary: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = created()
    user: Mapped[User | None] = relationship()
