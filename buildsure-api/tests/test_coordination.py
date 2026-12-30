"""BIM files: BCF issues, Navisworks clashes and IFC parts."""

import io
import uuid
import zipfile

import pytest
from openpyxl import load_workbook

from app.core import jobs
from app.demo import models as bim

GOLD = {
    "guid": "g-1",
    "name": "Clash1",
    "distance": -0.5,
    "status": "new",
    "grid": "C-4 : Level 3",
    "parts": [("48213", "Supply duct", "L3"), ("9921", "Steel beam", "S")],
}


@pytest.fixture
def project(demo):
    row = {"number": f"C-{uuid.uuid4().hex[:8]}", "name": "C", "type": "OTHER"}
    return demo("admin").ask("POST", "/projects", 201, json=row)["id"]


def send(client, project, data, name="file.bin", expect=201):
    answer = client.ask(
        "POST", "/coordination/import", expect, data={"project_id": project}, files={"file": (name, data)}
    )
    jobs.run_until_idle()
    return answer


def test_clash_reports_become_issues(demo, project):
    answer = send(demo("admin"), project, bim.navisworks([GOLD]), "clash.xml")
    issue = answer["issues"][0]
    assert issue["title"] == "Duct vs Structure: Clash1" and issue["location"] == "C-4 : Level 3"
    assert issue["distance_mm"] == -152.4  # half a foot
    assert [e["name"] for e in issue["elements"]] == ["Supply duct", "Steel beam"] and issue["status"] == "OPEN"


def test_a_newer_export_never_undoes_a_decision(demo, project):
    admin = demo("admin")
    first = send(admin, project, bim.navisworks([GOLD, {**GOLD, "guid": "g-2", "name": "Clash2"}]))
    path = f"/coordination/issues/{first['issues'][0]['id']}"
    admin.ask("PATCH", path, 422, json={"status": "RESOLVED"})
    done = admin.ask("PATCH", path, json={"status": "RESOLVED", "note": "Duct lowered 150 mm"})
    assert done["resolved_by"] and not done["returned"]
    again = send(admin, project, bim.navisworks([{**GOLD, "distance": -0.4, "status": "active"}]))
    kept, gone = again["issues"]
    assert (kept["status"], kept["note"], kept["distance_mm"]) == ("RESOLVED", "Duct lowered 150 mm", -121.9)
    assert kept["returned"] and not kept["gone"] and gone["gone"] and len(again["issues"]) == 2


def test_bcf_issues_and_priorities(demo, project):
    data = bim.bcf(
        [
            {
                "guid": "t-1",
                "title": "Pipe & beam",
                "priority": "Critical",
                "parts": [("0abc", "Pipe")],
                "comment": "Move it",
                "status": "Closed",
            }
        ]
    )
    issue = send(demo("admin"), project, data)["issues"][0]
    assert (issue["title"], issue["priority"], issue["status"]) == ("Pipe & beam", "HIGH", "RESOLVED")
    assert [e["guid"] for e in issue["elements"]] == ["0abc"] and "Move it" in issue["description"]


def test_an_issue_becomes_a_draft_rfi_once(demo, project):
    admin = demo("admin")
    issue = send(admin, project, bim.navisworks([GOLD]))["issues"][0]
    path = f"/coordination/issues/{issue['id']}/rfi"
    rfi = admin.ask("GET", f"/rfis/{admin.ask('POST', path, 201)['rfi_id']}")
    assert rfi["status"] == "DRAFT" and rfi["machine_drafted"] and "overlap by 152 mm (6.00 in)" in rfi["question"]
    admin.ask("POST", path, 409)
    admin.ask("POST", f"/rfis/{rfi['id']}/submit", 422, json={})


def bomb() -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("a/markup.bcf", b" " * (201 * 1024 * 1024))
    return out.getvalue()


ENTITY = b'<?xml version="1.0"?><!DOCTYPE x [<!ENTITY a SYSTEM "file:///c:/windows/win.ini">]>'
ENTITY += b"<exchange><batchtest>&a;</batchtest></exchange>"


@pytest.mark.parametrize(
    "data,status",
    [
        (b"hello", 415),
        (b"%PDF-1.4", 415),
        (b"PK\x03\x04broken", 422),
        (b"<html/>", 422),
        (b"<exchange", 422),
        (ENTITY, 422),
        (b"ISO-10303-21; cut off", 422),
    ],
)
def test_bad_files_are_refused(demo, project, data, status):
    send(demo("admin"), project, data, expect=status)


def test_a_zip_bomb_is_refused(demo, project):
    send(demo("admin"), project, bomb(), expect=422)


def test_parts_list_and_changes_between_models(demo, project):
    admin = demo("admin")
    ducts = [("Supply", "24x16", 5.0), ("Supply", "24x16", 5.0), ("Return", "18x12", 4.0)]
    old = send(admin, project, bim.ifc(ducts, 2), "old.ifc")["imports"][0]
    assert old["summary"]["state"] == "QUEUED"
    new = send(admin, project, bim.ifc(ducts[:1] + ducts[2:], 3), "new.ifc")["imports"][0]
    parts = admin.ask("GET", f"/coordination/models/{new['id']}/parts?compare_to={old['id']}")
    rows = {(p["kind"], p["size"]): (p["count_before"], p["count"], p["length_m"]) for p in parts["parts"]}
    assert rows["Duct segment", "24x16"] == (2, 1, 1.52) and rows["Air terminal", ""] == (2, 3, None)
    assert parts["cut_count"] == 2 and {c["length_mm"] for c in parts["cuts"]} == {1524.0, 1219.2}
    book = load_workbook(io.BytesIO(admin.get(f"/api/v1/coordination/models/{new['id']}/parts/export").content))
    assert "Not approved for fabrication" in book["Parts"]["A3"].value and book["Cut list"]["G6"].value == 1219.2


def test_a_damaged_model_fails_without_harm(demo, project):
    data = b"ISO-10303-21;\nHEADER;\nnonsense((((\nEND-ISO-10303-21;"
    send(demo("admin"), project, data, "bad.ifc")
    record = demo("admin").ask("GET", f"/coordination?project_id={project}")["imports"][0]
    assert record["summary"]["state"] == "FAILED"
    demo("admin").ask("GET", f"/coordination/models/{record['id']}/parts", 409)


def test_the_same_file_twice_is_refused(demo, project):
    data = bim.navisworks([GOLD])
    send(demo("admin"), project, data)
    send(demo("admin"), project, data, expect=409)
