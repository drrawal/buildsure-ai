"""Tells waiting workers at once that a job was saved, through Redis.

Redis is only a doorbell. The job itself lives in the database, so nothing is lost when Redis is down: workers then
simply look for work every second.
"""

import logging
import threading
from functools import lru_cache

import redis

from app.core.config import get_settings

log = logging.getLogger("buildsure.jobs")
BELL = "buildsure:jobs"


@lru_cache
def client() -> redis.Redis | None:
    url = get_settings().redis_url
    return redis.Redis.from_url(url, socket_connect_timeout=1, socket_timeout=10) if url else None


def ring() -> None:
    server = client()
    if server is None:
        return
    try:
        server.lpush(BELL, "1")
        server.ltrim(BELL, 0, 63)
    except redis.RedisError as exc:
        log.warning("could not wake the workers: %s", type(exc).__name__)


def wait(stop: threading.Event, seconds: float) -> None:
    """Returns when a job was announced, or after the normal polling time."""
    server = client()
    if server is None:
        stop.wait(seconds)
        return
    try:
        server.blpop([BELL], timeout=max(1, seconds))
    except redis.RedisError:
        stop.wait(seconds)
