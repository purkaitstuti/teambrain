"""Consolidated knowledge collections (Task 6).

A consolidation is a *derived* summary over a set of original memories.
Originals are always preserved untouched (content, authors, timestamps,
correction history, task links); the consolidation merely groups and
summarizes them, records the exact source memory IDs and a snapshot of
each source's updated_at/content hash, and becomes ``stale`` when any
source changes, is superseded, or is deleted. Summaries start as
``candidate`` and require administrator approval before ``published`` —
they are never silently presented as established fact.
"""

from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.types import JSON

from app.db.base import Base
from app.models.agent import utcnow

JSON_TYPE = JSON().with_variant(JSONB, "postgresql")

CONSOLIDATION_CANDIDATE = "candidate"
CONSOLIDATION_PUBLISHED = "published"
CONSOLIDATION_REJECTED = "rejected"
CONSOLIDATION_STALE = "stale"


class Consolidation(Base):
    __tablename__ = "consolidations"

    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str] = mapped_column(String(500), nullable=False)
    summary: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default=CONSOLIDATION_CANDIDATE, index=True
    )
    needs_review: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    source_memory_ids: Mapped[list] = mapped_column(JSON_TYPE, nullable=False, default=list)
    source_snapshot: Mapped[dict] = mapped_column(JSON_TYPE, nullable=False, default=dict)
    dedupe_key: Mapped[str] = mapped_column(String(64), nullable=False, unique=True, index=True)
    actor_agent_id: Mapped[str | None] = mapped_column(
        String(100), ForeignKey("agents.agent_id"), nullable=True, index=True
    )
    actor_kind: Mapped[str] = mapped_column(String(20), nullable=False, default="system")
    actor_label: Mapped[str | None] = mapped_column(String(200), nullable=True)
    reviewed_by: Mapped[str | None] = mapped_column(String(200), nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    review_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )

    def __repr__(self) -> str:
        return f"<Consolidation id={self.id} status={self.status!r} sources={len(self.source_memory_ids or [])}>"
