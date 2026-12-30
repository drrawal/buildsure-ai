import asyncio
import threading
import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from pathlib import Path

from pgvector.sqlalchemy import Vector as PgVector
from sqlalchemy import JSON, DateTime, create_engine, event
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker
from sqlalchemy.types import TypeDecorator

from app.core.config import get_settings


class Base(DeclarativeBase):
    pass


class UtcDateTime(TypeDecorator):
    """Always returns timezone-aware UTC values, including on SQLite, which drops the timezone."""

    impl = DateTime(timezone=True)
    cache_ok = True

    def process_bind_param(self, value: datetime | None, dialect):  # noqa: ANN001
        if value is None:
            return None
        if value.tzinfo is None:
            raise ValueError("Naive datetimes are not allowed")
        return value.astimezone(UTC)

    def process_result_value(self, value: datetime | None, dialect):  # noqa: ANN001
        if value is None:
            return None
        return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


class Vector(TypeDecorator):
    """A pgvector column on PostgreSQL. On SQLite, which is for development only, a JSON list."""

    impl = JSON
    cache_ok = True

    def load_dialect_impl(self, dialect):  # noqa: ANN001
        return dialect.type_descriptor(PgVector() if dialect.name == "postgresql" else JSON())

    def process_bind_param(self, value, dialect):  # noqa: ANN001
        return None if value is None else [float(v) for v in value]

    def process_result_value(self, value, dialect):  # noqa: ANN001
        return None if value is None else [float(v) for v in value]


def new_id() -> str:
    return str(uuid.uuid4())


_clock_lock = threading.Lock()
_last_time = datetime.min.replace(tzinfo=UTC)


def utcnow() -> datetime:
    """Strictly increasing within a process, so rows written together keep their order.

    The Windows clock can return the same value for several milliseconds.
    """
    global _last_time
    with _clock_lock:
        _last_time = max(datetime.now(UTC), _last_time + timedelta(microseconds=1))
        return _last_time


# Connections one API process may open, and how many of them requests may use. The rest are for background work.
POOL = {"pool_size": 10, "max_overflow": 10}
REQUEST_SLOTS = 15


def build_engine(url: str):
    if not url.startswith("sqlite"):
        return create_engine(url, pool_pre_ping=True, **POOL)
    path = url.removeprefix("sqlite:///")
    if path and path != ":memory:":
        Path(path).parent.mkdir(parents=True, exist_ok=True)
    options = {} if path in {"", ":memory:"} else POOL
    engine = create_engine(url, connect_args={"check_same_thread": False, "timeout": 30}, **options)

    @event.listens_for(engine, "connect")
    def _pragmas(connection, _record):  # noqa: ANN001
        cursor = connection.cursor()
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    return engine


engine = build_engine(get_settings().database_url)
SessionLocal = sessionmaker(engine, expire_on_commit=False)


_slots = asyncio.Semaphore(REQUEST_SLOTS)


async def get_db() -> AsyncIterator[Session]:
    """One session for each request.

    Requests wait for a slot here, before they hold a connection or a worker thread. Without this, a burst of requests
    takes every connection, every thread then waits for a connection, and none is left to give one back.
    """
    async with _slots:
        with SessionLocal() as session:
            yield session
