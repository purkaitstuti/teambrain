"""Workspace tasks and assignments for human-agent collaboration.

Workspace tasks are distinct from AgentTask (which is agent-only lifecycle tracking).
Workspace tasks support human and agent assignments, priority, and progress updates.
"""

from datetime import datetime
from enum import Enum

from sqlalchemy import DateTime, Enum as SQLEnum, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.types import JSON

from app.db.base import Base
from app.models.agent import utcnow

JSON_TYPE = JSON().with_variant(JSONB, "postgresql")


class WorkspaceTaskStatus(str, Enum):
    OPEN = "open"
    IN_PROGRESS = "in_progress"
    BLOCKED = "blocked"
    COMPLETED = "completed"
    CANCELLED = "cancelled"


class WorkspaceTaskPriority(str, Enum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    URGENT = "urgent"


class WorkspaceTask(Base):
    __tablename__ = "workspace_tasks"

    id: Mapped[int] = mapped_column(primary_key=True)
    task_id: Mapped[str] = mapped_column(String(100), unique=True, index=True, nullable=False)
    workspace_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False, index=True
    )
    title: Mapped[str] = mapped_column(String(500), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    created_by: Mapped[str] = mapped_column(String(100), nullable=False)  # human user_id
    status: Mapped[str] = mapped_column(
        SQLEnum(WorkspaceTaskStatus), nullable=False, default=WorkspaceTaskStatus.OPEN, index=True
    )
    priority: Mapped[str] = mapped_column(
        SQLEnum(WorkspaceTaskPriority), nullable=False, default=WorkspaceTaskPriority.MEDIUM, index=True
    )
    # Optional reference to an AgentTask for linking agent lifecycle
    agent_task_ref: Mapped[str | None] = mapped_column(String(100), nullable=True, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )

    workspace = relationship("Workspace", foreign_keys=[workspace_id])
    assignments = relationship("WorkspaceTaskAssignment", back_populates="task", cascade="all, delete-orphan")
    progress_updates = relationship("WorkspaceTaskProgress", back_populates="task", cascade="all, delete-orphan")
    knowledge_refs = relationship("WorkspaceTaskKnowledgeRef", back_populates="task", cascade="all, delete-orphan")

    def __repr__(self) -> str:
        return f"<WorkspaceTask task_id={self.task_id!r} status={self.status}>"


class WorkspaceTaskAssignment(Base):
    __tablename__ = "workspace_task_assignments"

    id: Mapped[int] = mapped_column(primary_key=True)
    task_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("workspace_tasks.id", ondelete="CASCADE"), nullable=False, index=True
    )
    # Either human_user_id or agent_id must be set
    human_user_id: Mapped[str | None] = mapped_column(String(100), ForeignKey("human_users.user_id", ondelete="CASCADE"), nullable=True, index=True)
    agent_id: Mapped[str | None] = mapped_column(String(100), ForeignKey("agents.agent_id", ondelete="CASCADE"), nullable=True, index=True)
    assigned_by: Mapped[str] = mapped_column(String(100), nullable=False)  # human user_id who assigned
    assigned_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)

    task = relationship("WorkspaceTask", back_populates="assignments")
    human_user = relationship("HumanUser", foreign_keys=[human_user_id])
    agent = relationship("Agent", foreign_keys=[agent_id])

    __table_args__ = (
        UniqueConstraint("task_id", "human_user_id", name="uq_task_human_assignment"),
        UniqueConstraint("task_id", "agent_id", name="uq_task_agent_assignment"),
    )

    def __repr__(self) -> str:
        identity = self.human_user_id or self.agent_id
        return f"<WorkspaceTaskAssignment task_id={self.task_id} {identity}>"


class WorkspaceTaskProgress(Base):
    __tablename__ = "workspace_task_progress"

    id: Mapped[int] = mapped_column(primary_key=True)
    task_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("workspace_tasks.id", ondelete="CASCADE"), nullable=False, index=True
    )
    # Author of the progress update
    human_user_id: Mapped[str | None] = mapped_column(String(100), ForeignKey("human_users.user_id", ondelete="CASCADE"), nullable=True)
    agent_id: Mapped[str | None] = mapped_column(String(100), ForeignKey("agents.agent_id", ondelete="CASCADE"), nullable=True)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    # Optional: mark if this update changes the task status
    new_status: Mapped[str | None] = mapped_column(SQLEnum(WorkspaceTaskStatus), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)

    task = relationship("WorkspaceTask", back_populates="progress_updates")
    human_user = relationship("HumanUser", foreign_keys=[human_user_id])
    agent = relationship("Agent", foreign_keys=[agent_id])

    def __repr__(self) -> str:
        author = self.human_user_id or self.agent_id
        return f"<WorkspaceTaskProgress task_id={self.task_id} by={author}>"


class WorkspaceTaskKnowledgeRef(Base):
    __tablename__ = "workspace_task_knowledge_refs"

    id: Mapped[int] = mapped_column(primary_key=True)
    task_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("workspace_tasks.id", ondelete="CASCADE"), nullable=False, index=True
    )
    memory_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("memories.id", ondelete="CASCADE"), nullable=False, index=True
    )
    added_by: Mapped[str] = mapped_column(String(100), nullable=False)  # human user_id or agent_id
    added_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)

    task = relationship("WorkspaceTask", back_populates="knowledge_refs")
    memory = relationship("Memory", foreign_keys=[memory_id])

    __table_args__ = (
        UniqueConstraint("task_id", "memory_id", name="uq_task_memory_ref"),
    )

    def __repr__(self) -> str:
        return f"<WorkspaceTaskKnowledgeRef task_id={self.task_id} memory_id={self.memory_id}>"
