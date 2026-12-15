"""Notification and activity models for workspace collaboration."""

from datetime import datetime
from enum import Enum

from sqlalchemy import DateTime, Enum as SQLEnum, ForeignKey, Integer, String, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.types import JSON

from app.db.base import Base
from app.models.agent import utcnow

JSON_TYPE = JSON().with_variant(JSONB, "postgresql")


class NotificationType(str, Enum):
    MEMORY_CREATED = "memory_created"
    MESSAGE_POSTED = "message_posted"
    TASK_CREATED = "task_created"
    TASK_ASSIGNED = "task_assigned"
    TASK_COMPLETED = "task_completed"
    TASK_STATUS_CHANGED = "task_status_changed"
    REVIEW_REQUESTED = "review_requested"
    REVIEW_APPROVED = "review_approved"
    REVIEW_REJECTED = "review_rejected"
    CONFLICT_DETECTED = "conflict_detected"
    DECISION_RECORDED = "decision_recorded"


class Notification(Base):
    __tablename__ = "notifications"

    id: Mapped[int] = mapped_column(primary_key=True)
    workspace_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False, index=True
    )
    # Recipient
    human_user_id: Mapped[str | None] = mapped_column(
        String(100), ForeignKey("human_users.user_id", ondelete="CASCADE"), nullable=True, index=True
    )
    agent_id: Mapped[str | None] = mapped_column(
        String(100), ForeignKey("agents.agent_id", ondelete="CASCADE"), nullable=True, index=True
    )
    # Event
    type: Mapped[str] = mapped_column(SQLEnum(NotificationType), nullable=False, index=True)
    # Actor (who performed the action)
    actor_human_user_id: Mapped[str | None] = mapped_column(String(100), nullable=True)
    actor_agent_id: Mapped[str | None] = mapped_column(String(100), nullable=True)
    # Related entities
    related_memory_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    related_task_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    related_message_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    related_review_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    # Content
    title: Mapped[str] = mapped_column(String(500), nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    # Deduplication key (prevents duplicate notifications for same event)
    dedupe_key: Mapped[str] = mapped_column(String(200), nullable=False, index=True)
    # Read status
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # Metadata
    extra_data: Mapped[dict] = mapped_column("metadata", JSON_TYPE, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)

    def __repr__(self) -> str:
        return f"<Notification id={self.id} type={self.type} workspace={self.workspace_id}>"


class ActivityEvent(Base):
    __tablename__ = "activity_events"

    id: Mapped[int] = mapped_column(primary_key=True)
    workspace_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False, index=True
    )
    type: Mapped[str] = mapped_column(String(50), nullable=False, index=True)
    # Actor
    actor_kind: Mapped[str] = mapped_column(String(20), nullable=False)  # "human" | "agent" | "system"
    actor_human_user_id: Mapped[str | None] = mapped_column(String(100), nullable=True)
    actor_agent_id: Mapped[str | None] = mapped_column(String(100), nullable=True)
    # Description
    title: Mapped[str] = mapped_column(String(500), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=True)
    # Related entities
    related_memory_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    related_task_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    related_message_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    related_review_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    # Metadata
    extra_data: Mapped[dict] = mapped_column("metadata", JSON_TYPE, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)

    def __repr__(self) -> str:
        return f"<ActivityEvent id={self.id} type={self.type} workspace={self.workspace_id}>"
