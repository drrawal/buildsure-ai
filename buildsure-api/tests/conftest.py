import os
import shutil
import tempfile
from pathlib import Path

# Settings are read at import time, so the environment is prepared before the app is imported.
_root = Path(tempfile.mkdtemp(prefix="buildsure-test-"))
_worker = os.environ.get("PYTEST_XDIST_WORKER")
if _worker:
    # Each worker starts from its own copy of the database that the main process seeded once.
    shutil.copytree(os.environ["BUILDSURE_TEST_TEMPLATE"], _root, dirs_exist_ok=True)
os.environ.update(
    BUILDSURE_ENV="test",
    BUILDSURE_DATABASE_URL=f"sqlite:///{_root.as_posix()}/test.db",
    BUILDSURE_STORAGE_DIR=str(_root / "files"),
    BUILDSURE_RUN_WORKER_IN_API="false",
    BUILDSURE_REQUIRE_IMAGE_VERIFICATION="true",
    BUILDSURE_OCR_THREADS="1",
    BUILDSURE_OLLAMA_URL="",
    BUILDSURE_SMTP_HOST="",
)

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.core.db import SessionLocal, engine  # noqa: E402
from app.demo.seed import DEMO_PASSWORD, create_organization, seed  # noqa: E402
from app.main import app  # noqa: E402

API = "/api/v1"


class Client(TestClient):
    """Adds the API prefix and returns JSON after checking the status."""

    def ask(self, method: str, path: str, expect: int = 200, **kwargs):
        response = self.request(method, API + path, **kwargs)
        assert response.status_code == expect, f"{method} {path}: {response.status_code} {response.text[:500]}"
        return response.json()


def sign_in(email: str, password: str = DEMO_PASSWORD) -> Client:
    client = Client(app)
    client.ask("POST", "/auth/login", json={"email": email, "password": password})
    return client


def pytest_configure(config):
    if not _worker:
        build_world()
        engine.dispose()  # folds the write-ahead log into the file before workers copy it
        os.environ["BUILDSURE_TEST_TEMPLATE"] = str(_root)


def pytest_unconfigure(config):
    engine.dispose()
    shutil.rmtree(_root, ignore_errors=True)


def build_world():
    """The migrated database with the demo organization, plus an unrelated organization."""
    from app.cli import migrate

    migrate()
    seed()
    create_organization("Other Company", "other@example.com", "Other Admin", "other-password-123")


@pytest.fixture(scope="session")
def world():
    """Marks tests that use the seeded database."""


@pytest.fixture
def db(world):
    with SessionLocal() as session:
        yield session


@pytest.fixture
def demo(world):
    return lambda who: sign_in(f"{who}@demo.buildsure.example")


@pytest.fixture
def outsider(world):
    return sign_in("other@example.com", "other-password-123")


@pytest.fixture
def riverside(demo):
    return next(p for p in demo("admin").ask("GET", "/projects") if p["number"] == "P-1042")
