"""Creates the demo organization. Every value and finding comes from running the real pipeline and rules on
synthetic PDFs; nothing here writes extracted values, findings or evidence directly."""

import io
import sys
from datetime import timedelta

from fastapi import UploadFile
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.agents.hvac_compliance_agent.agent import review_submittal
from app.agents.supervisor import agent as supervisor  # noqa: F401
from app.compliance.queries import current_findings
from app.compliance.router import DecisionIn, decide
from app.compliance.service import check_ready
from app.coordination.router import import_file
from app.core import jobs
from app.core.config import get_settings
from app.core.context import Ctx
from app.core.db import SessionLocal, utcnow
from app.core.permissions import Role
from app.core.security import hash_password
from app.demo import documents as pdf
from app.demo import models as bim
from app.documents.router import add_revision
from app.markups.router import MarkupIn, add_markup
from app.models import Document, DocumentRevision, Organization, OrgMembership, Project, ProjectMember, Submittal, User
from app.models import SubmittalDocument as Link
from app.rfis.router import DraftIn, ResponseIn, SubmitIn, draft_rfi, respond, submit_rfi
from app.rules.registry import install_rules
from app.takeoff.estimates import EstimateIn, NewEstimate, PriceIn, Rates, fill, new_estimate, save_estimate, save_price
from app.takeoff.router import AcceptIn, CountIn, accept, count, takeoff

DEMO_PASSWORD = "demo-password-2026"  # noqa: S105  (refused outside development)


def create_organization(name: str, email: str, person: str, password: str, *, demo: bool = False) -> str:
    with SessionLocal() as db:
        if db.scalar(select(User.id).where(func.lower(User.email) == email.lower())):
            sys.exit("That email address is already in use.")
        org = Organization(name=name, is_demo=demo, settings={})
        user = User(email=email.lower(), name=person, password_hash=hash_password(password))
        db.add_all([org, user])
        db.flush()
        db.add(OrgMembership(organization_id=org.id, user_id=user.id, role=Role.ORG_ADMIN))
        install_rules(db, org.id)
        db.commit()
        return org.id


def seed() -> None:
    if get_settings().env == "production":
        sys.exit("Demo data is not available in production.")
    with SessionLocal() as db:
        if db.scalar(select(Organization.id).where(Organization.is_demo)):
            sys.exit("The demo organization already exists.")
    org_id = create_organization(
        "Meridian Builders (Demo)", "admin@demo.buildsure.example", "Avery Morgan", DEMO_PASSWORD, demo=True
    )
    with SessionLocal() as db:
        _seed(db, db.get(Organization, org_id))
    print("Demo ready. Sign in as admin@demo.buildsure.example or engineer@demo.buildsure.example")
    print(f"Password: {DEMO_PASSWORD}")


def _seed(db: Session, org: Organization) -> None:
    today = utcnow().date()
    admin = db.scalar(select(User).where(User.email == "admin@demo.buildsure.example"))
    admin.title = "Operations Director"
    password = hash_password(DEMO_PASSWORD)
    people: dict[str, tuple[User, Role]] = {}
    for key, name, title, role in (
        ("manager", "Jordan Ellis", "Project Manager", Role.PROJECT_MANAGER),
        ("engineer", "Priya Raman", "Mechanical Engineer", Role.ENGINEER),
        ("reviewer", "Sam Okafor", "Submittal Reviewer", Role.REVIEWER),
        ("contractor", "Casey Lindqvist", "Mechanical Contractor", Role.CONTRACTOR),
        ("viewer", "Robin Hale", "Owner's Representative", Role.READ_ONLY),
    ):
        user = User(email=f"{key}@demo.buildsure.example", name=name, title=title, password_hash=password)
        db.add(user)
        db.flush()
        db.add(OrgMembership(organization_id=org.id, user_id=user.id, role=role))
        people[key] = (user, role)

    def project(number: str, name: str, kind: str, location: str, status: str, start: int, end: int) -> Project:
        row = Project(
            organization_id=org.id, number=number, name=name, type=kind, location=location, status=status,
            description="Demo project with synthetic documents.", manager_id=people["manager"][0].id,
            start_date=today + timedelta(days=start), completion_date=today + timedelta(days=end),
        )  # fmt: skip
        row.members = [ProjectMember(user_id=u.id, role=r) for u, r in people.values()]
        db.add(row)
        db.flush()
        return row

    riverside = project("P-1042", pdf.RIVERSIDE, "HEALTHCARE", "Portland, OR", "ACTIVE", -120, 240)
    warehouse = project("P-1057", pdf.WAREHOUSE, "INDUSTRIAL", "Tacoma, WA", "ACTIVE", -45, 180)
    northgate = project("P-1063", pdf.NORTHGATE, "EDUCATION", "Spokane, WA", "PLANNING", 40, 420)
    db.commit()

    def as_user(key: str) -> Ctx:
        user, role = (admin, Role.ORG_ADMIN) if key == "admin" else people[key]
        return Ctx(db, user, org, role)

    def document(owner: Project, who: str, title: str, number: str, category: str, data: bytes) -> Document:
        ctx = as_user(who)
        row = Document(project_id=owner.id, title=title, number=number, category=category, created_by_id=ctx.user.id)
        db.add(row)
        add_revision(ctx, row, data, f"{number}.pdf", "0", notify=False)
        return row

    docs = {
        "schedule": document(riverside, "manager", "M-601 Rooftop Unit Schedule", "M-601", "SCHEDULE",
                             pdf.schedule(pdf.SCHEDULE_REV0, pdf.RIVERSIDE, "0")),
        "spec": document(riverside, "manager", "23 74 13 Packaged Rooftop Units", "23 74 13", "SPECIFICATION",
                         pdf.specification("14.6", "R-454B", pdf.RIVERSIDE)),
        "data": document(riverside, "contractor", "Northwind RTU Product Data", "NW-RTU-1", "PRODUCT_DATA",
                         pdf.riverside_product_data()),
        "plan": document(riverside, "manager", "M-201 Roof Plan", "M-201", "DRAWING", pdf.roof_plan(pdf.RIVERSIDE, 0)),
        "w_schedule": document(warehouse, "manager", "M-601 Rooftop Unit Schedule", "M-601W", "SCHEDULE",
                               pdf.schedule(pdf.WAREHOUSE_ROWS, pdf.WAREHOUSE, "0")),
        "w_spec": document(warehouse, "manager", "23 74 13 Packaged Rooftop Units", "23 74 13W", "SPECIFICATION",
                           pdf.specification("14.0", "R-32", pdf.WAREHOUSE, voltage="208")),
        "w_data": document(warehouse, "contractor", "Northwind RTU-10 Product Data", "NW-RTU-10", "PRODUCT_DATA",
                           pdf.warehouse_product_data()),
        "n_plans": document(northgate, "manager", "Mechanical Floor Plans", "M-100", "DRAWING",
                            pdf.floor_plans(pdf.NORTHGATE, pdf.NORTHGATE_LEVELS, pdf.NORTHGATE_LISTED)),
        "n_spec": document(northgate, "manager", "23 36 00 Air Terminal Units", "23 36 00", "SPECIFICATION",
                           pdf.section("23 36 00", "Air Terminal Units", pdf.MECHANICAL_SPEC, pdf.NORTHGATE)),
    }  # fmt: skip
    db.commit()
    jobs.run_until_idle()
    db.expire_all()

    def submittal(owner: Project, number: str, title: str, keys: tuple[str, str, str], due: int, priority: str,
                  submit: bool = True) -> Submittal:  # fmt: skip
        ctx = as_user("contractor")
        row = Submittal(
            project_id=owner.id, number=number, title=title, spec_section="23 74 13",
            manufacturer="Northwind Air Systems", priority=priority, due_date=today + timedelta(days=due),
            equipment_tags=[], reviewer_id=people["engineer"][0].id, created_by_id=ctx.user.id,
        )  # fmt: skip
        roles = ("SCHEDULE", "SPECIFICATION", "PRODUCT_DATA")
        row.documents = [Link(revision_id=docs[k].revisions[-1].id, role=r) for k, r in zip(keys, roles, strict=True)]
        db.add(row)
        db.flush()
        ctx.audit("submittal.created", f"Created submittal {number}", project_id=owner.id,
                  target=("SUBMITTAL", row.id))  # fmt: skip
        if submit:
            check_ready(row)
            review_submittal(db, row, ctx.user.id, "EVALUATE")
            ctx.audit("submittal.submitted", f"Sent {number} for review", project_id=owner.id,
                      target=("SUBMITTAL", row.id))  # fmt: skip
        db.commit()
        return row

    main = submittal(riverside, "23-7413-001", "Packaged rooftop units RTU-1 to RTU-4", ("schedule", "spec", "data"),
                     5, "HIGH")  # fmt: skip
    submittal(
        warehouse, "23-7413-001", "Packaged rooftop unit RTU-10", ("w_schedule", "w_spec", "w_data"), -2, "NORMAL"
    )

    engineer = as_user("engineer")
    _estimating_and_coordination(engineer, northgate, docs["n_plans"].revisions[-1].id)
    findings = current_findings(db, [main.id])
    low_airflow = next(f for f in findings if f.property == "AIRFLOW" and f.status == "FAIL")
    decide(low_airflow.id, DecisionIn(action="ACCEPT", comment="Confirmed against the schedule."), engineer)

    heating = next(f for f in findings if f.property == "HEATING_CAPACITY" and f.status == "NEEDS_REVIEW")
    first = draft_rfi(DraftIn(project_id=riverside.id, finding_id=heating.id), engineer)
    submit_rfi(first.id, SubmitIn(reviewed=True), engineer)
    respond(first.id, ResponseIn(body="Heating capacity in the schedule is output. Please provide output capacity."),
            as_user("manager"))  # fmt: skip
    draft_rfi(DraftIn(project_id=riverside.id, question="Which wiring diagrams are required for the rooftop units?"),
              engineer)  # fmt: skip

    # A later schedule revision, so revision comparison has something real to show.
    new = add_revision(as_user("manager"), docs["schedule"], pdf.schedule(pdf.SCHEDULE_REV1, pdf.RIVERSIDE, "1"),
                       "M-601-rev1.pdf", "1", notify=False)  # fmt: skip
    plan = add_revision(as_user("manager"), docs["plan"], pdf.roof_plan(pdf.RIVERSIDE, 1), "M-201-rev1.pdf", "1",
                        notify=False)  # fmt: skip
    db.commit()
    jobs.run_until_idle()
    db.expire_all()
    if db.get(DocumentRevision, new.id).status not in {"READY", "NEEDS_REVIEW"}:
        sys.exit("Demo documents could not be processed. See the log above.")

    for who, kind, severity, points, body in (
        ("engineer", "CLOUD", "MUST_RESOLVE", [670, 255, 725, 320], "Show the size and fire rating of this damper."),
        ("reviewer", "ARROW", "ADVISORY", [430, 470, 330, 505], "Check that the larger duct clears the joists here."),
    ):
        add_markup(MarkupIn(revision_id=plan.id, page_number=1, kind=kind, severity=severity, points=points, body=body),
                   as_user(who))  # fmt: skip


def _estimating_and_coordination(ctx: Ctx, project: Project, plans: str) -> None:
    """Counts, prices, a draft estimate and BIM issues. Level 3 is reviewed; Level 4 is left for the user."""
    count(CountIn(revision_id=plans), ctx)
    jobs.run_until_idle()
    ctx.db.expire_all()
    accept(AcceptIn(ids=[i.id for i in takeoff(project.id, ctx).items if i.level == "Level 3"]), ctx)
    # Invented prices, for demonstration only.
    save_price("VAV", PriceIn(description="VAV terminal unit", equipment="1450", material="180", labor_hours="6.5",
                              source="Invented demo price"), ctx)  # fmt: skip
    save_price("FCU", PriceIn(description="Fan coil unit", equipment="3200", material="420", labor_hours="14",
                              source="Invented demo price"), ctx)  # fmt: skip
    estimate = new_estimate(NewEstimate(project_id=project.id, name="Budget estimate"), ctx)
    rates = Rates(
        labor_rate="98.50", tax_percent="8.9", escalation_percent="3", contingency_percent="5", markup_percent="12"
    )
    save_estimate(estimate.id, EstimateIn(name=estimate.name, rates=rates, notes="Excludes demolition."), ctx)
    fill(estimate.id, ctx)

    clashes = bim.navisworks(
        [
            {"guid": "b7c1", "name": "Clash1", "distance": -0.31, "status": "new", "grid": "C-4 : Level 3",
             "parts": [("48213", "Supply duct 24x16", "Level 3"), ("9921", "Steel beam W12x26", "Structure")]},
            {"guid": "b7c2", "name": "Clash2", "distance": -0.08, "status": "active", "grid": "D-2 : Level 4",
             "parts": [("48377", "VAV-4-02", "Level 4"), ("7730", "Sprinkler main 4 in", "Fire protection")]},
        ]
    )  # fmt: skip
    model = bim.ifc([("Supply duct", "24x16", 5), ("Supply duct", "24x16", 5), ("Return duct", "18x12", 4)], 6)
    for name, data in (("level-3-clashes.xml", clashes), ("mechanical-model.ifc", model)):
        import_file(ctx, project.id, UploadFile(io.BytesIO(data), filename=name))
    jobs.run_until_idle()
    ctx.db.expire_all()
