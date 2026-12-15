from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.types import JSON

from app.db.base import Base
from app.models.agent import utcnow

JSON_TYPE = JSON().with_variant(JSONB, "postgresql")

TASK_STARTED = "started"
TASK_IN_PROGRESS = "in_progress"
TASK_COMPLETED = "completed"
TASK_FAILED = "failed"
TASK_CANCELLED = "cancelled"
TERMINAL_STATUSES = {TASK_COMPLETED, TASK_FAILED, TASK_CANCELLED}


class AgentTask(Base):
    """A lightweight record of one agent's unit of work.

    Exists to give automatic knowledge capture a reliable context
    (owner, lifecycle status, capture policy). It is not a project
    management system: progress/completion reports supplied through the
    integration API are processed into shared memories, and only
    sanitized capture results are retained here - never raw reports
    (which could carry secrets an agent accidentally submitted).
    """

    __tablename__ = "agent_tasks"

    id: Mapped[int] = mapped_column(primary_key=True)
    task_ref: Mapped[str] = mapped_column(String(100), unique=True, index=True, nullable=False)
    agent_id: Mapped[str] = mapped_column(
        String(100), ForeignKey("agents.agent_id"), nullable=False, index=True
    )
    title: Mapped[str] = mapped_column(String(500), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    project: Mapped[str | None] = mapped_column(String(200), nullable=True, index=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default=TASK_STARTED, index=True)
    extra_metadata: Mapped[dict] = mapped_column("metadata", JSON_TYPE, nullable=False, default=dict)
    capture_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    checkpoint_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    captured_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    duplicate_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    failed_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    skipped_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    capture_results: Mapped[list | None] = mapped_column(JSON_TYPE, nullable=True)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )

    agent = relationship("Agent", foreign_keys=[agent_id])

    def __repr__(self) -> str:
        return f"<AgentTask task_ref={self.task_ref!r} status={self.status!r}>"
