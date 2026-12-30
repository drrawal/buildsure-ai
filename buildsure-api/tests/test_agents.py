"""The agents and skills described in the Markdown files are the ones that really run."""

import importlib
import io

import pytest
from pypdf import PdfReader, PdfWriter

from app.agents.catalog import AGENTS, SKILLS, agents, skills
from app.core import jobs
from app.demo import documents as pdf
from app.documents.classify import doubt, suggest
from tests.test_workflow import upload

INVOICE = "Invoice number DJ-0002 Date due March 1 Bill to Example Builder Subtotal $120.00 Amount due $120.00"
RFI = "REQUEST FOR INFORMATION RFI 028 Question: where does the condensate go? Response: to the floor drain."


def test_every_description_matches_the_code():
    assert {p.parent.name for p in AGENTS.glob("*/AGENT.md")} == set(agents())
    assert {p.parent.name for p in SKILLS.glob("*/SKILL.md")} == set(skills()) and len(skills()) == 8
    for skill in skills().values():
        for path in skill.uses:
            module, function = path.split(":")
            assert callable(getattr(importlib.import_module(module), function)), path
    used = {s for a in agents().values() for s in a.skills}
    assert used == set(skills())
    for agent in agents().values():
        importlib.import_module(f"app.agents.{agent.name}.agent")


@pytest.mark.parametrize(
    ("text", "category"),
    [
        (INVOICE, "OTHER"),
        (RFI, "OTHER"),
        ("SECTION 23 74 13 Packaged Units PART 1 - GENERAL 1.1 SUMMARY", "SPECIFICATION"),
        ("FAN-COIL UNIT SCHEDULE NO. CFM SENSIBLE MBH", "SCHEDULE"),
        ("Product Data Unit Tag: RTU-1 Manufacturer: Example", "PRODUCT_DATA"),
    ],
)
def test_suggestions_need_two_signs(text, category):
    assert suggest(text).category == category
    assert suggest(text.split()[0]) is None


def test_doubts_are_raised_only_when_they_matter():
    assert "looks like an invoice" in doubt("PRODUCT_DATA", INVOICE)
    assert doubt("OTHER", INVOICE) == ""
    assert doubt("DRAWING", "UNIT SCHEDULE CFM MBH") == ""
    assert doubt("PRODUCT_DATA", "UNIT SCHEDULE CFM MBH") == ""  # a submittal may start with a copied schedule
    assert doubt("SCHEDULE", "") == ""


def test_a_run_records_what_each_agent_did(demo, riverside):
    admin = demo("admin")
    writer = PdfWriter()
    writer.add_page(PdfReader(io.BytesIO(pdf.product_data([], "Agents test", [("Invoice", INVOICE)]))).pages[1])
    out = io.BytesIO()
    writer.write(out)
    document = upload(admin, riverside["id"], "PRODUCT_DATA", out.getvalue())
    jobs.run_until_idle()
    read = admin.ask("GET", f"/documents/{document['id']}/extraction")
    assert "looks like an invoice" in read["revision"]["status_detail"]
    assert admin.ask("GET", f"/documents/{document['id']}")["category"] == "PRODUCT_DATA"
    steps = read["run"]["summary"]["steps"]
    assert [s["agent"] for s in steps] == ["document_agent", "verification_agent", "hvac_compliance_agent"]
    assert all(set(s["skills"]) <= set(agents()[s["agent"]].skills) and s["result"] for s in steps)
    listed = demo("viewer").ask("GET", "/agents")
    assert [a["name"] for a in listed] == list(agents()) and all(a["skills"] for a in listed)
