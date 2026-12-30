"""A small database-backed job queue. PostgreSQL workers claim rows with SKIP LOCKED."""

import logging
import threading
import traceback
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import timedelta

from sqlalchemy import event, or_, select, update
from sqlalchemy.orm import Session

from app.core import wake
from app.core.config import get_settings
from app.core.db import SessionLocal, utcnow
from app.models import Job

log = logging.getLogger("buildsure.jobs")
RENEW_SECONDS = 20.0

Handler = Callable[[Session, dict], None]
FailureHandler = Callable[[Session, dict, str], None]
_handlers: dict[str, tuple[Handler, FailureHandler]] = {}


def register(kind: str, handler: Handler, on_failure: FailureHandler) -> None:
    _handlers[kind] = (handler, on_failure)


def enqueue(db: Session, kind: str, payload: dict) -> Job:
    """Adds the job to the caller's transaction, so a job never exists without its record."""
    job = Job(kind=kind, payload=payload)
    db.add(job)
    event.listen(db, "after_commit", lambda _: wake.ring(), once=True)
    return job


def _claim(db: Session) -> Job | None:
    now = utcnow()
    lease = now - timedelta(minutes=get_settings().job_lease_minutes)
    job = db.scalar(
        select(Job)
        .where(
            Job.run_after <= now,
            or_(Job.status == "QUEUED", (Job.status == "RUNNING") & (Job.locked_at < lease)),
        )
        .order_by(Job.created_at)
        .limit(1)
        .with_for_update(skip_locked=True)
    )
    if job:
        job.status, job.locked_at, job.attempts = "RUNNING", now, job.attempts + 1
        db.commit()
    return job


@contextmanager
def _keep_claim(job_id: str) -> Iterator[None]:
    """Renews the claim while the job runs. After a crash or restart it expires, and the job runs again."""
    done = threading.Event()

    def renew() -> None:
        while not done.wait(RENEW_SECONDS):
            try:
                with SessionLocal() as db:
                    db.execute(update(Job).where(Job.id == job_id, Job.status == "RUNNING").values(locked_at=utcnow()))
                    db.commit()
            except Exception:
                log.warning("could not renew the claim on job %s", job_id, exc_info=True)

    thread = threading.Thread(target=renew, name="job-claim", daemon=True)
    thread.start()
    try:
        yield
    finally:
        done.set()
        thread.join()


def run_one() -> bool:
    """Run the next due job. Returns False when there is nothing to do."""
    with SessionLocal() as db:
        job = _claim(db)
        if job is None:
            return False
        handler, on_failure = _handlers[job.kind]
        job_id, payload = job.id, dict(job.payload)
        try:
            with _keep_claim(job_id):
                handler(db, payload)
            job.status, job.error = "DONE", ""
            db.commit()
        except Exception as exc:
            db.rollback()
            log.error("job %s (%s) failed: %s", job_id, job.kind, traceback.format_exc())
            job = db.get(Job, job_id)
            job.error = f"{type(exc).__name__}: {exc}"[:2000]
            if job.attempts >= job.max_attempts:
                job.status = "FAILED"
                on_failure(db, payload, job.error)
            else:
                job.status = "QUEUED"
                job.run_after = utcnow() + timedelta(seconds=5 * 2**job.attempts)
            db.commit()
        return True


def run_until_idle() -> None:
    while run_one():
        pass


def work_forever(stop: threading.Event) -> None:
    log.info("worker started")
    while not stop.is_set():
        try:
            busy = run_one()
        except Exception:
            log.exception("worker loop error")
            busy = False
        if not busy:
            wake.wait(stop, get_settings().job_poll_seconds)
