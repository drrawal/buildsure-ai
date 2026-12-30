"""Drawing comparison and markups, on synthetic sheets."""

import io

import cv2
import numpy as np
import pytest
from pypdf import PdfReader, PdfWriter
from reportlab.lib.pagesizes import TABLOID, landscape
from reportlab.pdfgen import canvas

from app.core import jobs
from app.revisions.drawing import compare_pages, pair_pages
from tests.test_workflow import upload

NOTES = ["Provide seismic restraint for all ductwork.", "Coordinate openings with structure.",
         "Balance all outlets to the airflow shown.", "Insulate supply duct in unheated spaces."]  # fmt: skip


def sheet(
    *, airflow="1200 CFM", duct=(300, 420), damper=False, unit=True, shift=(0, 0), notes=NOTES, name="M-201"
) -> bytes:
    """A small plan: a unit, a duct, an airflow label and a column of notes."""
    out = io.BytesIO()
    page = canvas.Canvas(out, pagesize=landscape(TABLOID))
    page.translate(*shift)
    page.rect(40, 40, 1144, 712)
    page.setFont("Helvetica", 12)
    page.drawString(1080, 60, name)
    if unit:
        page.rect(120, 380, 90, 60)
    page.line(210, 420, duct[0] + 300, 420)
    page.line(210, 400, duct[0] + 300, 400)
    page.rect(duct[0] + 300, duct[1] - 60, 40, 80)
    page.drawString(320, 440, airflow)
    if damper:
        page.circle(450, 250, 18)
        page.line(432, 250, 468, 250)
    for index, note in enumerate(notes):
        page.drawString(800, 700 - 20 * index, f"{note}")
    page.save()
    return out.getvalue()


def found(old: bytes, new: bytes):
    return compare_pages(old, new, 1, 1)


def test_the_same_sheet_has_no_changes():
    diff = found(sheet(), sheet())
    assert diff.changes == [] and diff.same_size and diff.has_text == (True, True)


def test_a_changed_number_an_added_symbol_and_a_removed_unit():
    diff = found(sheet(), sheet(airflow="1500 CFM", damper=True, unit=False))
    assert [(c.group, c.kind, c.old_text, c.new_text) for c in diff.changes if c.group == "TEXT"] == [
        ("TEXT", "CHANGED", "1200", "1500")
    ]
    shapes = {c.kind: c for c in diff.changes if c.group == "DRAWING"}
    assert set(shapes) == {"ADDED", "REMOVED"}
    # Points from the top left: the page is 792 high.
    assert shapes["ADDED"].new_box == pytest.approx((432, 524, 468, 560), abs=2)
    assert shapes["ADDED"].old_box is None
    x0, top, x1, bottom = shapes["REMOVED"].old_box
    assert (x0, top, bottom) == pytest.approx((120, 352, 412), abs=2) and x1 <= 212


def test_a_small_shift_of_the_whole_sheet_is_not_a_change():
    diff = found(sheet(), sheet(shift=(7, -5), damper=True))
    assert [(c.group, c.kind) for c in diff.changes] == [("DRAWING", "ADDED")]


def test_an_inserted_note_moves_the_others_and_swapped_numbers_are_changes():
    more = [NOTES[0], "Verify clearances before ordering.", *NOTES[1:], "Paint exposed duct.", "Label all valves."]
    diff = found(sheet(notes=more[:1] + more[2:]), sheet(notes=more))
    kinds = {c.new_text: c.kind for c in diff.changes}
    assert kinds.pop("Verify clearances before ordering.") == "ADDED"
    assert set(kinds.values()) == {"MOVED"} and len(kinds) == 5
    # Each number still exists on the page, but at the other place: that must never look harmless.
    swapped = found(sheet(notes=["500 CFM", "900 CFM"]), sheet(notes=["900 CFM", "500 CFM"]))
    assert {(c.kind, c.old_text, c.new_text) for c in swapped.changes} == {
        ("CHANGED", "500", "900"), ("CHANGED", "900", "500"),
    }  # fmt: skip


@pytest.mark.parametrize("turn", [90, 180, 270])
def test_boxes_are_stored_before_rotation(turn):
    def turned(data):
        writer = PdfWriter()
        writer.add_page(PdfReader(io.BytesIO(data)).pages[0]).rotate(turn)
        out = io.BytesIO()
        writer.write(out)
        return out.getvalue()

    diff = found(turned(sheet()), turned(sheet(damper=True, airflow="1500 CFM")))
    text, shape = diff.changes
    assert (text.old_text, text.new_text) == ("1200", "1500")
    assert text.new_box[:2] == pytest.approx((320, 342), abs=4)
    assert shape.new_box == pytest.approx((432, 524, 468, 560), abs=2)


def test_pictures_show_only_what_changed():
    diff = found(sheet(), sheet(damper=True))
    old, new, both = (cv2.imdecode(np.frombuffer(diff.marks[k], np.uint8), cv2.IMREAD_UNCHANGED)
                      for k in ("old", "new", "overlay"))  # fmt: skip
    assert not old[..., 3].any() and new[..., 3].any()
    assert both.shape[:2] == new.shape[:2] and (both[..., 3] == 255).all()


def test_pages_are_matched_by_content():
    plan = [f"sheet M-20{n} level {n} plan unit FCU-{n}" for n in range(1, 5)]
    assert pair_pages(plan, [plan[0], "new detail sheet with other words", *plan[1:]]) == [
        (1, 1), (None, 2), (2, 3), (3, 4), (4, 5),
    ]  # fmt: skip
    assert pair_pages(["", ""], ["", ""]) == [(1, 1), (2, 2)]
    assert pair_pages(plan, plan[:1]) == [(1, 1), (2, None), (3, None), (4, None)]


@pytest.fixture
def drawing(demo, riverside):
    """A drawing with two revisions in the demo project."""
    admin = demo("admin")
    first = upload(admin, riverside["id"], "DRAWING", sheet(name="M-201 A"), title="Roof plan", revision_label="0")
    second = upload(admin, riverside["id"], "DRAWING", sheet(name="M-201 A", airflow="1500 CFM", damper=True),
                    document_id=first["id"], revision_label="1")  # fmt: skip
    jobs.run_until_idle()
    return second["id"], first["latest"]["id"], second["latest"]["id"]


def test_a_person_checks_each_change(drawing, demo, outsider):
    _, old, new = drawing
    reviewer = demo("reviewer")
    query = f"old_id={old}&new_id={new}"
    assert reviewer.ask("GET", f"/revisions/pages?{query}") == [{"old_page": 1, "new_page": 1, "text_changed": True}]
    page = f"/revisions/page-changes?{query}&old_page=1&new_page=1"
    text, shape = reviewer.ask("GET", page)["changes"]
    assert text["check"] is None and shape["group"] == "DRAWING"

    body = {"old_id": old, "new_id": new, "old_page": 1, "new_page": 1, "key": text["key"], "verdict": "OK"}
    reviewer.ask("POST", "/revisions/checks", 201, json=body)
    reviewer.ask("POST", "/revisions/checks", 422, json={**body, "key": "made-up"})
    follow = {**body, "key": shape["key"], "verdict": "FOLLOW_UP"}
    reviewer.ask("POST", "/revisions/checks", 422, json=follow)
    reviewer.ask("POST", "/revisions/checks", 201, json={**follow, "note": "Ask who added this damper."})
    checks = [c["check"] for c in demo("viewer").ask("GET", page)["changes"]]
    assert [(c["verdict"], c["note"]) for c in checks] == [("OK", ""), ("FOLLOW_UP", "Ask who added this damper.")]
    reviewer.ask("POST", "/revisions/checks", 201, json={**body, "verdict": "OPEN"})
    assert reviewer.ask("GET", page)["changes"][0]["check"] is None

    demo("viewer").ask("POST", "/revisions/checks", 403, json=body)
    marks = f"/revisions/page-marks?{query}&old_page=1&new_page=1&view=new"
    assert reviewer.get("/api/v1" + marks).headers["content-type"] == "image/png"
    reviewer.ask("GET", page.replace("new_page=1", "new_page=9"), 422)
    for path in (page, marks, f"/revisions/pages?{query}"):
        outsider.ask("GET", path, 404)
    outsider.ask("POST", "/revisions/checks", 404, json=body)


def test_schedule_changes_name_the_unit_and_property(demo, riverside):
    viewer = demo("viewer")
    schedule = next(d for d in viewer.ask("GET", f"/documents?project_id={riverside['id']}") if d["number"] == "M-601")
    new, old = viewer.ask("GET", f"/documents/{schedule['id']}")["revisions"][:2]
    page = viewer.ask("GET", f"/revisions/page-changes?old_id={old['id']}&new_id={new['id']}&old_page=1&new_page=1")
    values = [(c["label"], c["old_text"], c["new_text"]) for c in page["changes"] if c["group"] == "VALUE"]
    assert ("RTU-3 Supply airflow", "6,000", "6,600") in values and len(values) == 2


def test_markups(drawing, demo, outsider):
    document, _, revision = drawing
    contractor, reviewer, viewer = demo("contractor"), demo("reviewer"), demo("viewer")
    body = {"revision_id": revision, "page_number": 1, "kind": "CLOUD", "points": [480, 570, 430, 520],
            "body": "Show the damper size.", "severity": "MUST_RESOLVE"}  # fmt: skip
    first = reviewer.ask("POST", "/markups", 201, json=body)
    assert first["number"] == 1 and first["points"] == [430, 520, 480, 570]
    arrow = contractor.ask("POST", "/markups", 201, json={**body, "kind": "ARROW", "severity": "ADVISORY",
                                                          "points": [2000, 100, 50, 60]})  # fmt: skip
    assert arrow["number"] == 2 and arrow["points"] == [1224, 100, 50, 60]
    for bad in ({"page_number": 5}, {"points": [1, 1, 1, 1]}, {"kind": "STAMP"}, {"body": " "}):
        reviewer.ask("POST", "/markups", 422, json={**body, **bad})
    viewer.ask("POST", "/markups", 403, json=body)
    outsider.ask("POST", "/markups", 404, json=body)

    # The text belongs to its author. A reviewer may settle anyone's mark; a contractor only their own.
    path = f"/markups/{first['id']}"
    contractor.ask("PATCH", path, 403, json={"resolved": True})
    reviewer.ask("PATCH", f"/markups/{arrow['id']}", 403, json={"body": "Changed"})
    reviewer.ask("PATCH", f"/markups/{arrow['id']}", json={"resolved": True})
    contractor.ask("DELETE", path, 403)
    contractor.ask("POST", "/comments", 201, json={"target_type": "MARKUP", "target_id": first["id"], "body": "12 in."})
    marks = viewer.ask("GET", f"/markups?revision_id={revision}")
    assert [(m["replies"], bool(m["resolved_at"]), m["can_edit"], m["can_resolve"]) for m in marks] == [
        (1, False, False, False), (0, True, False, False),
    ]  # fmt: skip
    done = reviewer.ask("PATCH", path, json={"resolved": True})
    assert done["resolved_by"]["name"] == "Sam Okafor"
    assert reviewer.ask("PATCH", path, json={"resolved": False})["resolved_at"] is None

    for call in (("GET", f"/markups?revision_id={revision}"), ("DELETE", path),
                 ("GET", f"/comments?target_type=MARKUP&target_id={first['id']}")):  # fmt: skip
        outsider.ask(*call, 404)
    outsider.ask("PATCH", path, 404, json={"resolved": True})

    # Numbers are never used again, and purging the document removes the text of marks and replies.
    contractor.ask("DELETE", f"/markups/{arrow['id']}")
    assert reviewer.ask("POST", "/markups", 201, json=body)["number"] == 3
    demo("admin").ask("POST", f"/documents/{document}/purge", json={"reason": "Test of retention"})
    assert {m["body"] for m in reviewer.ask("GET", f"/markups?revision_id={revision}")} == {"[deleted]"}
    replies = reviewer.ask("GET", f"/comments?target_type=MARKUP&target_id={first['id']}")
    assert [r["body"] for r in replies] == ["[deleted]"]
    reviewer.ask("POST", "/markups", 409, json=body)
