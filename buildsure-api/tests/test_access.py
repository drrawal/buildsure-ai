"""Negative tests: other organizations, other projects and roles without permission."""

import pytest

from app.models import CoordinationIssue, Estimate, Finding, ModelImport, Requirement, Rfi, Submittal, TakeoffItem


@pytest.fixture
def ids(db, riverside, demo):
    document = demo("admin").ask("GET", f"/documents?project_id={riverside['id']}")[0]
    submittal = db.query(Submittal).filter_by(project_id=riverside["id"]).first()
    finding = db.query(Finding).filter_by(submittal_id=submittal.id, is_current=True).first()
    return {
        "project": riverside["id"], "document": document["id"], "revision": document["latest"]["id"],
        "submittal": submittal.id, "finding": finding.id, "value": finding.evidence[0].value_id,
        "rfi": db.query(Rfi).filter_by(project_id=riverside["id"]).first().id,
        "plan": db.query(TakeoffItem).first().revision_id, "count": db.query(TakeoffItem).first().id,
        "requirement": db.query(Requirement).first().id, "spec": db.query(Requirement).first().revision_id,
        "issue": db.query(CoordinationIssue).first().id, "estimate": db.query(Estimate).first().id,
        "model": db.query(ModelImport).filter_by(kind="IFC").first().id,
    }  # fmt: skip


READS = [
    "/projects/{project}", "/documents?project_id={project}", "/documents/{document}", "/documents/{document}/file",
    "/documents/{document}/extraction", "/documents/{document}/revisions", "/submittals/{submittal}",
    "/submittals?project_id={project}", "/compliance/results?submittal_id={submittal}",
    "/compliance/findings/{finding}/history", "/evidence/{value}", "/rfis/{rfi}", "/rfis?project_id={project}",
    "/revisions/impacts?project_id={project}", "/revisions/compare?old_id={revision}&new_id={revision}",
    "/search?q=airflow&project_id={project}", "/equipment?project_id={project}", "/reviews?project_id={project}",
    "/reports/equipment?project_id={project}", "/reports/submittal-compliance?submittal_id={submittal}",
    "/dashboard?project_id={project}", "/activity?project_id={project}", "/agent-runs?project_id={project}",
    "/comments?target_type=FINDING&target_id={finding}", "/assistant/conversations?project_id={project}",
    "/takeoff?project_id={project}", "/requirements?project_id={project}", "/coordination?project_id={project}",
    "/reports/takeoff?project_id={project}", "/reports/requirements?project_id={project}",
]  # fmt: skip


@pytest.mark.parametrize("path", READS)
def test_another_organization_cannot_read(outsider, demo, ids, path):
    outsider.ask("GET", path.format(**ids), 404)
    assert demo("viewer").get("/api/v1" + path.format(**ids)).status_code == 200


def test_another_organization_sees_empty_lists(outsider):
    for path in ("/projects", "/documents", "/submittals", "/rfis", "/reviews", "/equipment", "/activity"):
        assert outsider.ask("GET", path) == []
    assert outsider.ask("GET", "/search?q=airflow")["pages"] == []


@pytest.mark.parametrize(
    "path",
    [
        "/estimates/{estimate}",
        "/estimates/{estimate}/export",
        "/takeoff/marked/{plan}",
        "/coordination/models/{model}/parts",
        "/coordination/models/{model}/parts/export",
    ],
)
def test_new_records_and_files_are_private_to_their_organization(outsider, demo, ids, path):
    outsider.ask("GET", path.format(**ids), 404)
    assert demo("manager").get("/api/v1" + path.format(**ids)).status_code == 200


@pytest.mark.parametrize("path", ["/prices", "/estimates?project_id={project}", "/estimates/{estimate}"])
def test_money_is_only_for_people_who_estimate(demo, ids, path):
    for who in ("contractor", "viewer", "reviewer"):
        demo(who).ask("GET", path.format(**ids), 403)
    assert demo("engineer").get("/api/v1" + path.format(**ids)).status_code == 200


def writes(ids):
    return [
        ("PUT", f"/projects/{ids['project']}", {"number": "X", "name": "X", "type": "OTHER"}),
        ("PATCH", f"/documents/{ids['document']}", {"title": "X"}),
        ("POST", f"/documents/{ids['document']}/reprocess", None),
        ("POST", f"/documents/{ids['document']}/purge", {"reason": "testing"}),
        ("PUT", f"/submittals/{ids['submittal']}", {"number": "X", "title": "X"}),
        ("POST", f"/submittals/{ids['submittal']}/decision", {"status": "APPROVED"}),
        ("POST", "/compliance/evaluate", {"submittal_id": ids["submittal"]}),
        ("POST", f"/evidence/{ids['value']}/corrections", {"value": "1", "unit": "cfm", "reason": "testing"}),
        ("POST", f"/reviews/{ids['finding']}/decision", {"action": "ACCEPT"}),
        ("POST", f"/rfis/{ids['rfi']}/responses", {"body": "X"}),
        ("POST", "/rfis/draft", {"project_id": ids["project"], "question": "Anything here"}),
        ("POST", "/takeoff/count", {"revision_id": ids["plan"]}),
        (
            "POST",
            "/takeoff/items",
            {"revision_id": ids["plan"], "page_number": 1, "bbox": [1, 1, 9, 9], "symbol_class": "VAV"},
        ),
        ("PATCH", f"/takeoff/items/{ids['count']}", {"state": "ACCEPTED"}),
        ("POST", "/takeoff/accept", {"ids": [ids["count"]]}),
        ("PATCH", f"/requirements/{ids['requirement']}", {"status": "CONFIRMED"}),
        ("POST", "/requirements/read", {"revision_id": ids["spec"]}),
        ("PATCH", f"/coordination/issues/{ids['issue']}", {"priority": "HIGH"}),
        ("POST", f"/coordination/issues/{ids['issue']}/rfi", None),
        ("POST", "/estimates", {"project_id": ids["project"], "name": "X"}),
        ("PUT", f"/estimates/{ids['estimate']}", {"name": "X"}),
        ("POST", f"/estimates/{ids['estimate']}/fill", None),
        ("POST", f"/estimates/{ids['estimate']}/approve", {}),
        ("POST", "/comments", {"target_type": "SUBMITTAL", "target_id": ids["submittal"], "body": "X"}),
    ]


def test_another_organization_cannot_write(outsider, ids):
    for method, path, body in writes(ids):
        outsider.ask(method, path, 404, json=body)


def test_read_only_user_cannot_write(demo, ids):
    viewer = demo("viewer")
    for method, path, body in writes(ids):
        viewer.ask(method, path, 403, json=body)


@pytest.mark.parametrize("who", ["manager", "contractor", "reviewer"])
def test_only_authorised_roles_record_official_decisions(demo, ids, who):
    demo(who).ask("POST", f"/submittals/{ids['submittal']}/decision", 403, json={"status": "APPROVED"})


def test_administration_is_for_administrators(demo):
    for path in ("/team", "/audit", "/services"):
        demo("engineer").ask("GET", path, 403)
        demo("admin").ask("GET", path)


def test_a_manager_cannot_grant_more_access_than_their_own(demo, riverside):
    manager = demo("manager")
    viewer = next(m for m in riverside_members(demo, riverside) if m["role"] == "READ_ONLY")
    path = f"/projects/{riverside['id']}/members"
    for role in ("ORG_ADMIN", "PROJECT_ADMIN", "ENGINEER"):
        manager.ask("PUT", path, 409, json={"user_id": viewer["user"]["id"], "role": role})


def riverside_members(demo, riverside):
    return demo("admin").ask("GET", f"/projects/{riverside['id']}")["members"]


def test_project_access_requires_membership(demo):
    admin = demo("admin")
    project = admin.ask("POST", "/projects", 201, json={"number": "P-PRIVATE", "name": "Private", "type": "OTHER"})
    demo("engineer").ask("GET", f"/projects/{project['id']}", 404)
    assert project["id"] not in [p["id"] for p in demo("engineer").ask("GET", "/projects")]


def test_last_administrator_is_protected(demo):
    admin = demo("admin")
    me = admin.ask("GET", "/auth/me")["id"]
    admin.ask("PUT", f"/team/{me}/role", 409, json={"role": "ENGINEER"})
