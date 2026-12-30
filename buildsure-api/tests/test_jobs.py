"""A restart in the middle of a job must not leave the document stuck."""

import time
from datetime import timedelta

import pytest
from sqlalchemy import delete

from app.core import jobs
from app.core.db import SessionLocal, utcnow
from app.models import Job


@pytest.fixture(autouse=True)
def clean(world):
    yield
    with SessionLocal() as db:
        db.execute(delete(Job).where(Job.kind == "probe"))
        db.commit()


@pytest.fixture
def kind(monkeypatch):
    calls = []
    monkeypatch.setitem(jobs._handlers, "probe", (lambda db, payload: calls.append(payload), lambda *a: None))
    return calls


def add(**fields) -> str:
    with SessionLocal() as db:
        job = Job(kind="probe", payload={}, created_at=utcnow() - timedelta(days=9), **fields)
        db.add(job)
        db.commit()
        return job.id


def get(job_id: str) -> Job:
    with SessionLocal() as db:
        return db.get(Job, job_id)


def test_an_interrupted_job_runs_again_but_a_running_one_is_left_alone(kind):
    alive = add(status="RUNNING", attempts=1, locked_at=utcnow() - timedelta(seconds=60))
    dead = add(status="RUNNING", attempts=1, locked_at=utcnow() - timedelta(minutes=3))
    jobs.run_until_idle()
    assert len(kind) == 1
    assert get(dead).status == "DONE"
    assert get(alive).status == "RUNNING"


def test_a_long_job_keeps_its_claim(monkeypatch):
    seen = []

    def slow(db, payload):  # noqa: ANN001
        before = get(job_id).locked_at
        time.sleep(0.3)
        seen.append(get(job_id).locked_at > before)

    monkeypatch.setattr(jobs, "RENEW_SECONDS", 0.05)
    monkeypatch.setitem(jobs._handlers, "probe", (slow, lambda *a: None))
    job_id = add()
    jobs.run_until_idle()
    assert seen == [True]
