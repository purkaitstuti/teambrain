"""AI collaboration run models.

Tracks autonomous AI-to-AI orchestration runs where TeamBrain coordinates
multiple providers (OpenAI, Anthropic) through a sequence of workflow stages
(planning, execution, review, memory saving, human approval) without requiring
a human to manually switch between AI conversations.
"""

from __future__ import annotations

from datetime import datetime
from enum import Enum

from sqlalchemy import Boolean, DateTime, Enum as SQLEnum, ForeignKey, Integer, String, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.types import JSON

from app.db.base import Base
from app.models.agent import utcnow

JSON_TYPE = JSON().with_variant(JSONB, "postgresql")


class CollaborationRunStatus(str, Enum):
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"
    PAUSED = "paused"


class CollaborationStage(str, Enum):
    PLANNING = "planning"
    EXECUTION = "execution"
    REVIEW = "review"
    MEMORY_SAVE = "memory_save"
    HUMAN_APPROVAL = "human_approval"
    COMPLETED = "completed"


TERMINAL_RUN_STATUSES = {
    CollaborationRunStatus.COMPLETED,
    CollaborationRunStatus.FAILED,
    CollaborationRunStatus.CANCELLED,
}


# Valid transitions: stage -> set of next stages
RUN_STAGE_TRANSITIONS = {
    CollaborationStage.PLANNING: {CollaborationStage.EXECUTION, CollaborationStage.HUMAN_APPROVAL},
    CollaborationStage.EXECUTION: {CollaborationStage.REVIEW, CollaborationStage.MEMORY_SAVE},
    CollaborationStage.REVIEW: {
        CollaborationStage.EXECUTION,
        CollaborationStage.MEMORY_SAVE,
        CollaborationStage.HUMAN_APPROVAL,
    },
    CollaborationStage.MEMORY_SAVE: {CollaborationStage.HUMAN_APPROVAL, CollaborationStage.COMPLETED},
    CollaborationStage.HUMAN_APPROVAL: {CollaborationStage.MEMORY_SAVE, CollaborationStage.COMPLETED},
    CollaborationStage.COMPLETED: set(),
}


class CollaborationRun(Base):
    """A single autonomous AI-to-AI collaboration run within a workspace."""

    __tablename__ = "collaboration_runs"

    id: Mapped[int] = mapped_column(primary_key=True)
    run_id: Mapped[str] = mapped_column(String(100), unique=True, index=True, nullable=False)
    workspace_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False, index=True
    )
    title: Mapped[str] = mapped_column(String(500), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default=CollaborationRunStatus.PENDING.value, index=True
    )
    stage: Mapped[str] = mapped_column(
        String(30), nullable=False, default=CollaborationStage.PLANNING.value, index=True
    )
    # Agent that initiated the run (human or agent principal recorded via created_by kind)
    created_by_agent_id: Mapped[str | None] = mapped_column(
        String(100), ForeignKey("agents.agent_id", ondelete="SET NULL"), nullable=True, index=True
    )
    # Whose turn it is in the current stage (agent_id or None for human gate)
    current_agent_id: Mapped[str | None] = mapped_column(
        String(100), ForeignKey("agents.agent_id", ondelete="SET NULL"), nullable=True, index=True
    )
    max_turns: Mapped[int] = mapped_column(Integer, nullable=False, default=6)
    current_turn: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    human_approval_required: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    human_approved: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    context_summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    result_summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    usage_summary: Mapped[dict] = mapped_column(JSON_TYPE, nullable=False, default=dict)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    result_memory_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("memories.id", ondelete="SET NULL"), nullable=True, index=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    workspace = relationship("Workspace", foreign_keys=[workspace_id])
    created_by_agent = relationship("Agent", foreign_keys=[created_by_agent_id])
    current_agent = relationship("Agent", foreign_keys=[current_agent_id])
    result_memory = relationship("Memory", foreign_keys=[result_memory_id])

    def can_transition_stage(self, new_stage: str) -> bool:
        current = CollaborationStage(self.stage)
        target = CollaborationStage(new_stage)
        return target in RUN_STAGE_TRANSITIONS.get(current, set())

    def is_terminal(self) -> bool:
        return CollaborationRunStatus(self.status) in TERMINAL_RUN_STATUSES

    def __repr__(self) -> str:
        return f"<CollaborationRun run_id={self.run_id!r} stage={self.stage!r} status={self.status!r}>"


class CollaborationRunAssignment(Base):
    """An individual agent task within a collaboration run."""

    __tablename__ = "collaboration_run_assignments"

    id: Mapped[int] = mapped_column(primary_key=True)
    run_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("collaboration_runs.id", ondelete="CASCADE"), nullable=False, index=True
    )
    agent_id: Mapped[str] = mapped_column(
        String(100), ForeignKey("agents.agent_id", ondelete="CASCADE"), nullable=False, index=True
    )
    provider_name: Mapped[str] = mapped_column(String(50), nullable=False, index=True)
    task_prompt: Mapped[str] = mapped_column(Text, nullable=False)
    system_prompt: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="pending", index=True
    )
    result_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    finish_reason: Mapped[str | None] = mapped_column(String(50), nullable=True)
    usage: Mapped[dict] = mapped_column(JSON_TYPE, nullable=False, default=dict)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    turn_number: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    run = relationship("CollaborationRun", foreign_keys=[run_id])
    agent = relationship("Agent", foreign_keys=[agent_id])

    def __repr__(self) -> str:
        return f"<CollaborationRunAssignment id={self.id} run_id={self.run_id} agent={self.agent_id} status={self.status!r}>"
