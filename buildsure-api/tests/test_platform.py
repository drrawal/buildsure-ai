"""The optional parts: S3 storage, Redis, search by meaning, the deep agent and the MCP server."""

import asyncio
import threading
import time

import fakeredis
import httpx
import pytest
import redis
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage
from minio import Minio
from moto.server import ThreadedMotoServer
from sqlalchemy import select
from starlette.testclient import TestClient

from app import mcp_server
from app.assistant import deep
from app.assistant.tools import TOOLS
from app.core import jobs, wake
from app.core.config import Settings, get_settings
from app.core.db import SessionLocal, utcnow
from app.demo import documents as pdf
from app.demo.seed import DEMO_PASSWORD
from app.documents.storage import S3Storage
from app.main import app
from app.models import AccessToken, PagePassage, User
from app.search import meaning
from tests.test_workflow import upload


def test_s3_storage_never_overwrites_an_original():
    server = ThreadedMotoServer(port=0, verbose=False)
    server.start()
    try:
        host, port = server.get_host_and_port()
        client = Minio(
            f"127.0.0.1:{port}", access_key="test", secret_key="test-secret", secure=False, region="us-east-1"
        )
        store = S3Storage(client, "buildsure")
        store.save("project/one.pdf", b"first")
        with pytest.raises(FileExistsError):
            store.save("project/one.pdf", b"second")
        assert store.load("project/one.pdf") == b"first"
        S3Storage(client, "buildsure").delete("project/one.pdf")
        store.save("project/one.pdf", b"third")
        assert store.load("project/one.pdf") == b"third"
    finally:
        server.stop()


def test_production_settings_must_be_complete():
    good = {"env": "production", "database_url": "postgresql+psycopg://x", "_env_file": None}
    Settings(**good)
    for bad in ({"storage": "s3"}, {"deep_agent": True}, {"embedding_model": "nomic-embed-text"}):
        with pytest.raises(ValueError):
            Settings(**good, **bad)


def test_redis_only_wakes_workers(world, monkeypatch):
    bell = fakeredis.FakeRedis()
    monkeypatch.setattr(wake, "client", lambda: bell)
    stop = threading.Event()
    with SessionLocal() as db:
        jobs.enqueue(db, "nothing", {})
        assert bell.llen(wake.BELL) == 0  # not before the job is really saved
        db.rollback()
    wake.ring()
    started = time.monotonic()
    wake.wait(stop, 5)
    assert time.monotonic() - started < 2 and bell.llen(wake.BELL) == 0

    class Down:
        def __getattr__(self, name):
            def fail(*args, **kwargs):
                raise redis.ConnectionError

            return fail

    monkeypatch.setattr(wake, "client", Down)
    wake.ring()
    wake.wait(stop, 0.05)


def test_search_by_meaning_adds_pages_and_is_purged(demo, riverside, monkeypatch):
    """A tiny stand-in for the model: words of the same topic share a direction."""
    topics = (("noise", "sound", "quiet"), ("warranty", "startup"), ("airflow", "cfm"))

    def embed(texts, transport=None):
        return [[*(sum(t.lower().count(w) for w in topic) for topic in topics), 0.01] for t in texts]

    monkeypatch.setattr(meaning, "embed", embed)
    monkeypatch.setattr(get_settings(), "embedding_model", "stand-in")
    admin = demo("admin")
    page = "Units shall be quiet in patient rooms, with low sound power at the diffuser."
    document = upload(admin, riverside["id"], "OTHER", pdf.product_data([], "Acoustics", [("Acoustics", page)]))
    jobs.run_until_idle()
    query = f"/search?q=noise&project_id={riverside['id']}"
    [hit] = admin.ask("GET", query)["pages"]
    assert hit["source"]["document_id"] == document["id"] and "quiet" in hit["excerpt"]
    # When the model does not answer, word search still works.
    monkeypatch.setattr(meaning, "embed", lambda *_: (_ for _ in ()).throw(httpx.ConnectError("down")))
    assert admin.ask("GET", query)["pages"] == []
    assert admin.ask("GET", f"/search?q=diffuser&project_id={riverside['id']}")["pages"]
    admin.ask("POST", f"/documents/{document['id']}/purge", json={"reason": "Test of retention"})
    with SessionLocal() as db:
        ids = [r["id"] for r in admin.ask("GET", f"/documents/{document['id']}")["revisions"]]
        assert db.scalars(select(PagePassage).where(PagePassage.revision_id.in_(ids))).all() == []


class Scripted(GenericFakeChatModel):
    """Plays back a model's replies, so the agent's real loop, tools and checks run without a model."""

    def bind_tools(self, tools, **kwargs):
        return self


def script(*replies) -> Scripted:
    return Scripted(messages=iter(replies))


def use(tool: str, text: str = "") -> AIMessage:
    return AIMessage("", tool_calls=[{"name": tool, "args": {"text": text}, "id": f"call-{tool}"}])


@pytest.fixture
def ask_deep(demo, riverside, monkeypatch):
    monkeypatch.setattr(get_settings(), "deep_agent", True)

    def ask(*replies, text="Which unit moves the most air here?"):
        monkeypatch.setattr(deep, "_model", lambda: script(*replies))
        body = {"project_id": riverside["id"], "text": text}
        return demo("engineer").ask("POST", "/assistant/ask", json=body)["messages"][-1]

    return ask


def test_the_deep_agent_answers_from_tools(ask_deep):
    good = ask_deep(use("compare_unit", "RTU-3"), AIMessage("RTU-3 is scheduled at 6,600 cfm in M-601."))
    assert good["machine_written"] and "6,600" in good["body"] and good["citations"]


@pytest.mark.parametrize(
    "replies",
    [
        [AIMessage("RTU-3 is scheduled at 6,600 cfm.")],  # no tool used
        [use("compare_unit", "RTU-3"), AIMessage("RTU-3 moves 7,777 cfm.")],  # invented number
        [use("compare_unit", "RTU-3"), AIMessage("RTU-3 is approved.")],  # a verdict
        [use("write_file"), AIMessage("")],  # nothing useful
        [],  # the model fails
    ],
)
def test_unsupported_answers_are_thrown_away(ask_deep, replies):
    reply = ask_deep(*replies)
    assert reply["mode"] == "SEARCH" and not reply["machine_written"] and "7,777" not in reply["body"]


def test_no_tool_can_write():
    assert "draft_rfi" not in {t.name for t in TOOLS}


@pytest.fixture
def mcp(world):
    server = mcp_server.build_server()
    with TestClient(mcp_server.build_app(server), base_url="http://localhost:5173") as client:

        def call(token, method, **params):
            headers = {"Accept": "application/json, text/event-stream", "Authorization": f"Bearer {token}"}
            body = {"jsonrpc": "2.0", "id": 1, "method": method, "params": params}
            return client.post("/mcp", json=body, headers=headers)

        yield call


def test_mcp_reads_what_the_person_may_read(mcp, demo, outsider, riverside, monkeypatch):
    engineer = demo("engineer")
    engineer.ask("POST", "/auth/tokens", 409, json={"name": "Desk tool"})
    monkeypatch.setattr(get_settings(), "mcp_enabled", True)
    made = engineer.ask("POST", "/auth/tokens", 201, json={"name": "Desk tool"})
    token = made["token"]
    assert "token" not in engineer.ask("GET", "/auth/tokens")["tokens"][0]
    with SessionLocal() as db:
        assert token not in str([vars(t) for t in db.scalars(select(AccessToken))])

    listed = mcp(token, "tools/list").json()["result"]["tools"]
    assert {t["name"] for t in listed} == {"list_projects", *(t.name for t in TOOLS)}
    assert all(t["annotations"]["readOnlyHint"] for t in listed)

    def run(name, who=token, **arguments):
        return mcp(who, "tools/call", name=name, arguments=arguments).json()["result"]

    projects = run("list_projects")["structuredContent"]["projects"]
    assert riverside["id"] in [p["project_id"] for p in projects]
    unit = run("compare_unit", project_id=riverside["id"], text="RTU-3")
    assert "6,600 cfm" in str(unit["structuredContent"]["rows"]) and unit["structuredContent"]["sources"]

    # Someone from another organization has a valid token, and still sees nothing of this project.
    other = outsider.ask("POST", "/auth/tokens", 201, json={"name": "Other"})["token"]
    refused = run("compare_unit", who=other, project_id=riverside["id"], text="RTU-3")
    assert refused["isError"] and "6,600" not in str(refused)
    assert run("list_projects", who=other)["structuredContent"]["projects"] == []

    assert mcp("wrong", "tools/list").status_code == 401
    # The token is for MCP only: it does not open the normal API.
    assert (
        engineer.__class__(engineer.app)
        .get("/api/v1/projects", headers={"Authorization": f"Bearer {token}"})
        .status_code
        == 401
    )
    outsider.ask("DELETE", f"/auth/tokens/{made['id']}", 404)
    engineer.ask("DELETE", f"/auth/tokens/{made['id']}")
    assert mcp(token, "tools/list").status_code == 401


def test_mcp_tokens_expire_and_end_with_the_account(mcp, demo, monkeypatch):
    monkeypatch.setattr(get_settings(), "mcp_enabled", True)
    made = demo("viewer").ask("POST", "/auth/tokens", 201, json={"name": "Old"})
    assert mcp(made["token"], "tools/list").status_code == 200
    with SessionLocal() as db:
        user = db.scalar(select(User).where(User.email == "viewer@demo.buildsure.example"))
        user.is_active = False
        db.commit()
        assert mcp(made["token"], "tools/list").status_code == 401
        user.is_active = True
        db.get(AccessToken, made["id"]).expires_at = utcnow()
        db.commit()
    assert mcp(made["token"], "tools/list").status_code == 401


def test_a_burst_of_requests_waits_instead_of_failing():
    """More requests than connections and worker threads together. They used to block each other until a timeout."""

    async def burst() -> list[int]:
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app), base_url="http://localhost:5173") as client:
            login = {"email": "admin@demo.buildsure.example", "password": DEMO_PASSWORD}
            assert (await client.post("/api/v1/auth/login", json=login)).status_code == 200
            answers = await asyncio.gather(*(client.get("/api/v1/projects") for _ in range(80)))
            return [a.status_code for a in answers]

    started = time.monotonic()
    assert asyncio.run(burst()) == [200] * 80
    assert time.monotonic() - started < 25
