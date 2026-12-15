from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.types import JSON

from app.db.base import Base
from app.models.agent import utcnow

JSON_TYPE = JSON().with_variant(JSONB, "postgresql")

SYNC_PENDING = "pending"
SYNC_SYNCED = "synced"
SYNC_FAILED = "failed"


class Memory(Base):
    __tablename__ = "memories"

    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str | None] = mapped_column(Text, nullable=True)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    kind: Mapped[str | None] = mapped_column(String(50), nullable=True, index=True)
    agent_id: Mapped[str | None] = mapped_column(
        String(100), ForeignKey("agents.agent_id"), nullable=True, index=True
    )
    geniffy_id: Mapped[int | None] = mapped_column(Integer, nullable=True, unique=True, index=True)
    geniffy_source_id: Mapped[str | None] = mapped_column(String(255), nullable=True, index=True)
    extra_metadata: Mapped[dict] = mapped_column("metadata", JSON_TYPE, nullable=False, default=dict)
    sync_status: Mapped[str] = mapped_column(
        String(20), nullable=False, default=SYNC_PENDING, index=True
    )
    sync_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    sync_attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    last_sync_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )

    agent = relationship("Agent", back_populates="memories", foreign_keys=[agent_id])
    history = relationship(
        "MemoryHistory",
        back_populates="memory",
        cascade="all, delete-orphan",
        order_by="MemoryHistory.created_at",
    )
    integration_records = relationship(
        "IntegrationRecord", back_populates="memory", cascade="all, delete-orphan"
    )

    def __repr__(self) -> str:
        return f"<Memory id={self.id} sync_status={self.sync_status!r}>"
