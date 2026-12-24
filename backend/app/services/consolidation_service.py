"""Safe memory consolidation (Task 6).

Groups several original memories into a derived, clearly-labelled
summary collection without ever modifying, replacing, or hiding the
originals (content, authors, timestamps, correction history and task
links all stay on the source records).

- Summaries are extractive and deterministic (no external AI calls):
  each source contributes its title, attribution, and opening sentences.
  The summary text is prefixed as derived information.
- New consolidations are ``candidate`` + ``needs_review``; only an
  administrator can publish them. They are never presented as
  established fact before approval.
- Provenance: exact source memory IDs plus a snapshot (updated_at +
  content hash per source). If a source is corrected, superseded, or
  deleted, the consolidation becomes ``stale`` and needs refresh/review.
- Creation is idempotent via a dedupe key over (sorted source IDs,
  title): retries return the existing consolidation.
"""

from __future__ import annotations

import hashlib
import re
from datetime import datetime, timezone

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.agent import utcnow
from app.models.consolidation import (
    CONSOLIDATION_CANDIDATE,
    CONSOLIDATION_PUBLISHED,
    CONSOLIDATION_REJECTED,
    CONSOLIDATION_STALE,
    Consolidation,
)
from app.models.memory import LIFECYCLE_SUPERSEDED
from app.repositories import agent_repository, memory_repository
from app.services import memory_service

_SENTENCE_RE = re.compile(r"[^.!?]+[.!?]?")
MAX_SOURCES = 20
_SUMMARY_PREFIX = (
    "[Consolidated summary - derived information assembled from {n} source "
    "memories listed below; original source memories remain authoritative "
    "and unchanged.]"
)


class ConsolidationNotFoundError(LookupError):
    pass


def _epoch(value: datetime | None) -> float | None:
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.timestamp()


def _content_hash(text: str) -> str:
    return hashlib.sha256((text or "").encode("utf-8")).hexdigest()[:16]


def _snapshot_for(db: Session, source_ids: list[int]) -> dict:
    snapshot: dict[str, dict] = {}
    for memory_id in source_ids:
        record = memory_repository.get_by_id(db, memory_id, include_deleted=True)
        if record is None:
            snapshot[str(memory_id)] = {"missing": True}
        else:
            snapshot[str(memory_id)] = {
                "updated_at": _epoch(record.updated_at),
                "content_hash": _content_hash(record.content),
                "deleted": record.deleted_at is not None,
                "lifecycle_status": record.lifecycle_status,
            }
    return snapshot


def dedupe_key_for(source_ids: list[int], title: str) -> str:
    raw = ",".join(str(i) for i in sorted(source_ids)) + "|" + (title or "").strip().lower()
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _extractive_excerpt(content: str, limit: int = 320) -> str:
    sentences = [s.strip() for s in _SENTENCE_RE.findall(content or "") if s.strip()]
    excerpt = " ".join(sentences[:2])
    if len(excerpt) > limit:
        excerpt = excerpt[: limit - 1].rstrip() + "…"
    return excerpt or (content or "")[:limit]


def _build_summary(db: Session, title: str, records: list) -> str:
    lines = [_SUMMARY_PREFIX.format(n=len(records)), f"Title: {title}", ""]
    for record in records:
        author = "unattributed"
        if record.agent_id:
            agent = agent_repository.get_by_agent_id(db, record.agent_id)
            if agent is not None:
                author = f"{agent.name} ({record.agent_id})"
        heading = record.title or f"Memory #{record.id}"
        lines.append(f"- [{record.id}] {heading} - by {author}: {_extractive_excerpt(record.content)}")
    lines.append("")
    lines.append("Source memory IDs: " + ", ".join(str(r.id) for r in records))
    return "\n".join(lines)


def get_consolidation(db: Session, consolidation_id: int) -> Consolidation | None:
    return db.get(Consolidation, consolidation_id)


def get_by_dedupe_key(db: Session, key: str) -> Consolidation | None:
    return db.scalar(select(Consolidation).where(Consolidation.dedupe_key == key))


def consolidation_to_dict(db: Session, item: Consolidation) -> dict:
    sources = []
    for memory_id in item.source_memory_ids or []:
        record = memory_repository.get_by_id(db, memory_id, include_deleted=True)
        if record is None:
            sources.append({"id": memory_id, "missing": True})
        else:
            summary = memory_service._retrieval_record(db, record) if memory_service._retrievable(record) else {"id": memory_id, "unavailable": True}
            summary["deleted"] = record.deleted_at is not None
            sources.append(summary)
    # Keep reviewed summaries as audit snapshots. Only display their excerpts
    # while the authorized provider content still matches the snapshot.
    verified = item.status != CONSOLIDATION_STALE and all(
        source.get("content_source") == "geniffy"
        and _content_hash(source["content"]) == (item.source_snapshot or {}).get(str(source["id"]), {}).get("content_hash")
        for source in sources
    )
    return {
        "id": item.id,
        "title": item.title,
        "summary": item.summary if verified else "[Derived summary unavailable until sources are verified.]",
        "retrieval_status": "available" if verified else "degraded",
        "status": item.status,
        "needs_review": bool(item.needs_review),
        "derived": True,
        "source_memory_ids": list(item.source_memory_ids or []),
        "actor_agent_id": item.actor_agent_id,
        "actor_kind": item.actor_kind,
        "actor_label": item.actor_label,
        "reviewed_by": item.reviewed_by,
        "reviewed_at": _epoch(item.reviewed_at),
        "review_reason": item.review_reason,
        "created_at": _epoch(item.created_at),
        "updated_at": _epoch(item.updated_at),
        "sources": sources,
    }


def create_consolidation(
    db: Session,
    source_memory_ids: list[int],
    title: str,
    *,
    actor_agent_id: str | None = None,
    actor_kind: str = "system",
    actor_label: str | None = None,
) -> tuple[Consolidation, bool]:
    """Create a candidate consolidation. Idempotent on (sources, title).

    Raises ValueError for fewer than two distinct sources, too many
    sources, or missing/deleted sources. Nothing is created on failure.
    """
    distinct = list(dict.fromkeys(int(i) for i in source_memory_ids))
    if len(distinct) < 2:
        raise ValueError("Consolidation requires at least two distinct source memories.")
    if len(distinct) > MAX_SOURCES:
        raise ValueError(f"Consolidation supports at most {MAX_SOURCES} source memories.")
    if not title or not title.strip():
        raise ValueError("Consolidation title is required.")
    key = dedupe_key_for(distinct, title)
    existing = get_by_dedupe_key(db, key)
    if existing is not None:
        return existing, False
    records = []
    for memory_id in distinct:
        record = memory_repository.get_by_id(db, memory_id, include_deleted=True)
        if record is None:
            raise ValueError(f"Source memory not found: {memory_id}")
        if record.deleted_at is not None:
            raise ValueError(f"Source memory is deleted: {memory_id}")
        records.append(record)
    item = Consolidation(
        title=title.strip(),
        summary=_build_summary(db, title.strip(), records),
        status=CONSOLIDATION_CANDIDATE,
        needs_review=True,
        source_memory_ids=distinct,
        source_snapshot=_snapshot_for(db, distinct),
        dedupe_key=key,
        actor_agent_id=actor_agent_id,
        actor_kind=actor_kind,
        actor_label=actor_label,
    )
    db.add(item)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        existing = get_by_dedupe_key(db, key)
        if existing is not None:
            return existing, False
        raise
    db.refresh(item)
    return item, True


def is_stale(db: Session, item: Consolidation) -> bool:
    snapshot = item.source_snapshot or {}
    for memory_id in item.source_memory_ids or []:
        snap = snapshot.get(str(memory_id)) or {}
        record = memory_repository.get_by_id(db, memory_id, include_deleted=True)
        if record is None:
            return True
        if record.deleted_at is not None:
            return True
        if record.lifecycle_status == LIFECYCLE_SUPERSEDED:
            return True
        if _content_hash(record.content) != snap.get("content_hash"):
            return True
    return False


def refresh_staleness(db: Session, item: Consolidation) -> Consolidation:
    if item.status in (CONSOLIDATION_CANDIDATE, CONSOLIDATION_PUBLISHED) and is_stale(db, item):
        item.status = CONSOLIDATION_STALE
        item.needs_review = True
        db.commit()
        db.refresh(item)
    return item


def mark_stale_for_memory(db: Session, memory_id: int) -> int:
    """Mark every live consolidation using this source as stale.
    Returns the number marked. Called on correction/deletion and
    (via review/supersession paths) when a source is superseded."""
    rows = list(
        db.scalars(
            select(Consolidation).where(
                Consolidation.status.in_([CONSOLIDATION_CANDIDATE, CONSOLIDATION_PUBLISHED])
            )
        ).all()
    )
    marked = 0
    for item in rows:
        if memory_id in (item.source_memory_ids or []) and is_stale(db, item):
            item.status = CONSOLIDATION_STALE
            item.needs_review = True
            marked += 1
    if marked:
        db.commit()
    return marked


def list_consolidations(
    db: Session,
    status: str | None = None,
    limit: int = 50,
    offset: int = 0,
    refresh: bool = True,
    visibility_filter=None,
) -> tuple[list[Consolidation], int]:
    query = select(Consolidation).order_by(Consolidation.created_at.desc(), Consolidation.id.desc())
    if status:
        query = query.where(Consolidation.status == status)
    rows = list(db.scalars(query).all())
    if visibility_filter is not None:
        rows = [row for row in rows if visibility_filter(row)]
    total = len(rows)
    if refresh:
        for item in rows:
            refresh_staleness(db, item)
        if status:
            rows = [r for r in rows if r.status == status]
            total = len(rows)
    return rows[offset : offset + limit], total


def review_consolidation(
    db: Session,
    consolidation_id: int,
    decision: str,
    reviewer: str,
    reason: str | None = None,
) -> Consolidation:
    """Administrator review: approve -> published, reject -> rejected.
    A stale consolidation can be re-published only after its summary no
    longer matches sources - approve on stale raises ValueError telling
    the reviewer to regenerate; reject is always allowed."""
    item = get_consolidation(db, consolidation_id)
    if item is None:
        raise ConsolidationNotFoundError(f"Consolidation {consolidation_id} not found")
    if decision not in ("approve", "reject"):
        raise ValueError(f"Unknown review decision: {decision}")
    # Terminal decisions are claim-once under concurrency (conditional
    # UPDATE): same decision repeats idempotently, conflicting terminal
    # decisions are rejected instead of flipping a published/rejected
    # consolidation.
    if item.reviewed_at is not None:
        _decided = {CONSOLIDATION_PUBLISHED: "approve", CONSOLIDATION_REJECTED: "reject"}
        if _decided.get(item.status) == decision:
            return item
        raise ValueError("Consolidation has already been reviewed; conflicting terminal decisions are not allowed.")
    if decision == "approve":
        if is_stale(db, item):
            raise ValueError(
                "Consolidation is stale (a source changed, was superseded, or was "
                "deleted); regenerate it before publishing."
            )
        item.status = CONSOLIDATION_PUBLISHED
        item.needs_review = False
    elif decision == "reject":
        item.status = CONSOLIDATION_REJECTED
        item.needs_review = False
    claimed = db.execute(
        update(Consolidation)
        .where(Consolidation.id == consolidation_id, Consolidation.reviewed_at.is_(None))
        .values(reviewed_by=reviewer, reviewed_at=utcnow(), review_reason=reason)
    )
    if claimed.rowcount != 1:
        db.rollback()
        fresh = get_consolidation(db, consolidation_id)
        _decided = {CONSOLIDATION_PUBLISHED: "approve", CONSOLIDATION_REJECTED: "reject"}
        if fresh is not None and _decided.get(fresh.status) == decision:
            return fresh
        raise ValueError("Consolidation has already been reviewed; conflicting terminal decisions are not allowed.")
    item.reviewed_by = reviewer
    item.reviewed_at = utcnow()
    item.review_reason = reason
    db.commit()
    db.refresh(item)
    return item


__all__ = [
    "ConsolidationNotFoundError",
    "consolidation_to_dict",
    "create_consolidation",
    "dedupe_key_for",
    "get_consolidation",
    "is_stale",
    "list_consolidations",
    "mark_stale_for_memory",
    "refresh_staleness",
    "review_consolidation",
]
