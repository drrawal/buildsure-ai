"""Search by meaning, with a local embedding model. Off unless BUILDSURE_EMBEDDING_MODEL is set.

It only helps to find pages. Exact words still count, every hit shows its page, and nothing found here becomes a value.
"""

import logging

import httpx
import numpy as np
from sqlalchemy import Float, delete, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models import Document, DocumentRevision, PagePassage

log = logging.getLogger("buildsure.search")
PASSAGE = 1200  # characters
BATCH = 32
CLOSE = 0.45  # cosine similarity below this is not related


def passages(text: str) -> list[str]:
    """Whole lines, so a table row or sentence is not cut in half."""
    found, current = [], ""
    for line in (part.strip() for part in text.splitlines()):
        if current and len(current) + len(line) > PASSAGE:
            found.append(current)
            current = ""
        current = f"{current}\n{line}".strip()[: 2 * PASSAGE]
    return [*found, current] if current else found


def embed(texts: list[str], transport: httpx.BaseTransport | None = None) -> list[list[float]]:
    settings = get_settings()
    vectors: list[list[float]] = []
    with httpx.Client(timeout=settings.ollama_timeout_seconds, transport=transport) as client:
        for start in range(0, len(texts), BATCH):
            batch = texts[start : start + BATCH]
            response = client.post(
                f"{settings.ollama_url.rstrip('/')}/api/embed", json={"model": settings.embedding_model, "input": batch}
            )
            response.raise_for_status()
            vectors += response.json()["embeddings"]
    if len(vectors) != len(texts):
        raise ValueError("The embedding model returned a different number of vectors")
    return vectors


def index_revision(db: Session, revision_id: str, pages: list[tuple[int, str]]) -> int | None:
    """Stores the passages of a document. None: off or not available, and word search still works."""
    model = get_settings().embedding_model
    pieces = [(number, piece) for number, text in pages for piece in passages(text)]
    vectors = None
    if model:
        try:
            vectors = embed([piece for _, piece in pieces])  # before any write, so the database is not held up
        except (httpx.HTTPError, ValueError, KeyError) as exc:
            log.warning("pages were not indexed for search by meaning: %s", type(exc).__name__)
    db.execute(delete(PagePassage).where(PagePassage.revision_id == revision_id))
    if vectors is None:
        return None
    db.add_all(
        PagePassage(revision_id=revision_id, page_number=number, text=piece, model=model, vector=vector)
        for (number, piece), vector in zip(pieces, vectors, strict=True)
    )
    return len(pieces)


def similar_pages(db: Session, project_ids: list[str], query: str, limit: int = 20) -> list[tuple[str, int, str]]:
    """(revision, page, passage), the closest first. Empty when search by meaning is off or not available."""
    model = get_settings().embedding_model
    if not model or not project_ids:
        return []
    try:
        [wanted] = embed([query])
    except (httpx.HTTPError, ValueError, KeyError) as exc:
        log.warning("search by meaning is not available: %s", type(exc).__name__)
        return []
    rows = (
        select(PagePassage)
        .join(DocumentRevision, DocumentRevision.id == PagePassage.revision_id)
        .join(Document)
        .where(Document.project_id.in_(project_ids), Document.purged_at.is_(None), PagePassage.model == model)
    )
    if db.get_bind().dialect.name == "postgresql":
        distance = PagePassage.vector.op("<=>", return_type=Float)(wanted)
        found = db.execute(rows.add_columns(distance).order_by(distance).limit(limit * 3)).all()
        ranked = [(1 - far, p) for p, far in found]
    else:
        stored = list(db.scalars(rows))
        if not stored:
            return []
        table, one = np.array([p.vector for p in stored]), np.array(wanted)
        sizes = np.linalg.norm(table, axis=1) * np.linalg.norm(one)
        scores = table @ one / np.where(sizes == 0, 1, sizes)
        ranked = sorted(zip(scores.tolist(), stored, strict=True), key=lambda r: -r[0])
    best: dict[tuple[str, int], str] = {}
    for score, passage in ranked:
        if score >= CLOSE:
            best.setdefault((passage.revision_id, passage.page_number), passage.text)
    return [(revision, page, text) for (revision, page), text in list(best.items())[:limit]]
