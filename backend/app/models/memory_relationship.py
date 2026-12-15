"""Typed relationships between memories (Task 6).

A relationship records provenance (creating actor), evidence (why the
system or an agent believes the two memories are linked), and review
status. Semantic similarity alone never proves equivalence: suspected
links are stored as ``candidate`` until confirmed (by deterministic
high-confidence metrics, explicit agent declaration, or administrator
review). Original memories are never modified by relationship creation
except lifecycle labelling (current/superseded/conflicted/...).
"""

from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.types import JSON

from app.db.base import Base
from app.models.agent import utcnow

JSON_TYPE = JSON().with_variant(JSONB, "postgresql")

REL_DUPLICATE_OF = "duplicate_of"
REL_RELATED_TO = "related_to"
REL_CONTRADICTS = "contradicts"
REL_SUPERSEDES = "supersedes"
REL_UPDATES = "updates"
REL_DERIVED_FROM = "derived_from"
REL_RESOLVES = "resolves"
REL_DEPENDS_ON = "depends_on"

RELATIONSHIP_TYPES = {
    REL_DUPLICATE_OF,
    REL_RELATED_TO,
    REL_CONTRADICTS,
    REL_SUPERSEDES,
    REL_UPDATES,
    REL_DERIVED_FROM,
    REL_RESOLVES,
    REL_DEPENDS_ON,
}

# Symmetric types are stored once with canonical (min, max) ordering.
SYMMETRIC_TYPES = {REL_RELATED_TO, REL_CONTRADICTS}

STATUS_CANDIDATE = "candidate"
STATUS_CONFIRMED = "confirmed"
STATUS_REJECTED = "rejected"
STATUS_RESOLVED = "resolved"

REVIEW_PENDING = "pending"
REVIEW_NOT_REQUIRED = "not_required"
REVIEW_APPROVED = "approved"
REVIEW_REJECTED = "rejected"
REVIEW_RESOLVED = "resolved"


class MemoryRelationship(Base):
    __tablename__ = "memory_relationships"
    __table_args__ = (
        UniqueConstraint(
            "source_memory_id", "target_memory_id", "relationship_type", name="uq_memory_relationship"
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    source_memory_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("memories.id"), nullable=False, index=True
    )
    target_memory_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("memories.id"), nullable=False, index=True
    )
    relationship_type: Mapped[str] = mapped_column(String(30), nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default=STATUS_CANDIDATE, index=True)
    review_status: Mapped[str] = mapped_column(
        String(20), nullable=False, default=REVIEW_PENDING, index=True
    )
    needs_review: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    actor_agent_id: Mapped[str | None] = mapped_column(
        String(100), ForeignKey("agents.agent_id"), nullable=True, index=True
    )
    actor_kind: Mapped[str] = mapped_column(String(20), nullable=False, default="system")  # agent|admin|system
    actor_label: Mapped[str | None] = mapped_column(String(200), nullable=True)
    explanation: Mapped[str] = mapped_column(Text, nullable=False, default="")
    evidence: Mapped[dict] = mapped_column(JSON_TYPE, nullable=False, default=dict)
    reviewed_by: Mapped[str | None] = mapped_column(String(200), nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    review_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )

    source_memory = relationship("Memory", foreign_keys=[source_memory_id])
    target_memory = relationship("Memory", foreign_keys=[target_memory_id])

    def __repr__(self) -> str:
        return (
            f"<MemoryRelationship {self.source_memory_id} {self.relationship_type} "
            f"{self.target_memory_id} {self.status}>"
        )
