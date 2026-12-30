"""Word files, new reports, malware scanning and the assistant's new skills."""

import io
import socket
import threading

import pytest
from docx import Document as Word

from app.core.config import get_settings
from app.core.errors import ApiError
from app.demo import documents as pdf
from app.documents.validation import scan


@pytest.fixture
def northgate(demo):
    return next(p for p in demo("admin").ask("GET", "/projects") if p["number"] == "P-1063")["id"]


@pytest.mark.parametrize("key", ["requirements", "takeoff", "coordination"])
@pytest.mark.parametrize("kind", ["pdf", "csv", "xlsx", "docx"])
def test_new_reports_in_every_format(demo, northgate, key, kind):
    response = demo("manager").get(f"/api/v1/reports/{key}/export?format={kind}&project_id={northgate}")
    assert response.status_code == 200 and len(response.content) > 500
    if kind == "docx":
        tables = Word(io.BytesIO(response.content)).tables
        assert tables and len(tables[-1].rows) > 1


def test_rfi_as_a_word_file(demo, riverside):
    engineer = demo("engineer")
    rfis = engineer.ask("GET", f"/rfis?project_id={riverside['id']}")
    draft = next(r for r in rfis if r["status"] == "DRAFT")
    document = Word(io.BytesIO(engineer.get(f"/api/v1/rfis/{draft['id']}/export").content))
    text = "\n".join(p.text for p in document.paragraphs)
    assert draft["subject"] in text and "DRAFT: not sent" in text


class Scanner(threading.Thread):
    """Speaks just enough of ClamAV's INSTREAM protocol, and keeps what it was sent."""

    def __init__(self, answer: bytes):
        super().__init__(daemon=True)
        self.answer, self.received = answer, b""
        self.server = socket.create_server(("127.0.0.1", 0))
        self.port = self.server.getsockname()[1]

    def run(self):
        link, _ = self.server.accept()
        with link, link.makefile("rb") as stream:
            assert stream.read(10) == b"zINSTREAM\0"
            while size := int.from_bytes(stream.read(4), "big"):
                self.received += stream.read(size)
            link.sendall(self.answer)


@pytest.fixture
def scanner(monkeypatch):
    def start(answer: bytes) -> Scanner:
        thread = Scanner(answer)
        thread.start()
        monkeypatch.setattr(get_settings(), "clamav_host", "127.0.0.1")
        monkeypatch.setattr(get_settings(), "clamav_port", thread.port)
        return thread

    return start


def test_every_byte_is_scanned(scanner):
    data = bytes(range(256)) * 1000
    clean = scanner(b"stream: OK\0")
    scan(data)
    clean.join(5)
    assert clean.received == data


def test_infected_files_are_not_stored(scanner, demo, riverside):
    scanner(b"stream: Eicar-Signature FOUND\0")
    form = {
        "project_id": riverside["id"],
        "title": "Infected",
        "number": "X",
        "category": "OTHER",
        "revision_label": "0",
    }
    file = {"file": ("x.pdf", pdf.roof_plan("Scan test", 5), "application/pdf")}
    answer = demo("admin").ask("POST", "/documents", 422, data=form, files=file)
    assert answer["error"]["code"] == "malware"
    assert "Infected" not in [d["title"] for d in demo("admin").ask("GET", f"/documents?project_id={riverside['id']}")]


def test_uploads_stop_when_the_scanner_is_silent_or_confused(scanner, monkeypatch):
    scanner(b"INSTREAM size limit exceeded. ERROR\0")
    with pytest.raises(ApiError) as failed:
        scan(b"x")
    assert failed.value.status == 503
    monkeypatch.setattr(get_settings(), "clamav_port", 1)
    with pytest.raises(ApiError) as failed:
        scan(b"x")
    assert failed.value.code == "scanner_unavailable"


@pytest.mark.parametrize("question,expected", [
    ("How many VAVs are on Level 4?", "0 accepted and 3 waiting for review"),
    ("Count the VAV boxes", "5 accepted and 3 waiting"),
    ("What are the requirements for filters?", "about filters"),
    ("Show open coordination issues", "2 coordination issues not settled"),
    ("Which equipment release is late?", "cannot be said which equipment is late"),
])  # fmt: skip
def test_assistant_answers_from_the_new_records(db, demo, northgate, question, expected):
    from sqlalchemy import select

    from app.assistant.skills import answer
    from app.core.context import Ctx
    from app.core.permissions import Role
    from app.models import Organization, Project, User

    project = db.get(Project, northgate)
    user = db.scalar(select(User).where(User.email == "engineer@demo.buildsure.example"))
    ctx = Ctx(db, user, db.get(Organization, project.organization_id), Role.ENGINEER)
    assert expected in answer(ctx, northgate, question).body
