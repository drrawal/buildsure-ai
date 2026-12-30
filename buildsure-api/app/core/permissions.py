"""Role permissions. The UI hides what a role cannot do; this module is what actually enforces it."""

from enum import StrEnum


class Role(StrEnum):
    ORG_ADMIN = "ORG_ADMIN"
    PROJECT_ADMIN = "PROJECT_ADMIN"
    PROJECT_MANAGER = "PROJECT_MANAGER"
    ENGINEER = "ENGINEER"
    REVIEWER = "REVIEWER"
    CONTRACTOR = "CONTRACTOR"
    READ_ONLY = "READ_ONLY"


class Perm(StrEnum):
    PROJECT_CREATE = "project.create"
    PROJECT_EDIT = "project.edit"
    PROJECT_MEMBERS = "project.members"
    DOCUMENT_UPLOAD = "document.upload"
    DOCUMENT_PURGE = "document.purge"
    SUBMITTAL_EDIT = "submittal.edit"
    SUBMITTAL_DECIDE = "submittal.decide"  # the official outcome
    COMPLIANCE_RUN = "compliance.run"
    VALUE_CORRECT = "value.correct"
    FINDING_DECIDE = "finding.decide"
    RFI_EDIT = "rfi.edit"
    RFI_RESPOND = "rfi.respond"
    COMMENT = "comment.create"
    TAKEOFF_EDIT = "takeoff.edit"  # count equipment, accept or correct counts, disposition requirements
    ESTIMATE_MANAGE = "estimate.manage"  # see and change prices; also needed to read an estimate
    COORDINATION_EDIT = "coordination.edit"
    REPORT_EXPORT = "report.export"
    TEAM_MANAGE = "team.manage"
    SETTINGS_MANAGE = "settings.manage"
    RULES_MANAGE = "rules.manage"
    AUDIT_VIEW = "audit.view"


P = Perm
_ALL = frozenset(Perm)
_PROJECT = frozenset(
    {P.PROJECT_EDIT, P.PROJECT_MEMBERS, P.DOCUMENT_UPLOAD, P.SUBMITTAL_EDIT, P.COMPLIANCE_RUN,
     P.RFI_EDIT, P.RFI_RESPOND, P.COMMENT, P.REPORT_EXPORT, P.TAKEOFF_EDIT, P.ESTIMATE_MANAGE, P.COORDINATION_EDIT}
)  # fmt: skip

ROLE_PERMISSIONS: dict[Role, frozenset[Perm]] = {
    Role.ORG_ADMIN: _ALL,
    Role.PROJECT_ADMIN: _PROJECT
    | {P.PROJECT_CREATE, P.DOCUMENT_PURGE, P.VALUE_CORRECT, P.FINDING_DECIDE, P.SUBMITTAL_DECIDE},
    Role.PROJECT_MANAGER: _PROJECT | {P.PROJECT_CREATE},
    Role.ENGINEER: frozenset(
        {
            P.DOCUMENT_UPLOAD,
            P.SUBMITTAL_EDIT,
            P.SUBMITTAL_DECIDE,
            P.COMPLIANCE_RUN,
            P.VALUE_CORRECT,
            P.FINDING_DECIDE,
            P.RFI_EDIT,
            P.RFI_RESPOND,
            P.COMMENT,
            P.REPORT_EXPORT,
            P.TAKEOFF_EDIT,
            P.ESTIMATE_MANAGE,
            P.COORDINATION_EDIT,
        }
    ),  # fmt: skip
    Role.REVIEWER: frozenset(
        {
            P.COMPLIANCE_RUN,
            P.VALUE_CORRECT,
            P.FINDING_DECIDE,
            P.RFI_EDIT,
            P.COMMENT,
            P.REPORT_EXPORT,
            P.TAKEOFF_EDIT,
            P.COORDINATION_EDIT,
        }
    ),
    Role.CONTRACTOR: frozenset({P.DOCUMENT_UPLOAD, P.SUBMITTAL_EDIT, P.RFI_EDIT, P.COMMENT}),
    Role.READ_ONLY: frozenset(),
}

# Organization-wide permissions never come from a project role.
ORG_ONLY = frozenset({P.PROJECT_CREATE, P.TEAM_MANAGE, P.SETTINGS_MANAGE, P.RULES_MANAGE, P.AUDIT_VIEW})
