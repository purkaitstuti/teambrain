"""Discussion messages for workspace collaboration.

Supports threaded discussions with human and agent participants.
"""

from datetime import datetime
from enum import Enum

from sqlalchemy import DateTime, Enum as SQLEnum, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.models.agent import utcnow


class DiscussionAuthorKind(str, Enum):
    HUMAN = "human"
    AGENT = "agent"


class MessageType(str, Enum):
    MESSAGE = "message"
    HANDOFF_REQUEST = "handoff_request"
    TASK_ASSIGNMENT = "task_assignment"
    REVIEW_REQUEST = "review_request"
    REVIEW_RESPONSE = "review_response"
    DECISION_PROPOSAL = "decision_proposal"
    DECISION_UPDATE = "decision_update"


class DeliveryStatus(str, Enum):
    SENT = "sent"
    DELIVERED = "delivered"
    READ = "read"


class DiscussionMessage(Base):
    __tablename__ = "discussion_messages"

    id: Mapped[int] = mapped_column(primary_key=True)
    workspace_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False, index=True
    )
    # Thread root (for replies); None for top-level messages
    thread_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("discussion_messages.id", ondelete="CASCADE"), nullable=True, index=True
    )
    # Author
    author_kind: Mapped[str] = mapped_column(SQLEnum(DiscussionAuthorKind), nullable=False)
    author_human_user_id: Mapped[str | None] = mapped_column(
        String(100), ForeignKey("human_users.user_id", ondelete="CASCADE"), nullable=True, index=True
    )
    author_agent_id: Mapped[str | None] = mapped_column(
        String(100), ForeignKey("agents.agent_id", ondelete="CASCADE"), nullable=True, index=True
    )
    # Recipient (for direct AI-to-AI or AI-to-human messages; None = broadcast to workspace)
    recipient_agent_id: Mapped[str | None] = mapped_column(
        String(100), ForeignKey("agents.agent_id", ondelete="CASCADE"), nullable=True, index=True
    )
    content: Mapped[str] = mapped_column(Text, nullable=False)
    # Message type for collaboration workflows
    message_type: Mapped[str | None] = mapped_column(String(50), nullable=True, index=True, default="message")
    # Delivery tracking
    delivery_status: Mapped[str | None] = mapped_column(String(50), nullable=True, index=True, default="sent")
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # Optional references
    referenced_memory_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("memories.id", ondelete="SET NULL"), nullable=True, index=True
    )
    referenced_task_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("workspace_tasks.id", ondelete="SET NULL"), nullable=True, index=True
    )
    # Edit tracking
    edited_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    edited_by: Mapped[str | None] = mapped_column(String(100), nullable=True)  # human_user_id or agent_id
    # Deleted flag (soft delete)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    deleted_by: Mapped[str | None] = mapped_column(String(100), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)

    # Relationships
    workspace = relationship("Workspace", foreign_keys=[workspace_id])
    thread = relationship("DiscussionMessage", remote_side=[id], backref="replies")
    author_human = relationship("HumanUser", foreign_keys=[author_human_user_id])
    author_agent = relationship("Agent", foreign_keys=[author_agent_id])
    recipient_agent = relationship("Agent", foreign_keys=[recipient_agent_id])
    referenced_memory = relationship("Memory", foreign_keys=[referenced_memory_id])
    referenced_task = relationship("WorkspaceTask", foreign_keys=[referenced_task_id])

    def __repr__(self) -> str:
        return f"<DiscussionMessage id={self.id} workspace_id={self.workspace_id} thread={self.thread_id}>"
