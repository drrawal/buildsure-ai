"""End-to-end through the HTTP API: upload, process, review, correct, decide, export."""

import csv
import io
import json
import re
import subprocess
import sys
from pathlib import Path

import openpyxl
import pytest

from app.core import jobs
from app.demo import documents as pdf
from tests.conftest import sign_in

ROLES = {"SCHEDULE": "SCHEDULE", "SPECIFICATION": "SPECIFICATION", "PRODUCT_DATA": "PRODUCT_DATA"}


def upload(client, project_id, category, data, expect=201, **fields):
    return client.ask(
        "POST", "/documents", expect, data={"project_id": project_id, "category": category, **fields},
        files={"file": ("test.pdf", data, "application/pdf")},
    )  # fmt: skip


@pytest.fixture
def package(demo, request):
    """A private project with one unit and a submittal waiting to be sent."""
    admin = demo("admin")
    number = f"T-{abs(hash(request.node.name)) % 10**8}"
    project = admin.ask("POST", "/projects", 201, json={"number": number, "name": request.node.name, "type": "OTHER"})
    pid = project["id"]
    row = ["RTU-1", "5,000", "1.5", "180.0", "135.0", "95", "80/67", "200", "14.6", "460/3/60", "40", "50", "2,200",
           "R-454B"]  # fmt: skip
    # The project name is printed on every page, so each test uploads different bytes.
    docs = {
        "SCHEDULE": pdf.schedule([row], number, "0"),
        "SPECIFICATION": pdf.specification("14.6", "R-454B", number),
        "PRODUCT_DATA": pdf.product_data([("RTU-1", pdf.unit_rows(airflow="4,800 CFM @ 1.5 in. w.g."))], number,
                                         [(t, "Attached.") for t in ("Fan Performance", "Wiring Diagram", "Warranty")]),
    }  # fmt: skip
    uploaded = {c: upload(admin, pid, c, data) for c, data in docs.items()}
    submittal = admin.ask(
        "POST", "/submittals", 201,
        json={"project_id": pid, "number": "S-1", "title": "Rooftop unit",
              "documents": [{"revision_id": d["latest"]["id"], "role": ROLES[c]} for c, d in uploaded.items()]},
    )  # fmt: skip
    return admin, pid, submittal["id"], uploaded, row, number


def results(client, sid):
    return client.ask("GET", f"/compliance/results?submittal_id={sid}")


def find(result, prop):
    return next(f for f in result["findings"] if f["property"] == prop)


def test_full_review(package):
    admin, pid, sid, uploaded, row, number = package
    # Sent before processing ends: the review waits, then runs by itself.
    assert admin.ask("POST", f"/submittals/{sid}/submit")["status"] == "PROCESSING"
    jobs.run_until_idle()
    result = results(admin, sid)
    assert result["submittal"]["overall"] == "FAIL"
    assert result["findings"][0]["status"] == "FAIL"  # failures come first
    airflow = find(result, "AIRFLOW")
    assert (airflow["required_value"], airflow["submitted_value"]) == ("5,000 cfm", "4,800 cfm")
    assert airflow["provisional"] is True
    assert {f["property"] for f in result["findings"] if f["status"] in {"FAIL", "NEEDS_REVIEW"}} == {"AIRFLOW"}
    evidence = {e["side"]: e["value"] for e in airflow["evidence"]}
    assert evidence["SUBMITTED"]["raw_text"] == "4,800 CFM @ 1.5 in. w.g."
    assert evidence["SUBMITTED"]["source"]["page_number"] == 1

    # An open failure blocks approval.
    decision = {"status": "APPROVED"}
    blocked = admin.ask("POST", f"/submittals/{sid}/decision", 409, json=decision)
    assert blocked["error"]["code"] == "unresolved_findings"
    # Once a reviewer agrees that it fails, plain approval stays blocked.
    admin.ask("POST", f"/reviews/{airflow['id']}/decision", json={"action": "ACCEPT"})
    blocked = admin.ask("POST", f"/submittals/{sid}/decision", 409, json=decision)
    assert blocked["error"]["code"] == "confirmed_failure"

    # Correcting the value makes a new finding and keeps the old one with its decision.
    vid = evidence["SUBMITTED"]["id"]
    body = {"value": "5,050", "unit": "cfm", "reason": "Misprint confirmed by the manufacturer"}
    corrected = admin.ask("POST", f"/evidence/{vid}/corrections", json=body)
    assert corrected["value"]["verification"] == "HUMAN_CHECKED"
    assert corrected["value"]["corrections"][0]["old_value"] == "4800"
    updated = find(results(admin, sid), "AIRFLOW")
    assert (updated["status"], updated["previous_id"], updated["decision"]) == ("PASS", airflow["id"], None)
    history = admin.ask("GET", f"/compliance/findings/{updated['id']}/history")
    assert [h["status"] for h in history] == ["PASS", "FAIL"]
    assert history[1]["submitted_value"] == "4,800 cfm"
    # A link to the replaced finding leads to the same history.
    assert admin.ask("GET", f"/compliance/findings/{airflow['id']}/history") == history
    assert history[1]["decision"]["action"] == "ACCEPT"
    stale = admin.ask("POST", f"/reviews/{airflow['id']}/decision", 409, json={"action": "REJECT", "comment": "x"})
    assert stale["error"]["code"] == "stale_finding"

    # Processing the document again keeps the correction.
    doc = uploaded["PRODUCT_DATA"]["id"]
    admin.ask("POST", f"/documents/{doc}/reprocess")
    jobs.run_until_idle()
    values = admin.ask("GET", f"/documents/{doc}/extraction")["values"]
    assert next(v for v in values if v["property"] == "AIRFLOW")["display"] == "5,050 cfm"

    assert admin.ask("POST", f"/submittals/{sid}/decision", json=decision)["status"] == "APPROVED"

    # A new revision and a later correction leave the approved record alone.
    changed = [row[0], "6,000", *row[2:]]
    new = upload(admin, pid, "SCHEDULE", pdf.schedule([changed], number, "1"), document_id=uploaded["SCHEDULE"]["id"])
    jobs.run_until_idle()
    assert admin.ask("GET", f"/submittals/{sid}")["status"] == "APPROVED"
    admin.ask("POST", "/compliance/evaluate", 409, json={"submittal_id": sid})
    admin.ask("POST", f"/evidence/{vid}/corrections", json={**body, "value": "4,000"})
    assert find(results(admin, sid), "AIRFLOW")["submitted_value"] == "5,050 cfm"

    old_id, new_id = uploaded["SCHEDULE"]["latest"]["id"], new["latest"]["id"]
    diff = admin.ask("GET", f"/revisions/compare?old_id={old_id}&new_id={new_id}")
    [change] = diff["value_changes"]
    assert (change["old"]["display"], change["new"]["display"]) == ("5,000 cfm", "6,000 cfm")
    assert "approval still stands" in diff["affected_submittals"][0]["recommendation"]
    assert [i["submittal"]["id"] for i in admin.ask("GET", f"/revisions/impacts?project_id={pid}")] == [sid]


def test_evaluating_again_without_changes_adds_no_findings(package):
    admin, _, sid, *_ = package
    jobs.run_until_idle()
    admin.ask("POST", f"/submittals/{sid}/submit")
    before = [f["id"] for f in results(admin, sid)["findings"]]
    admin.ask("POST", "/compliance/evaluate", json={"submittal_id": sid})
    assert [f["id"] for f in results(admin, sid)["findings"]] == before


def test_invalid_corrections_are_refused(package):
    admin, _, sid, *_ = package
    jobs.run_until_idle()
    admin.ask("POST", f"/submittals/{sid}/submit")
    airflow = find(results(admin, sid), "AIRFLOW")
    vid = next(e["value"]["id"] for e in airflow["evidence"] if e["side"] == "SUBMITTED")
    for bad in ({"value": "abc", "unit": "cfm"}, {"value": "5000", "unit": "lb"}, {"value": "5000", "unit": ""},
                {"value": "1", "unit": "cfm"}, {"value": "NaN", "unit": "cfm"}):  # fmt: skip
        admin.ask("POST", f"/evidence/{vid}/corrections", 422, json={**bad, "reason": "testing"})


def test_uncertain_match_needs_a_person(demo, riverside):
    engineer = demo("engineer")
    [submittal] = engineer.ask("GET", f"/submittals?project_id={riverside['id']}")
    sid = submittal["id"]
    detail = engineer.ask("GET", f"/submittals/{sid}")
    assert {m["scheduled_tag"]: m["status"] for m in detail["matches"]}["RTU-2"] == "SUGGESTED"
    unit = [f for f in results(engineer, sid)["findings"] if f["equipment_tag"] == "RTU-2"]
    assert not {f["status"] for f in unit} & {"PASS", "FAIL"}
    engineer.ask("POST", f"/submittals/{sid}/matches", 422, json={"scheduled_tag": "RTU-2", "submitted_tag": "NOPE"})
    engineer.ask("POST", f"/submittals/{sid}/matches", json={"scheduled_tag": "RTU-2", "submitted_tag": "RTU-02"})
    unit = [f for f in results(engineer, sid)["findings"] if f["equipment_tag"] == "RTU-2"]
    by_property = {f["property"]: f["status"] for f in unit}
    assert by_property["EQUIPMENT_TAG"] == by_property["AIRFLOW"] == "PASS"
    assert by_property["MCA"] == "NEEDS_REVIEW"


def test_upload_checks(package):
    admin, pid, _, _, row, number = package
    same = pdf.schedule([row], number, "0")
    assert upload(admin, pid, "SCHEDULE", same, 409)["error"]["code"] == "duplicate_file"
    upload(admin, pid, "SCHEDULE", same, allow_duplicate="true")
    upload(admin, pid, "SCHEDULE", b"<html>not a pdf</html>", 415)


def test_purge_removes_content_and_keeps_the_record(package):
    admin, pid, sid, uploaded, *_ = package
    jobs.run_until_idle()
    admin.ask("POST", f"/submittals/{sid}/submit")
    doc = uploaded["PRODUCT_DATA"]["id"]
    admin.ask("POST", f"/documents/{doc}/purge", json={"reason": "Owner request"})
    admin.ask("GET", f"/documents/{doc}/file", 410)
    # Record ids are random and may contain these digits, so they are left out.
    left = re.sub(r"[0-9a-f]{8}-[0-9a-f-]{27}", "", str(results(admin, sid)))
    assert "4,800" not in left and "'4800'" not in left and "4800 " not in left
    assert not [h for h in admin.ask("GET", f"/search?q=airflow&project_id={pid}")["pages"]
                if h["source"]["document_id"] == doc]  # fmt: skip
    assert admin.ask("GET", f"/documents/{doc}")["purged"] is True
    assert any(e["action"] == "document.purged" for e in admin.ask("GET", "/audit")["items"])


def test_machine_drafted_rfi_needs_review_before_sending(demo, riverside):
    engineer = demo("engineer")
    question = {"project_id": riverside["id"], "question": "Which refrigerant is required?"}
    rfi = engineer.ask("POST", "/rfis/draft", 201, json=question)
    assert rfi["machine_drafted"] and rfi["status"] == "DRAFT" and rfi["references"]
    engineer.ask("POST", f"/rfis/{rfi['id']}/submit", 422, json={"reviewed": False})
    sent = engineer.ask("POST", f"/rfis/{rfi['id']}/submit", json={"reviewed": True})
    assert sent["status"] == "OPEN" and sent["reviewed_by"]["name"] == "Priya Raman"


def test_reports_export_in_every_format(demo, riverside):
    engineer = demo("engineer")
    [submittal] = engineer.ask("GET", f"/submittals?project_id={riverside['id']}")
    for report in engineer.ask("GET", "/reports"):
        scope = f"submittal_id={submittal['id']}" if report["needs_submittal"] else f"project_id={riverside['id']}"
        for kind, start in (("pdf", b"%PDF-"), ("xlsx", b"PK"), ("csv", b"\xef\xbb\xbf")):
            response = engineer.get(f"/api/v1/reports/{report['key']}/export?format={kind}&{scope}")
            assert response.status_code == 200 and response.content.startswith(start), report["key"]
    demo("viewer").ask("GET", f"/reports/equipment/export?format=csv&project_id={riverside['id']}", 403)


def test_spreadsheet_exports_neutralise_formulas():
    from app.reports.builder import Report, Section
    from app.reports.render import to_csv, to_xlsx

    report = Report("T", "=S", [Section("Rows", ["A"], [["=HYPERLINK(1)"], ["safe"]])])
    rows = list(csv.reader(io.StringIO(to_csv(report, "now").decode("utf-8-sig"))))
    assert ["'=HYPERLINK(1)"] in rows
    sheet = openpyxl.load_workbook(io.BytesIO(to_xlsx(report, "now"))).active
    assert all(c.data_type != "f" for row in sheet.iter_rows() for c in row)


def test_failed_processing_is_visible(package, monkeypatch):
    from datetime import timedelta

    from app.agents.supervisor import agent as supervisor
    from app.core.db import utcnow

    admin, _, sid, uploaded, *_ = package

    def broken(*_args):
        raise RuntimeError("simulated reader failure")

    monkeypatch.setattr(supervisor, "read_document", broken)
    real = utcnow
    for hours in range(4):  # move past each retry delay
        monkeypatch.setattr(jobs, "utcnow", lambda h=hours: real() + timedelta(hours=h / 60 * 5))
        jobs.run_until_idle()
    document = admin.ask("GET", f"/documents/{uploaded['SCHEDULE']['id']}")
    assert document["latest"]["status"] == "FAILED"
    assert admin.ask("POST", f"/submittals/{sid}/submit", 409)["error"]["code"] == "document_failed"


def test_dashboard_history_ends_at_the_current_totals(world):
    dashboard = sign_in("admin@demo.buildsure.example").ask("GET", "/dashboard")
    trend = dashboard["trend"]
    assert len(trend) == 366
    assert [d["day"] for d in trend] == sorted(d["day"] for d in trend)
    assert trend[-1]["projects"] == len(dashboard["projects"])
    assert trend[-1]["documents"] == dashboard["total_documents"]
    assert trend[-1]["pending_submittals"] == dashboard["pending_submittals"]
    assert trend[-1]["open_rfis"] == dashboard["open_rfis"]
    assert all(value >= 0 for day in trend for key, value in day.items() if key != "day")
    assert trend[0]["documents"] == 0


def test_review_progress_time_and_pilot_report(world):
    admin = sign_in("admin@demo.buildsure.example")
    engineer = sign_in("engineer@demo.buildsure.example")
    first = engineer.ask("GET", "/dashboard")["reviews"][0]
    assert first["submittal"]["reviewer"]["name"] == "Priya Raman"
    main = next(r for r in admin.ask("GET", "/dashboard")["reviews"] if r["submittal"]["counts"].get("FAIL"))
    counts = main["submittal"]["counts"]
    assert main["decided"] + main["to_decide"] == counts["FAIL"] + counts["NEEDS_REVIEW"]
    # Another test may already have confirmed the uncertain match in the same database.
    matches = admin.ask("GET", f"/submittals/{main['submittal']['id']}")["matches"]
    assert main["units_to_match"] == sum(m["status"] == "SUGGESTED" for m in matches)

    path = f"/submittals/{main['submittal']['id']}/review-time"
    engineer.ask("POST", path, json={"seconds": 60})
    engineer.ask("POST", path, json={"seconds": 60})  # a second tab at the same moment adds nothing
    engineer.ask("POST", path, 422, json={"seconds": 600})
    sign_in("viewer@demo.buildsure.example").ask("POST", path, 403, json={"seconds": 30})
    report = admin.ask("GET", "/reports/pilot-results")
    row = next(r for r in report["sections"][1]["rows"] if r[1] == main["submittal"]["title"])
    assert row[7] == "1"
    assert [r[0] for r in report["sections"][0]["rows"]][1] == "Time saved against manual review"


def test_evaluation_scores_a_labelled_package(tmp_path):
    root = Path(__file__).parent.parent

    def score(*extra):
        command = [sys.executable, "-m", "app.cli", "evaluate", str(tmp_path), *extra]
        done = subprocess.run(command, cwd=root, capture_output=True, text=True, check=False)
        assert done.returncode == 0, done.stderr[-2000:]
        return done.stdout

    good = score("--example")
    assert "100.0% (7/7)" in good and "0.0% (0/1)" in good and "differences" not in good
    file = tmp_path / "example-package" / "labels.json"
    labels = json.loads(file.read_text(encoding="utf-8"))
    labels["documents"][0]["values"][0]["value"] = "5500"
    labels["checks"][1]["status"] = "FAIL"
    file.write_text(json.dumps(labels), encoding="utf-8")
    bad = score()
    assert "AIRFLOW: expected 5500 cfm, read 5000 cfm (NOT FLAGGED)" in bad
    assert "FALSE PASS RTU-1 COOLING_TOTAL" in bad


def test_a_returned_submittal_gets_a_new_revision(package):
    admin, pid, sid, uploaded, row, number = package
    jobs.run_until_idle()
    first = admin.ask("POST", f"/submittals/{sid}/submit")
    admin.ask("POST", f"/submittals/{sid}/resubmit", 409)  # nothing was sent back yet
    returned = {"status": "RESUBMISSION_REQUIRED", "comment": "Airflow is too low"}
    admin.ask("POST", f"/submittals/{sid}/decision", json=returned)
    changed = [row[0], "4,700", *row[2:]]
    newer = upload(admin, pid, "SCHEDULE", pdf.schedule([changed], number, "1"), document_id=uploaded["SCHEDULE"]["id"])
    jobs.run_until_idle()

    second = admin.ask("POST", f"/submittals/{sid}/resubmit", 201)
    assert (second["number"], second["revision"], second["status"]) == (f"{first['number']}-R1", 1, "DRAFT")
    assert second["supersedes_id"] == sid and second["title"] == first["title"]
    assert newer["latest"]["id"] in {d["revision_id"] for d in second["documents"]}
    old = admin.ask("GET", f"/submittals/{sid}")
    assert (old["status"], old["superseded_by_id"], old["waiting_on"]) == ("RESUBMISSION_REQUIRED", second["id"], None)
    assert old["counts"] == first["counts"]
    # One replacement only, and the replaced record cannot be changed any more.
    admin.ask("POST", f"/submittals/{sid}/resubmit", 409)
    body = {"number": old["number"], "title": "Changed", "documents": []}
    assert admin.ask("PUT", f"/submittals/{sid}", 409, json=body)["error"]["code"] == "superseded"

    admin.ask("POST", f"/submittals/{second['id']}/submit")
    admin.ask("POST", f"/submittals/{second['id']}/decision", json=returned)
    assert admin.ask("POST", f"/submittals/{second['id']}/resubmit", 201)["number"] == f"{first['number']}-R2"


def test_the_approval_deadline_follows_from_the_delivery_date(package):
    from datetime import timedelta

    from app.core.db import utcnow

    admin, _, sid, *_ = package
    detail = admin.ask("GET", f"/submittals/{sid}")
    assert detail["approve_by"] is None and detail["delivery_at_risk"] is False
    today = utcnow().date()
    body = {"number": detail["number"], "title": detail["title"], "documents": [], "lead_time_weeks": 4}
    for days, risk in ((28, False), (27, True)):
        needed = str(today + timedelta(days=days))
        saved = admin.ask("PUT", f"/submittals/{sid}", json={**body, "needed_on_site": needed})
        assert saved["approve_by"] == str(today + timedelta(days=days - 28))
        assert saved["delivery_at_risk"] is risk
    admin.ask("PUT", f"/submittals/{sid}", 422, json={**body, "lead_time_weeks": -1})


def test_only_an_official_answer_marks_an_rfi_as_answered(demo, riverside):
    engineer, contractor = demo("engineer"), demo("contractor")
    me = engineer.ask("GET", "/auth/me")["id"]
    body = {
        "project_id": riverside["id"], "subject": "Curb height", "question": "Is 14 inches enough?",
        "proposed_answer": "Use 18 inches.", "cost_impact": "NONE", "schedule_impact": "YES", "schedule_days": 5,
    }  # fmt: skip
    rfi = contractor.ask("POST", "/rfis", 201, json=body)
    path = f"/rfis/{rfi['id']}"
    assert (rfi["proposed_answer"], rfi["schedule_days"], rfi["days_open"]) == ("Use 18 inches.", 5, None)
    assert rfi["waiting_on"]["id"] == rfi["created_by"]["id"]
    contractor.ask("POST", f"{path}/assign", 409, json={"assignee_id": me})
    sent = contractor.ask("POST", f"{path}/submit", json={})
    assert sent["waiting_on"] is None and sent["days_open"] == 0
    assigned = contractor.ask("POST", f"{path}/assign", json={"assignee_id": me})
    assert assigned["waiting_on"]["id"] == me

    # A contractor may discuss the question but cannot give the official answer.
    contractor.ask("POST", f"{path}/responses", 403, json={"body": "18 inches"})
    talk = contractor.ask("POST", f"{path}/responses", json={"body": "See the photo", "official": False})
    assert (talk["status"], talk["responses"][0]["official"]) == ("OPEN", False)
    answered = engineer.ask("POST", f"{path}/responses", json={"body": "Yes, use 18 inches"})
    assert (answered["status"], answered["responses"][1]["official"]) == ("ANSWERED", True)
    assert answered["waiting_on"]["id"] == rfi["created_by"]["id"]
    closed = contractor.ask("POST", f"{path}/status", json={"status": "CLOSED"})
    assert closed["waiting_on"] is None
    # Without a schedule impact the number of days is dropped.
    other = contractor.ask("POST", "/rfis", 201, json={**body, "schedule_impact": "NONE"})
    assert other["schedule_days"] is None
