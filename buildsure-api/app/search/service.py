"""Ranked search over project records: exact words, plus pages with a similar meaning when that is turned on."""

import math
import re
from collections import Counter

from sqlalchemy import or_, select
from sqlalchemy.orm import selectinload

from app.compliance.queries import SourceRef, source_ref
from app.core.context import Ctx
from app.core.schemas import Out
from app.models import Document, DocumentRevision, Page, Rfi, Submittal
from app.search.meaning import similar_pages

STOP = frozenset(
    [
        "a",
        "an",
        "and",
        "are",
        "as",
        "at",
        "be",
        "by",
        "can",
        "do",
        "does",
        "for",
        "from",
        "has",
        "have",
        "how",
        "in",
        "is",
        "it",
        "me",
        "my",
        "of",
        "on",
        "or",
        "our",
        "show",
        "that",
        "the",
        "their",
        "there",
        "this",
        "to",
        "was",
        "we",
        "what",
        "when",
        "where",
        "which",
        "who",
        "will",
        "with",
        "you",
        "your",
        "all",
        "any",
        "find",
        "please",
        "tell",
        "about",
    ]
)


class Citation(Out):
    source: SourceRef
    excerpt: str
    superseded: bool = False


class RecordHit(Out):
    id: str
    project_id: str
    project_name: str
    title: str
    detail: str


def tokens(text: str) -> list[str]:
    return [t for t in re.findall(r"[a-z0-9]+(?:[-./][a-z0-9]+)*", text.lower()) if t not in STOP and len(t) > 1]


def _escape(token: str) -> str:
    return token.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _any(column, words: list[str]):  # noqa: ANN001, ANN202
    return or_(*(column.ilike(f"%{_escape(w)}%", escape="\\") for w in words))


def excerpt(text: str, words: list[str], width: int = 220) -> str:
    """The lines around the best match, taken verbatim from the page."""
    lines = [line for line in text.splitlines() if line.strip()]
    if not lines:
        return ""
    scores = [sum(w in line.lower() for w in words) for line in lines]
    best = scores.index(max(scores))
    picked = " ".join(lines[max(0, best - 1) : best + 2])
    return picked if len(picked) <= width else picked[: width - 1].rstrip() + "…"


def search_pages(ctx: Ctx, project_ids: list[str], query: str, limit: int = 20) -> list[Citation]:
    words = tokens(query)
    if not words:
        return []
    close = similar_pages(ctx.db, project_ids, query, limit)
    near = {(revision, number): rank for rank, (revision, number, _) in enumerate(close)}
    rows = list(
        ctx.db.scalars(
            select(Page)
            .join(DocumentRevision, DocumentRevision.id == Page.revision_id)
            .join(Document)
            .where(Document.project_id.in_(project_ids), Document.purged_at.is_(None), _any(Page.text, words))
        )
    )
    listed = {(p.revision_id, p.number) for p in rows}
    if missing := near.keys() - listed:
        found = ctx.db.scalars(select(Page).where(Page.revision_id.in_({r for r, _ in missing})))
        rows += [p for p in found if (p.revision_id, p.number) in missing]
    revisions = {
        r.id: r
        for r in ctx.db.scalars(
            select(DocumentRevision)
            .where(DocumentRevision.id.in_({p.revision_id for p in rows}))
            .options(selectinload(DocumentRevision.document).selectinload(Document.revisions))
        )
    }
    texts = [p.text.lower() for p in rows]
    rarity = {w: math.log(1 + len(texts) / (1 + sum(w in t for t in texts))) for w in words}
    scored = []
    for page, text in zip(rows, texts, strict=True):
        found = [w for w in words if w in text]
        score = sum(rarity[w] * (1 + math.log(text.count(w))) for w in found) * (len(found) / len(words))
        revision = revisions[page.revision_id]
        superseded = revision.document.revisions[-1].id != revision.id
        scored.append((superseded, -score, page.number, page, revision))
    scored.sort(key=lambda row: row[:3])
    if near:
        # Both lists count by rank: their scores have different scales.
        place = {id(row): n for n, row in enumerate(scored)}
        scored.sort(
            key=lambda row: (
                row[0],
                -(1 / (60 + place[id(row)]) if row[1] else 0)
                - (1 / (60 + near[(row[4].id, row[2])]) if (row[4].id, row[2]) in near else 0),
            )
        )
    passages = {(revision, number): text for revision, number, text in close}
    return [
        Citation(
            source=source_ref(revision, page.number),
            excerpt=excerpt(page.text if score else passages.get((revision.id, page.number), page.text), words),
            superseded=superseded,
        )
        for superseded, score, _, page, revision in scored[:limit]
    ]


def search_submittals(ctx: Ctx, project_ids: list[str], query: str, limit: int = 20) -> list[RecordHit]:
    words = tokens(query)
    if not words:
        return []
    rows = ctx.db.scalars(
        select(Submittal)
        .where(
            Submittal.project_id.in_(project_ids),
            or_(
                _any(Submittal.title, words), _any(Submittal.number, words),
                _any(Submittal.manufacturer, words), _any(Submittal.spec_section, words),
            ),
        )
        .limit(limit)
    )  # fmt: skip
    return [
        RecordHit(id=s.id, project_id=s.project_id, project_name=s.project.name, title=f"{s.number} {s.title}",
                  detail=s.manufacturer or s.spec_section)
        for s in rows
    ]  # fmt: skip


def search_rfis(ctx: Ctx, project_ids: list[str], query: str, limit: int = 20) -> list[RecordHit]:
    words = tokens(query)
    if not words:
        return []
    rows = ctx.db.scalars(
        select(Rfi)
        .where(
            Rfi.project_id.in_(project_ids),
            or_(_any(Rfi.subject, words), _any(Rfi.number, words), _any(Rfi.question, words)),
        )
        .limit(limit)
    )
    return [
        RecordHit(id=r.id, project_id=r.project_id, project_name=r.project.name, title=f"{r.number} {r.subject}",
                  detail=r.question[:160])
        for r in rows
    ]  # fmt: skip


def similarity(left: str, right: str) -> float:
    """Cosine similarity of word counts, 0 to 1."""
    a, b = Counter(tokens(left)), Counter(tokens(right))
    shared = sum(a[t] * b[t] for t in a.keys() & b.keys())
    size = math.sqrt(sum(v * v for v in a.values())) * math.sqrt(sum(v * v for v in b.values()))
    return shared / size if size else 0.0
