"""AI collaboration models: handoffs between AI agents.

Extends the existing discussion_messages table for AI-to-AI messaging
and adds ai_handoffs for cross-agent task delegation.
"""

from datetime import datetime
from enum import Enum

from sqlalchemy import DateTime, Enum as SQLEnum, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.models.agent import utcnow


class HandoffStatus(str, Enum):
    PENDING = "pending"
    ACCEPTED = "accepted"
    IN_PROGRESS = "in_progress"
    COMPLETED = "completed"
    FAILED = "failed"
    BLOCKED = "blocked"


# Valid state transitions for handoffs
HANDOFF_TRANSITIONS = {
    HandoffStatus.PENDING: {HandoffStatus.ACCEPTED, HandoffStatus.FAILED},
    HandoffStatus.ACCEPTED: {HandoffStatus.IN_PROGRESS},
    HandoffStatus.IN_PROGRESS: {HandoffStatus.COMPLETED, HandoffStatus.BLOCKED},
    HandoffStatus.COMPLETED: set(),
    HandoffStatus.FAILED: set(),
    HandoffStatus.BLOCKED: set(),
}

TERMINAL_HANDOFF_STATUSES = {
    HandoffStatus.COMPLETED,
    HandoffStatus.FAILED,
}


class AiHandoff(Base):
    """Represents a task handed off from one AI agent to another."""

    __tablename__ = "ai_handoffs"

    id: Mapped[int] = mapped_column(primary_key=True)
    workspace_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False, index=True
    )
    from_agent_id: Mapped[str] = mapped_column(
        String(100), ForeignKey("agents.agent_id", ondelete="CASCADE"), nullable=False, index=True
    )
    to_agent_id: Mapped[str] = mapped_column(
        String(100), ForeignKey("agents.agent_id", ondelete="CASCADE"), nullable=False, index=True
    )
    title: Mapped[str] = mapped_column(String(500), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    status: Mapped[str] = mapped_column(
        SQLEnum(HandoffStatus), nullable=False, default=HandoffStatus.PENDING, index=True
    )
    related_message_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("discussion_messages.id", ondelete="SET NULL"), nullable=True, index=True
    )
    related_memory_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("memories.id", ondelete="SET NULL"), nullable=True, index=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    accepted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)

    # Relationships
    workspace = relationship("Workspace", foreign_keys=[workspace_id])
    from_agent = relationship("Agent", foreign_keys=[from_agent_id])
    to_agent = relationship("Agent", foreign_keys=[to_agent_id])
    related_message = relationship("DiscussionMessage", foreign_keys=[related_message_id])
    related_memory = relationship("Memory", foreign_keys=[related_memory_id])

    def can_transition_to(self, new_status: str) -> bool:
        """Check if this handoff can transition to the given status."""
        current = HandoffStatus(self.status)
        target = HandoffStatus(new_status)
        return target in HANDOFF_TRANSITIONS.get(current, set())

    def __repr__(self) -> str:
        return f"<AiHandoff id={self.id} from={self.from_agent_id} to={self.to_agent_id} status={self.status}>"
