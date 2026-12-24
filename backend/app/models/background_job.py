"""Database-backed background jobs and idempotency records (Task 8).

Jobs are persisted before execution so pending work survives a backend
restart. A job is claimed by exactly one worker via a lease
(``claimed_by``/``lease_expires_at``); failed attempts are retried with
bounded exponential backoff + jitter up to ``max_attempts`` and then left
in ``failed`` for administrator inspection/retry.

Idempotency records store the first response for a client-supplied
Idempotency-Key scoped to (scope, actor), so a retried request returns
the original result instead of creating duplicates; reusing the key
with a different payload is a conflict.
"""

from datetime import datetime

from sqlalchemy import DateTime, Integer, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.types import JSON

from app.db.base import Base
from app.models.agent import utcnow

JSON_TYPE = JSON().with_variant(JSONB, "postgresql")

JOB_PENDING = "pending"
JOB_RUNNING = "running"
JOB_COMPLETED = "completed"
JOB_FAILED = "failed"
JOB_STATUSES = (JOB_PENDING, JOB_RUNNING, JOB_COMPLETED, JOB_FAILED)

JOB_GENIFFY_SYNC = "geniffy_sync"
JOB_GENIFFY_DELETE = "geniffy_delete"
JOB_GENIFFY_CORRECT = "geniffy_correct"


class BackgroundJob(Base):
    __tablename__ = "background_jobs"

    id: Mapped[int] = mapped_column(primary_key=True)
    job_type: Mapped[str] = mapped_column(String(50), nullable=False, index=True)
    # Optional deduplication key (e.g. "geniffy_sync:memory:42"). Unique
    # when present: enqueueing again returns/resets the existing job
    # instead of creating a second worker for the same work.
    dedupe_key: Mapped[str | None] = mapped_column(
        String(200), nullable=True, unique=True, index=True
    )
    payload: Mapped[dict] = mapped_column(JSON_TYPE, nullable=False, default=dict)
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default=JOB_PENDING, index=True
    )
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    max_attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=5)
    available_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, index=True
    )
    claimed_by: Mapped[str | None] = mapped_column(String(100), nullable=True)
    claimed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    lease_expires_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True, index=True
    )
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    result: Mapped[dict | None] = mapped_column(JSON_TYPE, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    def __repr__(self) -> str:
        return f"<BackgroundJob id={self.id} type={self.job_type!r} status={self.status!r} attempts={self.attempts}>"


class IdempotencyKey(Base):
    __tablename__ = "idempotency_keys"
    __table_args__ = (
        UniqueConstraint("scope", "key", "actor_id", name="uq_idempotency_scope_key_actor"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    scope: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    key: Mapped[str] = mapped_column(String(200), nullable=False)
    actor_id: Mapped[str] = mapped_column(String(200), nullable=False, default="", index=True)
    request_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    response_status: Mapped[int] = mapped_column(Integer, nullable=False)
    response_body: Mapped[dict] = mapped_column(JSON_TYPE, nullable=False, default=dict)
    resource_id: Mapped[str | None] = mapped_column(String(200), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, index=True
    )

    def __repr__(self) -> str:
        return f"<IdempotencyKey scope={self.scope!r} key={self.key!r} actor={self.actor_id!r}>"
