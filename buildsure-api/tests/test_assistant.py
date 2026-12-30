import json

import httpx
import pytest

from app.assistant import model
from app.core.config import get_settings


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Find all HVAC equipment.", "RTU-4"),
        ("Compare RTU-1 with specifications.", "5,000 cfm"),
        ("Show failed submittals.", "AIRFLOW"),
        ("Find missing requirements.", "wiring diagrams"),
        ("Summarize drawing revisions.", "6,600 cfm"),
        ("Identify potential document conflicts.", "do not disagree"),
        ("Draft an RFI about roof curb supply", "saved as a draft"),
    ],
)
def test_skills_answer_from_records(demo, riverside, text, expected):
    reply = demo("engineer").ask("POST", "/assistant/ask", json={"project_id": riverside["id"], "text": text})
    message = reply["messages"][-1]
    assert message["mode"] == "RECORDS" and not message["machine_written"]
    if expected == "AIRFLOW":
        expected = "Supply airflow"
    assert expected.lower() in json.dumps(message, ensure_ascii=False).lower()


def test_other_questions_return_sources_only(demo, riverside):
    body = {"project_id": riverside["id"], "text": "hail guards and factory disconnect"}
    message = demo("viewer").ask("POST", "/assistant/ask", json=body)["messages"][-1]
    assert message["mode"] == "SEARCH"
    assert "hail guards" in message["citations"][0]["excerpt"]


def test_read_only_user_cannot_create_an_rfi_through_the_assistant(demo, riverside):
    viewer = demo("viewer")
    before = len(viewer.ask("GET", f"/rfis?project_id={riverside['id']}"))
    body = {"project_id": riverside["id"], "text": "Draft an RFI about roof curbs"}
    assert "does not allow" in viewer.ask("POST", "/assistant/ask", json=body)["messages"][-1]["body"]
    assert len(viewer.ask("GET", f"/rfis?project_id={riverside['id']}")) == before


def test_conversations_are_private(demo, riverside):
    body = {"project_id": riverside["id"], "text": "Find all equipment"}
    conversation = demo("engineer").ask("POST", "/assistant/ask", json=body)
    demo("admin").ask("GET", f"/assistant/conversations/{conversation['id']}", 404)


def fake_model(monkeypatch, answer):
    monkeypatch.setattr(get_settings(), "ollama_url", "http://model.test")
    reply = answer if isinstance(answer, str) else json.dumps(answer)
    transport = httpx.MockTransport(lambda _: httpx.Response(200, json={"message": {"content": reply}}))
    return model.write_from_sources("What airflow?", ["RTU-1 needs 5,000 CFM.", "Other text"], transport)


def test_grounded_model_answer_is_kept(monkeypatch):
    assert fake_model(monkeypatch, {"text": "RTU-1 needs 5,000 CFM.", "sources": [1]}).sources == [1]


@pytest.mark.parametrize(
    "answer",
    [
        {"text": "RTU-1 needs 6,000 CFM.", "sources": [1]},  # number is not in the source
        {"text": "RTU-1 needs 5,000 CFM.", "sources": [2]},  # cites the wrong source
        {"text": "RTU-1 needs 5,000 CFM.", "sources": [9]},  # source does not exist
        {"text": "RTU-1 needs 5,000 CFM.", "sources": []},
        "not json",
    ],
)
def test_ungrounded_model_answers_are_discarded(monkeypatch, answer):
    assert fake_model(monkeypatch, answer) is None
