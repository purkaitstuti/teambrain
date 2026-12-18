"""Workspace and membership models for human-agent collaboration.

A workspace is a shared project environment where humans and AI agents
collaborate. Membership roles define permissions for each participant.
"""

from datetime import datetime
from enum import Enum

from sqlalchemy import Boolean, DateTime, Enum as SQLEnum, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.types import JSON

from app.db.base import Base
from app.models.agent import utcnow

JSON_TYPE = JSON().with_variant(JSONB, "postgresql")


class WorkspaceStatus(str, Enum):
    ACTIVE = "active"
    ARCHIVED = "archived"


class MembershipRole(str, Enum):
    OWNER = "owner"
    ADMIN = "admin"
    MEMBER = "member"
    VIEWER = "viewer"


class Workspace(Base):
    __tablename__ = "workspaces"

    id: Mapped[int] = mapped_column(primary_key=True)
    workspace_id: Mapped[str] = mapped_column(String(100), unique=True, index=True, nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    created_by: Mapped[str] = mapped_column(String(100), nullable=False)  # human user_id
    status: Mapped[str] = mapped_column(
        SQLEnum(WorkspaceStatus), nullable=False, default=WorkspaceStatus.ACTIVE, index=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )

    memberships = relationship("WorkspaceMembership", back_populates="workspace", cascade="all, delete-orphan")

    def __repr__(self) -> str:
        return f"<Workspace workspace_id={self.workspace_id!r} name={self.name!r}>"


class WorkspaceMembership(Base):
    __tablename__ = "workspace_memberships"

    id: Mapped[int] = mapped_column(primary_key=True)
    workspace_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False, index=True
    )
    # Either human_user_id or agent_id must be set (enforced by application logic)
    human_user_id: Mapped[str | None] = mapped_column(String(100), ForeignKey("human_users.user_id", ondelete="CASCADE"), nullable=True, index=True)
    agent_id: Mapped[str | None] = mapped_column(String(100), ForeignKey("agents.agent_id", ondelete="CASCADE"), nullable=True, index=True)
    role: Mapped[str] = mapped_column(SQLEnum(MembershipRole), nullable=False, default=MembershipRole.MEMBER, index=True)
    joined_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)

    workspace = relationship("Workspace", back_populates="memberships")
    human_user = relationship("HumanUser", foreign_keys=[human_user_id])
    agent = relationship("Agent", foreign_keys=[agent_id])

    __table_args__ = (
        UniqueConstraint("workspace_id", "human_user_id", name="uq_workspace_human"),
        UniqueConstraint("workspace_id", "agent_id", name="uq_workspace_agent"),
    )

    def __repr__(self) -> str:
        identity = self.human_user_id or self.agent_id
        return f"<WorkspaceMembership workspace_id={self.workspace_id} {identity} role={self.role}>"


class WorkspaceInvite(Base):
    __tablename__ = "workspace_invites"

    id: Mapped[int] = mapped_column(primary_key=True)
    invite_id: Mapped[str] = mapped_column(String(100), unique=True, index=True, nullable=False)
    workspace_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False, index=True
    )
    invited_human_user_id: Mapped[str] = mapped_column(
        String(100), ForeignKey("human_users.user_id", ondelete="CASCADE"), nullable=False, index=True
    )
    invited_by_user_id: Mapped[str] = mapped_column(
        String(100), ForeignKey("human_users.user_id", ondelete="CASCADE"), nullable=False
    )
    role: Mapped[str] = mapped_column(
        SQLEnum(MembershipRole), nullable=False, default=MembershipRole.MEMBER
    )
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="pending", index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    responded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    workspace = relationship("Workspace")
    invited_user = relationship("HumanUser", foreign_keys=[invited_human_user_id])
    invited_by = relationship("HumanUser", foreign_keys=[invited_by_user_id])

    def __repr__(self) -> str:
        return f"<WorkspaceInvite invite_id={self.invite_id!r} status={self.status!r}>"


# Permission matrix for workspace roles
#
# Owner:   Full control, manage members/admins, archive workspace
# Admin:   Manage members, manage settings, moderate, review knowledge
# Member:  Contribute knowledge, participate in discussions, create/join tasks, review when authorized
# Viewer:  Read permitted content only

PERMISSIONS = {
    MembershipRole.OWNER: {
        "workspace.delete",
        "workspace.archive",
        "workspace.settings",
        "members.invite",
        "members.remove",
        "members.change_role",
        "knowledge.create",
        "knowledge.read",
        "knowledge.update_own",
        "knowledge.delete_own",
        "knowledge.review",
        "tasks.create",
        "tasks.read",
        "tasks.assign",
        "tasks.update_own",
        "tasks.update_assigned",
        "discussions.post",
        "discussions.read",
        "discussions.reply",
        "discussions.edit_own",
        "discussions.delete_own",
        "reviews.approve",
        "reviews.reject",
        "reviews.resolve",
        "collaboration.read",
        "collaboration.write",
        "handoff.create",
        "handoff.complete",
    },
    MembershipRole.ADMIN: {
        "workspace.settings",
        "members.invite",
        "members.remove",
        "members.change_role",
        "knowledge.create",
        "knowledge.read",
        "knowledge.update_own",
        "knowledge.delete_own",
        "knowledge.review",
        "tasks.create",
        "tasks.read",
        "tasks.assign",
        "tasks.update_own",
        "tasks.update_assigned",
        "discussions.post",
        "discussions.read",
        "discussions.reply",
        "discussions.edit_own",
        "discussions.delete_own",
        "reviews.approve",
        "reviews.reject",
        "reviews.resolve",
        "collaboration.read",
        "collaboration.write",
        "handoff.create",
        "handoff.complete",
    },
    MembershipRole.MEMBER: {
        "knowledge.create",
        "knowledge.read",
        "knowledge.update_own",
        "knowledge.delete_own",
        "tasks.create",
        "tasks.read",
        "tasks.update_own",
        "tasks.update_assigned",
        "discussions.post",
        "discussions.read",
        "discussions.reply",
        "discussions.edit_own",
        "discussions.delete_own",
        "collaboration.read",
        "collaboration.write",
        "handoff.create",
        "handoff.complete",
    },
    MembershipRole.VIEWER: {
        "knowledge.read",
        "tasks.read",
        "discussions.read",
        "collaboration.read",
    },
}


# Collaboration permissions added to each role in PERMISSIONS above:
# - collaboration.read, collaboration.write, handoff.create, handoff.complete
# OWNER and ADMIN: all collaboration permissions
# MEMBER: read, write and handoff operations
# VIEWER: read-only


def has_permission(role: MembershipRole, permission: str) -> bool:
    return permission in PERMISSIONS.get(role, set())
