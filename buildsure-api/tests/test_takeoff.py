"""Equipment counts, estimates and the Excel file."""

import csv
import io
from decimal import Decimal

import pytest
from openpyxl import Workbook, load_workbook
from pypdf import PdfReader

from app.core import jobs
from app.demo import documents as pdf
from app.extraction.reader import Word
from app.extraction.sheets import read_sheets
from app.models import Page
from app.takeoff.costs import cents
from app.takeoff.detect import find_units
from app.takeoff.marked import Mark, add_marks

LEVELS = {"Level 3": [("VAV-3-01", "301"), ("VAV-3-02", "302")], "Level 4": [("VAV-4-01", "401"), ("UH-4-01", "402")]}
LISTED = ["VAV-3-01", "VAV-3-02", "VAV-4-01", "VAV-4-02"]


def upload(client, project_id, data, category="DRAWING", title="Plans", document_id=None, label="0"):
    form = {"project_id": project_id, "title": title, "number": title, "category": category, "revision_label": label}
    if document_id:
        form["document_id"] = document_id
    answer = client.ask("POST", "/documents", 201, data=form, files={"file": ("p.pdf", data, "application/pdf")})
    jobs.run_until_idle()
    return answer


@pytest.fixture
def project(demo):
    """A project of its own, so that counts and prices do not depend on other tests."""
    import uuid

    admin = demo("admin")
    row = admin.ask(
        "POST", "/projects", 201, json={"number": f"T-{uuid.uuid4().hex[:8]}", "name": "T", "type": "OTHER"}
    )
    return row["id"]


@pytest.fixture
def counted(demo, project):
    admin = demo("admin")
    document = upload(admin, project, pdf.floor_plans("Test", LEVELS, LISTED))
    revision = document["latest"]["id"]
    waiting = admin.ask("POST", "/takeoff/count", 202, json={"revision_id": revision})
    assert waiting["runs"][0]["status"] == "QUEUED"
    jobs.run_until_idle()
    return admin, project, document, admin.ask("GET", f"/takeoff?project_id={project}")


def by_tag(takeoff):
    return {i["tag"]: i for i in takeoff["items"]}


def test_counts_each_unit_once_with_its_place(counted):
    _, _, _, takeoff = counted
    items = by_tag(takeoff)
    assert set(items) == {"VAV-3-01", "VAV-3-02", "VAV-4-01", "UH-4-01"}
    unit = items["VAV-3-02"]
    assert (unit["level"], unit["room"], unit["sheet"], unit["page_number"]) == ("Level 3", "302", "M-101", 1)
    assert unit["state"] == "PROPOSED" and unit["count_id"].startswith("ME-VAV-")
    assert [s["kind"] for s in takeoff["runs"][0]["sheets"]] == ["PLAN", "PLAN", "OTHER"]


def test_compares_counts_with_the_schedule(counted):
    _, _, _, takeoff = counted
    assert [s["tag"] for s in takeoff["scheduled_not_counted"]] == ["VAV-4-02"]
    assert takeoff["scheduled_not_counted"][0]["page_number"] == 3
    assert takeoff["counted_not_scheduled"] == ["UH-4-01"]


def test_review_keeps_a_history_and_needs_a_reason(counted):
    admin, project, _, takeoff = counted
    item = by_tag(takeoff)["UH-4-01"]
    path = f"/takeoff/items/{item['id']}"
    admin.ask("PATCH", path, 422, json={"state": "REJECTED"})
    admin.ask("PATCH", path, json={"level": "Level 5"})
    done = admin.ask("PATCH", path, json={"state": "REJECTED", "reason": "NOT_IN_SCOPE", "note": "Existing"})
    assert [(c["before"], c["after"], c["reason"]) for c in done["changes"]] == [
        ({"level": "Level 4"}, {"level": "Level 5"}, ""),
        ({"state": "PROPOSED"}, {"state": "REJECTED"}, "NOT_IN_SCOPE"),
    ]
    totals = admin.ask("GET", f"/takeoff?project_id={project}")["totals"]
    assert not [t for t in totals if t["symbol_class"] == "UH"]


def test_a_recount_keeps_decisions_and_numbers(counted):
    admin, project, document, takeoff = counted
    kept = by_tag(takeoff)["VAV-3-01"]
    admin.ask("PATCH", f"/takeoff/items/{kept['id']}", json={"state": "ACCEPTED", "room": "300A"})
    admin.ask("POST", "/takeoff/count", 202, json={"revision_id": document["latest"]["id"]})
    jobs.run_until_idle()
    again = admin.ask("GET", f"/takeoff?project_id={project}")
    assert len(again["items"]) == 4
    assert {i["count_id"] for i in again["items"]} == {i["count_id"] for i in takeoff["items"]}
    assert (by_tag(again)["VAV-3-01"]["room"], by_tag(again)["VAV-3-01"]["state"]) == ("300A", "ACCEPTED")


def test_a_new_revision_must_be_counted_and_confirmed_again(counted):
    admin, project, document, takeoff = counted
    first = by_tag(takeoff)["VAV-3-01"]
    admin.ask("PATCH", f"/takeoff/items/{first['id']}", json={"state": "ACCEPTED"})
    levels = {"Level 3": [("VAV-3-01", "301"), ("VAV-3-09", "309")]}
    newer = upload(admin, project, pdf.floor_plans("Test", levels, LISTED, 1), document_id=document["id"], label="1")
    waiting = admin.ask("GET", f"/takeoff?project_id={project}")
    assert waiting["outdated"] == ["Plans"] and len(waiting["items"]) == 4
    admin.ask("POST", "/takeoff/count", 202, json={"revision_id": newer["latest"]["id"]})
    jobs.run_until_idle()
    now = admin.ask("GET", f"/takeoff?project_id={project}")
    assert now["outdated"] == [] and set(by_tag(now)) == {"VAV-3-01", "VAV-3-09"}
    again = by_tag(now)["VAV-3-01"]
    assert (
        again["state"] == "PROPOSED" and first["count_id"] in again["doubt"] and again["count_id"] != first["count_id"]
    )


def test_a_missed_unit_is_added_by_hand_and_never_counted_twice(counted):
    admin, project, document, takeoff = counted
    revision = document["latest"]["id"]
    body = {
        "revision_id": revision,
        "page_number": 1,
        "bbox": [300, 200, 340, 230],
        "symbol_class": "FAN",
        "tag": "EF-1",
    }
    added = admin.ask("POST", "/takeoff/items", 201, json=body)
    assert (added["state"], added["method"], added["level"]) == ("ACCEPTED", "MANUAL", "Level 3")
    assert added["changes"][0]["reason"] == "MISSED_SYMBOL"
    admin.ask("POST", "/takeoff/items", 409, json=body)
    admin.ask("POST", "/takeoff/items", 422, json={**body, "tag": "", "page_number": 9})
    admin.ask("POST", "/takeoff/items", 422, json={**body, "tag": "", "bbox": [0, 0, 9000, 10]})
    admin.ask("POST", "/takeoff/items", 422, json={**body, "tag": "", "symbol_class": "SOFA"})
    other = by_tag(takeoff)["VAV-3-01"]
    admin.ask("PATCH", f"/takeoff/items/{other['id']}", 409, json={"tag": "EF-1", "state": "ACCEPTED"})


def test_only_drawings_are_counted(demo, project):
    admin = demo("admin")
    spec = upload(admin, project, pdf.section("23 36 00", "Units", pdf.MECHANICAL_SPEC, "T"), "SPECIFICATION", "Spec")
    admin.ask("POST", "/takeoff/count", 422, json={"revision_id": spec["latest"]["id"]})


def test_marked_drawing_has_one_comment_for_each_count(counted):
    admin, _, document, takeoff = counted
    revision = document["latest"]["id"]
    admin.ask(
        "PATCH", f"/takeoff/items/{by_tag(takeoff)['UH-4-01']['id']}", json={"state": "REJECTED", "reason": "OTHER"}
    )
    admin.ask(
        "POST",
        "/markups",
        201,
        json={
            "revision_id": revision,
            "page_number": 2,
            "kind": "BOX",
            "severity": "ADVISORY",
            "points": [10, 10, 50, 50],
            "body": "Look here",
        },
    )
    response = admin.get(f"/api/v1/takeoff/marked/{revision}")
    assert response.status_code == 200
    pages = PdfReader(io.BytesIO(response.content)).pages
    notes = [[a.get_object() for a in p.get("/Annots", [])] for p in pages]
    assert [len(n) for n in notes] == [2, 2, 0]
    assert all("/AP" in a for n in notes for a in n)
    # The mark stands around the unit: PDF counts from the bottom, the program from the top.
    unit = by_tag(takeoff)["VAV-3-01"]
    left, bottom, right, top = map(float, next(a for a in notes[0] if a["/NM"] == unit["count_id"])["/Rect"])
    height = float(pages[0].mediabox.height)
    assert left < unit["bbox"][0] < unit["bbox"][2] < right
    assert bottom < height - unit["bbox"][3] < height - unit["bbox"][1] < top


@pytest.mark.parametrize("rotation", [0, 90, 180, 270])
def test_marks_fit_on_turned_pages(rotation):
    """The drawn frame and label must be visible at the marked place, whatever way the page is turned."""
    import pypdfium2 as pdfium
    from pypdf import PdfWriter

    writer = PdfWriter()
    writer.add_blank_page(400, 300).rotate(rotation)
    out = io.BytesIO()
    writer.write(out)
    marked = add_marks(out.getvalue(), [Mark("A", 1, [100, 100, 160, 140], "ME-VAV-001 (x)", "t", "ACCEPTED", "me")])
    page = pdfium.PdfDocument(marked)[0]
    image = page.render(scale=1, may_draw_forms=False).to_numpy()
    seen = (image[:, :, :3].min(axis=2) < 200).nonzero()
    assert len(seen[0]) > 200
    upright = pdfium.PdfDocument(marked)[0]
    upright.set_rotation(0)
    shown = (upright.render(scale=1, may_draw_forms=False).to_numpy()[:, :, :3].min(axis=2) < 200).nonzero()
    assert (
        shown[0].min() >= 55 and shown[0].max() <= 222 and 78 <= shown[1].min() <= 102 and 157 <= shown[1].max() <= 245
    )


def test_a_broken_tag_is_joined_but_words_are_not():
    row = Page(number=1, width=612, height=792, rotation=0)
    text = next(read_sheets(pdf.section("23 36 00", "Units", pdf.MECHANICAL_SPEC, "T"), [row])).text
    assert "parts and labor warranty of not less than" in text and "2 percent of design airflow" in text


def test_tags_in_two_rows_and_other_levels(monkeypatch):
    from app.extraction.reader import PageContent

    def line(*words):
        return [Word(t, box, box[3] - box[1]) for t, box in words]

    title = line(("M-102", (1100, 700, 1160, 720)))
    name = line(("LEVEL", (1090, 660, 1120, 668)), ("2", (1122, 660, 1126, 668)), ("PLAN", (1130, 660, 1150, 668)))
    bubble = [line(("VAV", (100, 100, 118, 108))), line(("2-01", (99, 110, 119, 118)))]
    page = PageContent(1, 1224, 792, 0, "TEXT_LAYER", [*bubble, name, title])
    units, sheets, _ = find_units([page])
    assert [(u.tag, u.spots[0].stacked, u.spots[0].sheet.level) for u in units] == [("VAV-2-01", True, "Level 2")]
    assert sheets[1].kind == "PLAN"


# --- estimates ------------------------------------------------------------------------------------

PRICE = {
    "description": "VAV unit",
    "unit": "EA",
    "equipment": "1450.335",
    "material": "180.10",
    "labor_hours": "6.25",
    "subcontract": "0",
    "source": "Quote 12",
}
RATES = {
    "labor_rate": "98.55",
    "tax_percent": "8.875",
    "escalation_percent": "3",
    "contingency_percent": "5",
    "markup_percent": "12.5",
}


@pytest.fixture
def estimate(counted):
    admin, project, _, takeoff = counted
    admin.ask("PUT", "/prices/vav", json=PRICE)
    ids = [i["id"] for i in takeoff["items"] if i["symbol_class"] == "VAV"]
    assert admin.ask("POST", "/takeoff/accept", json={"ids": ids}) == {"accepted": 3, "skipped": []}
    row = admin.ask("POST", "/estimates", 201, json={"project_id": project, "name": "Budget"})
    admin.ask(
        "PUT",
        f"/estimates/{row['id']}",
        json={
            "name": "Budget",
            "rates": RATES,
            "lines": [
                {
                    "description": "Duct",
                    "level": "Level 3",
                    "basis": "MEASURED",
                    "quantity": "120.5",
                    "unit": "LF",
                    "material": "14.255",
                    "labor_hours": "0.333",
                },
                {
                    "description": "=HYPERLINK(1)",
                    "level": "",
                    "basis": "ALLOWANCE",
                    "quantity": "1",
                    "subcontract": "2500",
                },
            ],
        },
    )
    return admin, project, takeoff, admin.ask("POST", f"/estimates/{row['id']}/fill")


def test_estimate_follows_the_accepted_counts(estimate):
    admin, project, takeoff, detail = estimate
    lines = {(x["description"], x["level"]): x for x in detail["lines"]}
    three = lines["VAV or terminal unit", "Level 3"]
    assert three["quantity"] == "2" and three["source"].startswith("Price library")
    equipment, labor = cents(2 * Decimal("1450.335")), cents(2 * Decimal("6.25") * Decimal("98.55"))
    assert (three["equipment_total"], three["labor_total"]) == (str(equipment), str(labor))
    levels = sum(Decimal(x["total"]) for x in detail["levels"])
    assert levels == Decimal(detail["totals"]["direct"]) == sum(Decimal(x["total"]) for x in detail["lines"])
    totals = {k: Decimal(v) for k, v in detail["totals"].items()}
    assert totals["tax"] == cents((totals["equipment"] + totals["material"]) * Decimal("8.875") / 100)
    assert totals["total"] == sum(totals[k] for k in ("direct", "tax", "escalation", "contingency", "markup"))
    assert any("not reviewed" in w for w in detail["warnings"])
    # Rejecting a unit changes the draft at once.
    unit = by_tag(takeoff)["VAV-3-01"]
    admin.ask("PATCH", f"/takeoff/items/{unit['id']}", json={"state": "REJECTED", "reason": "DUPLICATE"})
    lines = admin.ask("GET", f"/estimates/{detail['id']}")["lines"]
    assert next(x for x in lines if x["basis"] == "TAKEOFF" and x["level"] == "Level 3")["quantity"] == "1"


def test_approval_fixes_the_estimate(estimate):
    admin, project, takeoff, detail = estimate
    path = f"/estimates/{detail['id']}"
    admin.ask("POST", f"{path}/approve", 409, json={})
    done = admin.ask("POST", f"{path}/approve", json={"warnings_read": True})
    assert done["status"] == "APPROVED" and done["approved_by"]
    unit = by_tag(takeoff)["VAV-3-01"]
    admin.ask("PATCH", f"/takeoff/items/{unit['id']}", json={"state": "REJECTED", "reason": "DUPLICATE"})
    admin.ask("PUT", "/prices/VAV", json={**PRICE, "equipment": "1"})
    assert admin.ask("GET", path)["totals"] == done["totals"]
    for method, end, body in (("PUT", "", {"name": "X"}), ("POST", "/fill", None), ("DELETE", "", None)):
        admin.ask(method, path + end, 409, json=body)
    copy = admin.ask("POST", "/estimates", 201, json={"project_id": project, "name": "V2", "copy_of": detail["id"]})
    assert copy["status"] == "DRAFT" and len(copy["lines"]) == len(done["lines"])
    assert Decimal(copy["totals"]["total"]) < Decimal(done["totals"]["total"])


def test_the_workbook_holds_formulas_and_safe_text(estimate):
    admin, _, _, detail = estimate
    response = admin.get(f"/api/v1/estimates/{detail['id']}/export")
    book = load_workbook(io.BytesIO(response.content))
    assert book.sheetnames == ["Summary", "Lines", "By level", "Takeoff"]
    rows = {r[0].value: r for r in book["Lines"].iter_rows(min_row=5)}
    assert "'=HYPERLINK(1)" in rows
    assert all(str(r[15].value).startswith("=") for r in rows.values())
    assert book["Summary"]["B22"].value.startswith("=") and "DRAFT" in book["Summary"]["A3"].value
    assert book["Takeoff"].max_row == 6


def test_numbers_are_checked(estimate):
    admin, _, _, detail = estimate
    for bad in ("-1", "abc", "NaN", "1e12", "Infinity", "1.123456"):
        admin.ask("PUT", "/prices/BAD", 422, json={**PRICE, "equipment": bad})
    admin.ask("PUT", f"/estimates/{detail['id']}", 422, json={"name": "X", "rates": {"tax_percent": "101"}})


def test_price_lists_are_imported_row_by_row(demo):
    admin = demo("admin")
    out = io.StringIO()
    csv.writer(out).writerows(
        [
            ["Our price list"],
            ["Code", "Description", "Unit", "Equipment", "Labor hours"],
            ["ahu", "Air handler", "EA", "12,500.50", "40"],
            ["", "", "", "", ""],
            ["pump", "Pump", "EA", "abc", "1"],
            ["AHU", "Again", "EA", "1", "1"],
        ]
    )
    answer = admin.ask("POST", "/prices/import", files={"file": ("p.csv", out.getvalue().encode())})
    assert answer["saved"] == 1 and len(answer["problems"]) == 2 and "Row 5 (PUMP)" in answer["problems"][0]
    assert next(p for p in answer["prices"] if p["code"] == "AHU")["equipment"] == "12500.5"
    book, data = Workbook(), io.BytesIO()
    for row in (["Item", "Name", "UOM", "Material"], ["DUCT", "Duct", "LF", 14.25]):
        book.active.append(row)
    book.save(data)
    answer = admin.ask("POST", "/prices/import", files={"file": ("p.xlsx", data.getvalue())})
    assert next(p for p in answer["prices"] if p["code"] == "DUCT")["material"] == "14.25"
    for junk in (b"PK\x03\x04broken", b"\xff\xfe\x00", b"a,b\n1,2"):
        admin.ask("POST", "/prices/import", 422, files={"file": ("p.xlsx", junk)})


def test_estimates_are_not_for_everyone(estimate, demo, outsider):
    _, project, _, detail = estimate
    assert outsider.ask("GET", "/prices") == []
    outsider.ask("GET", f"/estimates/{detail['id']}", 404)
    outsider.ask("GET", f"/estimates/{detail['id']}/export", 404)
    for who in ("contractor", "viewer", "reviewer"):
        demo(who).ask("GET", "/prices", 403)
        demo(who).ask("GET", f"/estimates?project_id={project}", 404)


def test_purging_a_drawing_removes_what_was_read_from_it(counted, db):
    from app.models import TakeoffItem, TakeoffRun

    admin, project, document, _ = counted
    admin.ask("POST", f"/documents/{document['id']}/purge", json={"reason": "Deletion request"})
    assert admin.ask("GET", f"/takeoff?project_id={project}")["items"] == []
    revision = document["latest"]["id"]
    assert {(i.tag, i.room, i.sheet) for i in db.query(TakeoffItem).filter_by(revision_id=revision)} == {("", "", "")}
    assert db.query(TakeoffRun).filter_by(revision_id=revision).one().listed == {}
    admin.ask("POST", "/takeoff/count", 409, json={"revision_id": revision})
