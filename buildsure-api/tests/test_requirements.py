"""The requirement register."""

import uuid

import pytest

from app.demo import documents as pdf
from app.extraction.reader import PageContent, Word
from app.requirements.clauses import find_clauses
from tests.test_takeoff import upload


def page(number: int, *lines: str, gap: float = 14) -> PageContent:
    rows, top = [], 60.0
    for text in lines:
        if text:
            words = [Word(w, (50 + 40 * i, top, 85 + 40 * i, top + 9), 9) for i, w in enumerate(text.split())]
            rows.append(words)
        top += gap
    return PageContent(number, 612, 792, 0, "TEXT_LAYER", rows)


def paths(*pages):
    return [(c.section, c.path, c.text) for c in find_clauses(pages)]


def test_nested_clauses_keep_their_place():
    found = paths(
        page(
            1,
            "SECTION 23 36 00",
            "PART 2 - PRODUCTS",
            "2.1 UNITS",
            "A. Provide steel casings, sealed to",
            "in. w.g. limits below.",
            "1. Leakage shall be 2 percent.",
            "a. Submit tests.",
            "B. Tested coils.",
        )
    )
    assert found == [
        ("23 36 00", "2.1 A", "Provide steel casings, sealed to in. w.g. limits below."),
        ("23 36 00", "2.1 A.1", "Leakage shall be 2 percent."),
        ("23 36 00", "2.1 A.1.a", "Submit tests."),
        ("23 36 00", "2.1 B", "Tested coils."),
    ]


def test_paragraphs_without_letters_and_lists_after_a_colon():
    found = paths(
        page(
            1,
            "SECTION 23 30 00",
            "3.2.1 Hangers",
            "Provide hangers as in Section 23 05 48",
            "for all ducts.",
            "",
            "Submit the following:",
            "a. Fan curves",
            "b. Diagrams",
        )
    )
    assert [(p, t) for _, p, t in found] == [
        ("3.2.1", "Provide hangers as in Section 23 05 48 for all ducts."),
        ("3.2.1 (2)", "Submit the following:"),
        ("3.2.1 a", "Fan curves"),
        ("3.2.1 b", "Diagrams"),
    ]


def test_page_headers_do_not_enter_a_clause():
    pages = [
        page(n, f"Project 77 Page {n}", *body)
        for n, body in enumerate(
            [
                ("SECTION 23 36 00", "2.1 UNITS", "A. Provide units that shall"),
                ("be quiet.", "B. Provide spare filters."),
                ("C. Provide tags.",),
            ],
            1,
        )
    ]
    assert [t for _, _, t in paths(*pages)] == [
        "Provide units that shall be quiet.",
        "Provide spare filters.",
        "Provide tags.",
    ]


@pytest.fixture
def spec(demo):
    admin = demo("admin")
    project = admin.ask(
        "POST", "/projects", 201, json={"number": f"S-{uuid.uuid4().hex[:8]}", "name": "S", "type": "OTHER"}
    )
    data = pdf.section("23 36 00", "Units", pdf.MECHANICAL_SPEC, "T")
    return admin, project["id"], upload(admin, project["id"], data, "SPECIFICATION", "Spec")


def rows(admin, project):
    return {r["clause"]: r for r in admin.ask("GET", f"/requirements?project_id={project}")}


def test_a_new_specification_is_read_by_itself(spec):
    admin, project, _ = spec
    found = rows(admin, project)
    leak = found["2.1 A.1"]
    assert (leak["topic"], leak["page_number"], leak["status"]) == ("LEAKAGE", 1, "OPEN") and len(leak["bbox"]) == 4
    assert found["2.2 A"]["equipment_tags"] == ["VAV-4-01"]


def test_decisions_follow_unchanged_text_to_the_next_revision(spec):
    admin, project, document = spec
    found = rows(admin, project)
    for clause in ("1.2 A", "2.1 A.1"):
        admin.ask("PATCH", f"/requirements/{found[clause]['id']}", json={"status": "CONFIRMED"})
    admin.ask("PATCH", f"/requirements/{found['2.1 B']['id']}", 422, json={"status": "NOT_APPLICABLE"})
    lines = [x.replace("5 years", "2 years") for x in pdf.MECHANICAL_SPEC]
    data = pdf.section("23 36 00", "Units", lines, "T")
    upload(admin, project, data, "SPECIFICATION", "Spec", document["id"], "1")
    now = rows(admin, project)
    assert now["2.1 A.1"]["status"] == "CONFIRMED" and now["2.1 A.1"]["reviewed_by"]
    assert now["1.2 A"]["status"] == "OPEN" and "2 years" in now["1.2 A"]["text"]
    assert {r["revision_label"] for r in now.values()} == {"1"}


def test_reading_again_and_purging(spec):
    admin, project, document = spec
    before = rows(admin, project)
    admin.ask(
        "PATCH", f"/requirements/{before['2.2 A']['id']}", json={"status": "NOT_APPLICABLE", "note": "Owner supplies"}
    )
    admin.ask("POST", "/requirements/read", json={"revision_id": document["latest"]["id"]})
    assert rows(admin, project)["2.2 A"]["note"] == "Owner supplies"
    admin.ask("POST", f"/documents/{document['id']}/purge", json={"reason": "Deletion request"})
    assert rows(admin, project) == {}
