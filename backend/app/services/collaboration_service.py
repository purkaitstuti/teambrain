"""Collaboration service layer for AI-to-AI communication and handoffs.

Provides reusable operations for:
- Listing accessible projects/workspaces
- Reading and sending collaboration messages
- Creating and completing AI task handoffs
- Saving selected project memories
- Recording human-approved decisions

All functions enforce workspace membership and role-based permissions.
Sender identity always comes from the authenticated Principal.
"""

from __future__ import annotations

from typing import Any
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.database import get_db  # noqa: F401  (kept for reference; endpoints use Depends)
from app.models.agent import Agent, utcnow
from app.models.collaboration import AiHandoff, HandoffStatus, HANDOFF_TRANSITIONS, TERMINAL_HANDOFF_STATUSES
from app.models.discussion import DiscussionAuthorKind, DeliveryStatus, MessageType, DiscussionMessage
from app.models.memory import Memory
from app.models.workspace import (
    MembershipRole,
    Workspace,
    WorkspaceMembership,
    has_permission,
)
from app.models.workspace_task import WorkspaceTask
from app.repositories import agent_repository
from app.security import Principal, effective_agent_id
from app.services import notification_service
from app.services.memory_service import create_memory
from app.services.workspace_service import (
    WorkspaceNotFoundError,
    WorkspacePermissionError,
    get_accessible_workspace_ids,
    get_membership,
    get_workspace,
    get_workspace_members,
    require_workspace_access,
)


class CollaborationError(Exception):
    """Raised when a collaboration operation fails due to business logic."""


class CollaborationNotFoundError(LookupError):
    """Raised when a collaboration resource is not found."""


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

def _require_agent_principal(principal: Principal) -> str:
    """Return the authenticated agent's agent_id, raising if not an agent."""
    if not principal.is_agent:
        raise CollaborationError("Agent authentication required.")
    return principal.agent_id


def _resolve_recipient_agent(
    db: Session, recipient_agent_id: str | None, workspace_id: int, actor_agent_id: str
) -> str | None:
    """Validate and return a recipient agent_id for a direct message.

    Returns None for broadcast messages (no specific recipient).
    """
    if not recipient_agent_id:
        return None
    agent = agent_repository.get_by_agent_id(db, recipient_agent_id)
    if agent is None or not agent.active:
        raise CollaborationError("Recipient agent not found or inactive.")
    # Recipient must be a member of the same workspace
    membership = get_membership(db, workspace_id, agent_id=recipient_agent_id)
    if membership is None:
        raise CollaborationError("Recipient agent is not a member of this workspace.")
    if recipient_agent_id == actor_agent_id:
        raise CollaborationError("Cannot send a message to yourself.")
    return recipient_agent_id


def _message_to_dict(message: DiscussionMessage, db: Session) -> dict:
    """Serialize a discussion message for collaboration API responses."""
    author = {}
    if message.author_kind == DiscussionAuthorKind.HUMAN and message.author_human_user_id:
        from app.models.human_user import HumanUser

        user = db.scalar(
            select(HumanUser).where(HumanUser.user_id == message.author_human_user_id)
        )
        if user:
            author = {"kind": "human", "user_id": user.user_id, "name": user.name, "email": user.email}
    elif message.author_kind == DiscussionAuthorKind.AGENT and message.author_agent_id:
        agent = agent_repository.get_by_agent_id(db, message.author_agent_id)
        if agent:
            author = {"kind": "agent", "agent_id": agent.agent_id, "name": agent.name, "type": agent.type}

    recipient = None
    if message.recipient_agent_id:
        agent = agent_repository.get_by_agent_id(db, message.recipient_agent_id)
        if agent:
            recipient = {"kind": "agent", "agent_id": agent.agent_id, "name": agent.name, "type": agent.type}

    return {
        "id": message.id,
        "workspace_id": message.workspace_id,
        "thread_id": message.thread_id,
        "content": message.content,
        "message_type": message.message_type,
        "delivery_status": message.delivery_status,
        "read_at": message.read_at.timestamp() if message.read_at else None,
        "author": author,
        "recipient": recipient,
        "referenced_memory_id": message.referenced_memory_id,
        "referenced_task_id": message.referenced_task_id,
        "edited_at": message.edited_at.timestamp() if message.edited_at else None,
        "deleted_at": message.deleted_at.timestamp() if message.deleted_at else None,
        "created_at": message.created_at.timestamp() if message.created_at else None,
    }


def _handoff_to_dict(handoff: AiHandoff, db: Session) -> dict:
    """Serialize an AI handoff for API responses."""
    from_agent = agent_repository.get_by_agent_id(db, handoff.from_agent_id)
    to_agent = agent_repository.get_by_agent_id(db, handoff.to_agent_id)
    return {
        "id": handoff.id,
        "workspace_id": handoff.workspace_id,
        "from_agent_id": handoff.from_agent_id,
        "from_agent_name": from_agent.name if from_agent else None,
        "from_agent_platform": from_agent.type if from_agent else None,
        "to_agent_id": handoff.to_agent_id,
        "to_agent_name": to_agent.name if to_agent else None,
        "to_agent_platform": to_agent.type if to_agent else None,
        "title": handoff.title,
        "description": handoff.description,
        "status": handoff.status,
        "related_message_id": handoff.related_message_id,
        "related_memory_id": handoff.related_memory_id,
        "created_at": handoff.created_at.timestamp() if handoff.created_at else None,
        "accepted_at": handoff.accepted_at.timestamp() if handoff.accepted_at else None,
        "completed_at": handoff.completed_at.timestamp() if handoff.completed_at else None,
        "notes": handoff.notes,
    }


# ---------------------------------------------------------------------------
# Project listing
# ---------------------------------------------------------------------------

def list_accessible_projects(
    db: Session,
    principal: Principal,
    *,
    permission: str | None = "collaboration.read",
) -> list[dict[str, Any]]:
    """List workspaces the caller can access, optionally filtered by permission.

    For agents, identity is derived from the authenticated Principal.
    For humans, identity is derived from the authenticated Principal.
    """
    if principal.is_agent:
        workspace_ids = get_accessible_workspace_ids(
            db, agent_id=principal.agent_id, permission=permission
        )
    elif principal.is_human:
        workspace_ids = get_accessible_workspace_ids(
            db, human_user_id=principal.human_user_id, permission=permission
        )
    elif principal.can_administer:
        # Admin can see all active workspaces
        active = list(
            db.scalars(select(Workspace.id).where(Workspace.status == MembershipRole.OWNER))
        )
        # Admin: just return all active workspaces they can see via memberships
        workspace_ids = list(
            db.scalars(select(Workspace.id).where(Workspace.status == "active"))
        )
    else:
        return []

    results = []
    for ws_id in workspace_ids:
        ws = get_workspace(db, ws_id)
        if ws is None:
            continue
        membership = get_membership(
            db,
            ws_id,
            human_user_id=principal.human_user_id if principal.is_human else None,
            agent_id=principal.agent_id if principal.is_agent else None,
        )
        results.append(
            {
                "id": ws.id,
                "workspace_id": ws.workspace_id,
                "name": ws.name,
                "description": ws.description,
                "status": ws.status,
                "role": membership.role if membership else None,
                "created_at": ws.created_at.timestamp() if ws.created_at else None,
                "updated_at": ws.updated_at.timestamp() if ws.updated_at else None,
            }
        )
    return results


# ---------------------------------------------------------------------------
# Project context
# ---------------------------------------------------------------------------

def get_project_context(
    db: Session,
    workspace_id: int,
    principal: Principal,
) -> dict[str, Any]:
    """Get collaboration context for a workspace: members, recent messages, open handoffs."""
    workspace = get_workspace(db, workspace_id)
    if workspace is None:
        raise CollaborationNotFoundError("Workspace not found.")

    # Verify access
    if principal.is_agent:
        membership = require_workspace_access(
            db, workspace_id, agent_id=principal.agent_id, permission="collaboration.read"
        )
    elif principal.is_human:
        membership = require_workspace_access(
            db, workspace_id, human_user_id=principal.human_user_id, permission="collaboration.read"
        )
    elif principal.can_administer:
        membership = require_workspace_access(db, workspace_id, permission="collaboration.read")
    else:
        raise CollaborationError("Authentication required.")

    # Members
    members = get_workspace_members(db, workspace_id)
    member_list = []
    for m in members:
        identity = {}
        if m.human_user_id:
            from app.models.human_user import HumanUser

            user = db.scalar(select(HumanUser).where(HumanUser.user_id == m.human_user_id))
            if user:
                identity = {"kind": "human", "user_id": user.user_id, "name": user.name, "email": user.email}
        elif m.agent_id:
            agent = agent_repository.get_by_agent_id(db, m.agent_id)
            if agent:
                identity = {
                    "kind": "agent",
                    "agent_id": agent.agent_id,
                    "name": agent.name,
                    "type": agent.type,
                    "platform": agent.platform,
                }
        member_list.append(
            {
                "id": m.id,
                "workspace_id": m.workspace_id,
                "role": m.role,
                "joined_at": m.joined_at.timestamp() if m.joined_at else None,
                "identity": identity,
            }
        )

    # Recent messages (top-level, last 20)
    recent_messages = list(
        db.scalars(
            select(DiscussionMessage)
            .where(
                DiscussionMessage.workspace_id == workspace_id,
                DiscussionMessage.deleted_at.is_(None),
                DiscussionMessage.thread_id.is_(None),
            )
            .order_by(DiscussionMessage.created_at.desc())
            .limit(20)
        ).all()
    )

    # Open handoffs
    open_handoffs = list(
        db.scalars(
            select(AiHandoff)
            .where(
                AiHandoff.workspace_id == workspace_id,
                AiHandoff.status.notin_(TERMINAL_HANDOFF_STATUSES),
            )
            .order_by(AiHandoff.created_at.desc())
            .limit(20)
        ).all()
    )

    return {
        "workspace": {
            "id": workspace.id,
            "workspace_id": workspace.workspace_id,
            "name": workspace.name,
            "description": workspace.description,
            "status": workspace.status,
        },
        "user_role": membership.role,
        "members": member_list,
        "recent_messages": [_message_to_dict(m, db) for m in recent_messages],
        "open_handoffs": [_handoff_to_dict(h, db) for h in open_handoffs],
    }


# ---------------------------------------------------------------------------
# Messages
# ---------------------------------------------------------------------------

def read_project_messages(
    db: Session,
    workspace_id: int,
    principal: Principal,
    *,
    thread_id: int | None = None,
    limit: int = 50,
    offset: int = 0,
    recipient_agent_id: str | None = None,
) -> dict[str, Any]:
    """Read collaboration messages in a workspace.

    Agents can only read messages in workspaces where they are members.
    Human users follow the same rule.
    """
    if principal.is_agent:
        membership = require_workspace_access(
            db, workspace_id, agent_id=principal.agent_id, permission="collaboration.read"
        )
    elif principal.is_human:
        membership = require_workspace_access(
            db, workspace_id, human_user_id=principal.human_user_id, permission="collaboration.read"
        )
    else:
        raise CollaborationError("Authentication required.")

    query = select(DiscussionMessage).where(
        DiscussionMessage.workspace_id == workspace_id,
        DiscussionMessage.deleted_at.is_(None),
    )
    if thread_id is not None:
        query = query.where(DiscussionMessage.thread_id == thread_id)
    else:
        query = query.where(DiscussionMessage.thread_id.is_(None))

    # Filter by recipient if specified (direct messages)
    if recipient_agent_id is not None:
        query = query.where(
            (DiscussionMessage.recipient_agent_id == recipient_agent_id)
            | (DiscussionMessage.recipient_agent_id.is_(None))
        )

    count_query = select(__import__("sqlalchemy").func.count()).select_from(
        select(DiscussionMessage.id).where(
            DiscussionMessage.workspace_id == workspace_id,
            DiscussionMessage.deleted_at.is_(None),
        ).subquery()
    )
    total = db.scalar(count_query) or 0

    query = query.order_by(DiscussionMessage.created_at.desc()).offset(offset).limit(limit)
    messages = list(db.scalars(query).all())

    return {
        "messages": [_message_to_dict(m, db) for m in messages],
        "total": total,
        "limit": limit,
        "offset": offset,
        "workspace_id": workspace_id,
    }


def send_project_message(
    db: Session,
    principal: Principal,
    workspace_id: int,
    content: str,
    *,
    thread_id: int | None = None,
    recipient_agent_id: str | None = None,
    message_type: str = "message",
    referenced_memory_id: int | None = None,
    referenced_task_id: int | None = None,
    idempotency_key: str | None = None,
) -> dict[str, Any]:
    """Send a collaboration message from the authenticated sender.

    Sender identity always comes from the authenticated Principal.
    Never trusts a client-supplied sender identity.
    """
    workspace = get_workspace(db, workspace_id)
    if workspace is None:
        raise CollaborationNotFoundError("Workspace not found.")

    # Determine sender identity and permission
    if principal.is_agent:
        sender_agent_id = _require_agent_principal(principal)
        # Verify the agent is a member of this workspace
        membership = require_workspace_access(
            db, workspace_id, agent_id=sender_agent_id, permission="collaboration.write"
        )
        author_kind = DiscussionAuthorKind.AGENT
        author_human_user_id = None
        author_agent_id = sender_agent_id
        actor_kind = "agent"
        actor_id = sender_agent_id
    elif principal.is_human:
        membership = require_workspace_access(
            db, workspace_id, human_user_id=principal.human_user_id, permission="collaboration.write"
        )
        author_kind = DiscussionAuthorKind.HUMAN
        author_human_user_id = principal.human_user_id
        author_agent_id = None
        actor_kind = "human"
        actor_id = principal.human_user_id
    else:
        raise CollaborationError("Authentication required.")

    # Validate recipient
    resolved_recipient = _resolve_recipient_agent(
        db, recipient_agent_id, workspace_id, author_agent_id or ""
    )

    # Validate message_type
    try:
        MessageType(message_type)
    except ValueError:
        raise CollaborationError(f"Invalid message_type: {message_type}")

    # Verify thread exists if specified
    if thread_id is not None:
        parent = db.get(DiscussionMessage, thread_id)
        if parent is None or parent.workspace_id != workspace_id or parent.deleted_at is not None:
            raise CollaborationNotFoundError("Parent message not found.")

    # Verify referenced memory is in the same workspace
    if referenced_memory_id is not None:
        memory = db.get(Memory, referenced_memory_id)
        if memory is None or memory.deleted_at is not None:
            raise CollaborationNotFoundError("Referenced memory not found.")
        if memory.workspace_id is not None and memory.workspace_id != workspace_id:
            raise CollaborationError("Memory belongs to a different workspace.")

    # Verify referenced task is in the same workspace
    if referenced_task_id is not None:
        task = db.get(WorkspaceTask, referenced_task_id)
        if task is None:
            raise CollaborationNotFoundError("Referenced task not found.")
        if task.workspace_id != workspace_id:
            raise CollaborationError("Task belongs to a different workspace.")

    message = DiscussionMessage(
        workspace_id=workspace_id,
        thread_id=thread_id,
        author_kind=author_kind,
        author_human_user_id=author_human_user_id,
        author_agent_id=author_agent_id,
        recipient_agent_id=resolved_recipient,
        content=content,
        message_type=message_type,
        delivery_status=DeliveryStatus.SENT,
        referenced_memory_id=referenced_memory_id,
        referenced_task_id=referenced_task_id,
    )
    db.add(message)
    db.commit()
    db.refresh(message)

    # Mark as delivered for broadcast messages (no specific recipient)
    if resolved_recipient is None:
        message.delivery_status = DeliveryStatus.DELIVERED
        db.commit()
        db.refresh(message)

    # Emit activity event
    try:
        notification_service.emit_activity(
            db,
            workspace_id=workspace_id,
            event_type="message_posted",
            actor_id=actor_id,
            actor_kind=actor_kind,
            title="Collaboration message sent",
            description=content[:200],
            related_message_id=message.id,
            extra_data={
                "message_id": message.id,
                "thread_id": message.thread_id,
                "message_type": message_type,
                "recipient_agent_id": resolved_recipient,
            },
        )
    except Exception:
        pass

    return _message_to_dict(message, db)


def mark_message_read(
    db: Session,
    message_id: int,
    principal: Principal,
    workspace_id: int,
) -> dict[str, Any]:
    """Mark a message as read by the authenticated recipient."""
    message = db.get(DiscussionMessage, message_id)
    if message is None or message.workspace_id != workspace_id or message.deleted_at is not None:
        raise CollaborationNotFoundError("Message not found.")

    if principal.is_agent:
        require_workspace_access(
            db, workspace_id, agent_id=principal.agent_id, permission="collaboration.read"
        )
    elif principal.is_human:
        require_workspace_access(
            db, workspace_id, human_user_id=principal.human_user_id, permission="collaboration.read"
        )
    else:
        raise CollaborationError("Authentication required.")

    # Only the intended recipient can mark as read
    if message.recipient_agent_id is not None:
        if not principal.is_agent or message.recipient_agent_id != principal.agent_id:
            raise CollaborationError("Only the intended recipient can mark this message as read.")

    message.delivery_status = DeliveryStatus.READ
    message.read_at = utcnow()
    db.commit()
    db.refresh(message)
    return _message_to_dict(message, db)


# ---------------------------------------------------------------------------
# Handoffs
# ---------------------------------------------------------------------------

def create_ai_handoff(
    db: Session,
    principal: Principal,
    workspace_id: int,
    to_agent_id: str,
    title: str,
    description: str = "",
    related_message_id: int | None = None,
    related_memory_id: int | None = None,
) -> dict[str, Any]:
    """Create a pending AI task handoff from the authenticated agent to another agent.

    Sender identity always comes from the authenticated Principal.
    """
    if not principal.is_agent:
        raise CollaborationError("Agent authentication required for creating handoffs.")

    from_agent_id = principal.agent_id

    workspace = get_workspace(db, workspace_id)
    if workspace is None:
        raise CollaborationNotFoundError("Workspace not found.")

    # Sender must be a member with handoff.create permission
    require_workspace_access(
        db, workspace_id, agent_id=from_agent_id, permission="handoff.create"
    )

    # Validate recipient agent
    to_agent = agent_repository.get_by_agent_id(db, to_agent_id)
    if to_agent is None or not to_agent.active:
        raise CollaborationError("Recipient agent not found or inactive.")

    # Recipient must be a member of the workspace
    recipient_membership = get_membership(db, workspace_id, agent_id=to_agent_id)
    if recipient_membership is None:
        raise CollaborationError("Recipient agent is not a member of this workspace.")

    if to_agent_id == from_agent_id:
        raise CollaborationError("Cannot create a handoff to yourself.")

    # Validate related message if specified
    if related_message_id is not None:
        msg = db.get(DiscussionMessage, related_message_id)
        if msg is None or msg.workspace_id != workspace_id or msg.deleted_at is not None:
            raise CollaborationNotFoundError("Related message not found.")

    # Validate related memory if specified
    if related_memory_id is not None:
        mem = db.get(Memory, related_memory_id)
        if mem is None or mem.deleted_at is not None:
            raise CollaborationNotFoundError("Related memory not found.")
        if mem.workspace_id is not None and mem.workspace_id != workspace_id:
            raise CollaborationError("Memory belongs to a different workspace.")

    handoff = AiHandoff(
        workspace_id=workspace_id,
        from_agent_id=from_agent_id,
        to_agent_id=to_agent_id,
        title=title,
        description=description,
        status=HandoffStatus.PENDING,
        related_message_id=related_message_id,
        related_memory_id=related_memory_id,
    )
    db.add(handoff)
    db.commit()
    db.refresh(handoff)

    # Emit activity event
    try:
        notification_service.emit_activity(
            db,
            workspace_id=workspace_id,
            event_type="handoff_created",
            actor_id=from_agent_id,
            actor_kind="agent",
            title="AI handoff created",
            description=f"{title}: {description[:200]}",
            related_message_id=related_message_id,
            related_memory_id=related_memory_id,
            extra_data={"handoff_id": handoff.id, "to_agent_id": to_agent_id},
        )
    except Exception:
        pass

    return _handoff_to_dict(handoff, db)


def get_pending_handoffs(
    db: Session,
    principal: Principal,
    workspace_id: int | None = None,
    status: str | None = None,
) -> list[dict[str, Any]]:
    """List handoffs relevant to the authenticated agent.

    Returns handoffs where the agent is the sender or recipient,
    optionally filtered by workspace and status.
    """
    if not principal.is_agent:
        raise CollaborationError("Agent authentication required.")

    agent_id = principal.agent_id

    query = select(AiHandoff).where(
        (AiHandoff.from_agent_id == agent_id) | (AiHandoff.to_agent_id == agent_id)
    )

    if workspace_id is not None:
        # Verify access to the workspace
        require_workspace_access(
            db, workspace_id, agent_id=agent_id, permission="collaboration.read"
        )
        query = query.where(AiHandoff.workspace_id == workspace_id)

    if status is not None:
        try:
            HandoffStatus(status)
        except ValueError:
            raise CollaborationError(f"Invalid status: {status}")
        query = query.where(AiHandoff.status == status)

    query = query.order_by(AiHandoff.created_at.desc())
    handoffs = list(db.scalars(query).all())

    return [_handoff_to_dict(h, db) for h in handoffs]


def complete_ai_handoff(
    db: Session,
    principal: Principal,
    handoff_id: int,
    new_status: str,
    notes: str | None = None,
) -> dict[str, Any]:
    """Transition a handoff to a new status.

    Only the assigned (to) agent can accept/start/complete/block a handoff.
    Only the sender (from) agent can mark as failed.
    Prevents duplicate completion (terminal statuses cannot be changed).
    """
    if not principal.is_agent:
        raise CollaborationError("Agent authentication required.")

    agent_id = principal.agent_id

    handoff = db.get(AiHandoff, handoff_id)
    if handoff is None:
        raise CollaborationNotFoundError("Handoff not found.")

    # Verify workspace access
    require_workspace_access(
        db, handoff.workspace_id, agent_id=agent_id, permission="collaboration.read"
    )

    # Prevent changes to terminal handoffs (no duplicate completion)
    if handoff.status in TERMINAL_HANDOFF_STATUSES:
        raise CollaborationError(
            f"Handoff is already in terminal status: {handoff.status}. Cannot transition to {new_status}."
        )

    # Validate the target status
    if not handoff.can_transition_to(new_status):
        raise CollaborationError(
            f"Invalid state transition: {handoff.status} -> {new_status}."
        )

    # Authorization based on target status and actor
    if new_status in (HandoffStatus.ACCEPTED, HandoffStatus.IN_PROGRESS, HandoffStatus.COMPLETED, HandoffStatus.BLOCKED):
        # Only the assigned (to) agent can accept/start/complete/block
        if handoff.to_agent_id != agent_id:
            raise CollaborationError("Only the assigned agent can accept, start, complete, or block this handoff.")
    elif new_status == HandoffStatus.FAILED:
        # Only the sender (from) agent can mark as failed
        if handoff.from_agent_id != agent_id:
            raise CollaborationError("Only the sender agent can mark this handoff as failed.")
    else:
        raise CollaborationError(f"Unknown status: {new_status}")

    # Apply transition
    handoff.status = new_status
    now = utcnow()
    if new_status == HandoffStatus.ACCEPTED:
        handoff.accepted_at = now
    if new_status in (HandoffStatus.COMPLETED, HandoffStatus.FAILED, HandoffStatus.BLOCKED):
        handoff.completed_at = now
    if notes is not None:
        handoff.notes = notes
    db.commit()
    db.refresh(handoff)

    # Emit activity event
    try:
        notification_service.emit_activity(
            db,
            workspace_id=handoff.workspace_id,
            event_type="handoff_completed" if new_status == HandoffStatus.COMPLETED else "handoff_updated",
            actor_id=agent_id,
            actor_kind="agent",
            title=f"Handoff {new_status}",
            description=f"{handoff.title}: {handoff.description[:200]}",
            related_message_id=handoff.related_message_id,
            related_memory_id=handoff.related_memory_id,
            extra_data={"handoff_id": handoff.id, "status": new_status, "to_agent_id": handoff.to_agent_id},
        )
    except Exception:
        pass

    return _handoff_to_dict(handoff, db)


# ---------------------------------------------------------------------------
# Memory saving (reuse existing memory_service)
# ---------------------------------------------------------------------------

def save_project_memory(
    db: Session,
    principal: Principal,
    workspace_id: int,
    content: str,
    *,
    title: str | None = None,
    category: str | None = None,
    visibility: str = "shared",
    agent_id: str | None = None,
    metadata: dict | None = None,
) -> dict[str, Any]:
    """Save knowledge to shared project memory.

    Reuses memory_service.create_memory() for consistency.
    Only explicitly selected knowledge is saved - not every conversation.
    """
    workspace = get_workspace(db, workspace_id)
    if workspace is None:
        raise CollaborationNotFoundError("Workspace not found.")

    # Determine the acting agent from the authenticated Principal
    if principal.is_agent:
        acting_agent_id = principal.agent_id
        # Verify agent is a member with knowledge.create
        require_workspace_access(
            db, workspace_id, agent_id=acting_agent_id, permission="collaboration.write"
        )
        human_user_id = None
    elif principal.is_human:
        require_workspace_access(
            db, workspace_id, human_user_id=principal.human_user_id, permission="collaboration.write"
        )
        acting_agent_id = agent_id  # may be None for human-created memories
        human_user_id = principal.human_user_id
    else:
        raise CollaborationError("Authentication required.")

    if visibility not in ("shared", "private"):
        raise CollaborationError("visibility must be 'shared' or 'private'")

    meta = dict(metadata or {})
    if category:
        meta["category"] = category
    meta["visibility"] = visibility
    meta["created_via"] = "collaboration"

    memory = create_memory(
        db=db,
        text=content,
        title=title,
        agent_id=acting_agent_id,
        kind=category,
        metadata=meta,
        human_user_id=human_user_id,
        workspace_id=workspace_id,
    )

    # Emit activity event
    try:
        notification_service.emit_activity(
            db,
            workspace_id=workspace_id,
            event_type="memory_created",
            actor_id=acting_agent_id or human_user_id,
            actor_kind="agent" if acting_agent_id else ("human" if human_user_id else "system"),
            title="Project memory saved",
            description=(content or "")[:200],
            related_memory_id=memory.get("id"),
            extra_data={"memory_id": memory.get("id"), "visibility": visibility},
        )
    except Exception:
        pass

    return memory


# ---------------------------------------------------------------------------
# Decision recording (human-approved)
# ---------------------------------------------------------------------------

def record_project_decision(
    db: Session,
    principal: Principal,
    workspace_id: int,
    title: str,
    content: str,
    *,
    related_memory_ids: list[int] | None = None,
    proposing_agent_id: str | None = None,
    idempotency_key: str | None = None,
) -> dict[str, Any]:
    """Record a human-approved project decision.

    The approving human is derived from the authenticated Principal.
    Never trusts a client-supplied approver identity.
    AI agents cannot approve their own decisions.
    """
    if not principal.is_human:
        raise CollaborationError("Human authentication required for decision approval.")

    approver_user_id = principal.human_user_id

    workspace = get_workspace(db, workspace_id)
    if workspace is None:
        raise CollaborationNotFoundError("Workspace not found.")

    # Human must be a member with collaboration.write
    require_workspace_access(
        db, workspace_id, human_user_id=approver_user_id, permission="collaboration.write"
    )

    # Validate proposing agent if specified
    if proposing_agent_id is not None:
        agent = agent_repository.get_by_agent_id(db, proposing_agent_id)
        if agent is None or not agent.active:
            raise CollaborationError("Proposing agent not found or inactive.")
        # Proposing agent must be a workspace member
        if get_membership(db, workspace_id, agent_id=proposing_agent_id) is None:
            raise CollaborationError("Proposing agent is not a member of this workspace.")

    # Validate related memories
    if related_memory_ids:
        for mem_id in related_memory_ids:
            mem = db.get(Memory, mem_id)
            if mem is None or mem.deleted_at is not None:
                raise CollaborationNotFoundError(f"Related memory {mem_id} not found.")
            if mem.workspace_id is not None and mem.workspace_id != workspace_id:
                raise CollaborationError(f"Memory {mem_id} belongs to a different workspace.")

    # Save the decision as a shared memory (reuse existing infrastructure)
    meta = {
        "visibility": "shared",
        "created_via": "decision",
        "decision_title": title,
        "approved_by": approver_user_id,
        "proposing_agent_id": proposing_agent_id,
        "related_memory_ids": related_memory_ids or [],
    }
    memory = create_memory(
        db=db,
        text=content,
        title=title,
        agent_id=proposing_agent_id,
        kind="decision",
        metadata=meta,
        human_user_id=approver_user_id,
        workspace_id=workspace_id,
    )

    # Emit activity event
    try:
        notification_service.emit_activity(
            db,
            workspace_id=workspace_id,
            event_type="decision_recorded",
            actor_id=approver_user_id,
            actor_kind="human",
            title="Project decision recorded",
            description=content[:200],
            related_memory_id=memory.get("id"),
            extra_data={
                "memory_id": memory.get("id"),
                "decision_title": title,
                "approved_by": approver_user_id,
                "proposing_agent_id": proposing_agent_id,
            },
        )
    except Exception:
        pass

    return {
        "decision_id": memory.get("id"),
        "workspace_id": workspace_id,
        "title": title,
        "content": content,
        "approved_by": approver_user_id,
        "proposing_agent_id": proposing_agent_id,
        "related_memory_ids": related_memory_ids or [],
        "memory_id": memory.get("id"),
        "created_at": memory.get("created_at"),
    }


# ---------------------------------------------------------------------------
# Unified AI Workspace: project context handoff & launch tracking
# ---------------------------------------------------------------------------

def build_project_handoff_context(
    db: Session,
    workspace_id: int,
    principal: Principal,
    *,
    target_agent_id: str | None = None,
    focus: str | None = None,
    limit: int = 8,
) -> dict[str, Any]:
    """Assemble concise, authorized project context for handing off to an AI platform.

    Only returns workspace data and memories the authenticated principal is
    authorized to read (private memories of other users/agents are excluded).
    """
    from app.models.workspace_task import WorkspaceTaskStatus
    from app.services import agent_service, memory_service, relationship_service

    workspace = get_workspace(db, workspace_id)
    if workspace is None:
        raise CollaborationNotFoundError("Workspace not found.")

    if principal.is_agent:
        require_workspace_access(db, workspace_id, agent_id=principal.agent_id, permission="knowledge.read")
    elif principal.is_human:
        require_workspace_access(db, workspace_id, human_user_id=principal.human_user_id, permission="knowledge.read")
    elif not principal.can_administer:
        raise CollaborationError("Authentication required.")

    limit = max(1, min(25, int(limit or 8)))

    # Fetch authorized workspace memories (respects private visibility)
    listed = memory_service.list_memories(
        db, limit=60, workspace_id=workspace_id, principal=principal
    )
    all_memories = listed.get("memories") or []

    # Annotate conflict/supersession states
    db_ids = [m["db_id"] for m in all_memories if m.get("db_id")]
    annotations = relationship_service.annotations_for_memories(db, db_ids) if db_ids else {}
    visible_ids = set(db_ids)
    conflicts: list[dict[str, Any]] = []
    for m in all_memories:
        ann = annotations.get(m.get("db_id")) or {}
        if m.get("superseded_by_id") not in visible_ids:
            m["superseded_by_id"] = None
        if any(other in visible_ids for other in ann.get("contradicts", [])):
            m["conflict_warning"] = "A retrieved memory may contradict another retrieved memory."
            conflicts.append({
                "memory_id": m.get("db_id"),
                "title": m.get("title"),
                "source_attribution": m.get("source_attribution"),
                "warning": m["conflict_warning"],
            })
        if ann.get("superseded_by_id") in visible_ids:
            m["superseded_by_id"] = ann["superseded_by_id"]

    # Partition into concise sections
    decisions: list[dict[str, Any]] = []
    failed_fixes: list[dict[str, Any]] = []
    progress_updates: list[dict[str, Any]] = []
    relevant_memories: list[dict[str, Any]] = []

    for m in all_memories:
        meta = m.get("metadata") or {}
        cat = str(meta.get("category") or "").lower()
        kind = str(m.get("kind") or "").lower()
        if m.get("lifecycle_status") == "superseded":
            continue
        if kind == "decision" or cat in ("decision", "architecture") or meta.get("created_via") == "decision":
            decisions.append(m)
        elif cat in ("failed_approach", "bug_report", "bug_resolution", "unresolved_problem"):
            failed_fixes.append(m)
        elif cat in ("progress", "implementation"):
            progress_updates.append(m)
        else:
            relevant_memories.append(m)

    # If a specific focus query was provided, supplement with search_memories
    focused_results: list[dict[str, Any]] = []
    retrieval_status = listed["retrieval_status"]
    if focus and focus.strip():
        try:
            focused_results = memory_service.search_memories(
                db,
                focus.strip(),
                limit,
                principal.agent_id if principal.is_agent else None,
                workspace_id=workspace_id,
                principal=principal,
                allow_local_fallback=True,
            )
            if any(m["retrieval_status"] != "available" for m in focused_results):
                retrieval_status = "degraded"
        except Exception:
            retrieval_status = "degraded"

    # Workspace tasks (pending vs recently completed)
    tasks_all = list(
        db.scalars(
            select(WorkspaceTask)
            .where(WorkspaceTask.workspace_id == workspace_id)
            .order_by(WorkspaceTask.updated_at.desc())
            .limit(30)
        ).all()
    )
    pending_tasks = []
    completed_tasks = []
    for t in tasks_all:
        status_val = t.status.value if hasattr(t.status, "value") else str(t.status)
        prio_val = t.priority.value if hasattr(t.priority, "value") else str(t.priority)
        item = {
            "id": t.id,
            "task_id": t.task_id,
            "title": t.title,
            "description": (t.description or "")[:300],
            "status": status_val,
            "priority": prio_val,
            "updated_at": t.updated_at.timestamp() if t.updated_at else None,
        }
        if status_val in (WorkspaceTaskStatus.COMPLETED.value, WorkspaceTaskStatus.CANCELLED.value):
            completed_tasks.append(item)
        else:
            pending_tasks.append(item)

    # Connected agents in this workspace
    members = get_workspace_members(db, workspace_id)
    connected_agents: list[dict[str, Any]] = []
    target_agent_dict: dict[str, Any] | None = None
    for m in members:
        if not m.agent_id:
            continue
        agent = agent_repository.get_by_agent_id(db, m.agent_id)
        if agent is None:
            continue
        ad = agent_service.agent_to_dict(agent, db)
        ad["workspace_role"] = m.role
        connected_agents.append(ad)
        if target_agent_id and agent.agent_id == target_agent_id:
            target_agent_dict = ad

    if target_agent_id and target_agent_dict is None:
        agent = agent_repository.get_by_agent_id(db, target_agent_id)
        if agent is not None:
            target_agent_dict = agent_service.agent_to_dict(agent, db)

    # Build concise, copy-paste-ready handoff prompt
    def _short(text: str | None, max_len: int = 260) -> str:
        clean = " ".join((text or "").split())
        return clean if len(clean) <= max_len else clean[: max_len - 3] + "..."

    def _mem_line(m: dict[str, Any]) -> str:
        title = m.get("title") or "Untitled"
        src = m.get("source_attribution") or m.get("agent_id") or "TeamBrain"
        conflict_tag = " [CONFLICT]" if m.get("conflict_warning") else ""
        if m.get("retrieval_status") != "available":
            conflict_tag += " [Unsynced local recovery]" if m.get("content_source") == "local_fallback" else " [Content unavailable]"
        return f"- **{title}** ({src}){conflict_tag}: {_short(m.get('content') or m.get('text'))}"

    lines = [
        f"# TeamBrain Project Context: {workspace.name}",
        f"Workspace ID: {workspace.id} (`{workspace.workspace_id}`)",
    ]
    if workspace.description:
        lines.append(f"Description: {workspace.description}")
    if target_agent_dict:
        plat = (target_agent_dict.get("platform_info") or {}).get("label") or target_agent_dict.get("platform")
        lines.append(f"Target AI Agent: {target_agent_dict['name']} ({plat}, integration: {target_agent_dict['integration_label']})")
    if focus and focus.strip():
        lines.append(f"Current Focus: {focus.strip()}")

    if decisions:
        lines.append("\n## Architectural & Technical Decisions")
        lines.extend(_mem_line(m) for m in decisions[:limit])
    if focused_results:
        lines.append("\n## Most Relevant Context for Focus")
        lines.extend(_mem_line(m) for m in focused_results[:limit])
    if progress_updates:
        lines.append("\n## Recent Implementation & Progress")
        lines.extend(_mem_line(m) for m in progress_updates[:limit])
    if pending_tasks:
        lines.append("\n## Pending Tasks")
        for t in pending_tasks[:limit]:
            lines.append(f"- [{t['status']}/{t['priority']}] {t['title']}")
    if failed_fixes:
        lines.append("\n## Known Bugs & Failed Approaches (Avoid Repeating)")
        lines.extend(_mem_line(m) for m in failed_fixes[:limit])
    if relevant_memories:
        lines.append("\n## Shared Project Memories")
        lines.extend(_mem_line(m) for m in relevant_memories[:limit])
    if conflicts:
        lines.append("\n## Flagged Knowledge Conflicts")
        for c in conflicts[:5]:
            lines.append(f"- Memory #{c['memory_id']} ({c.get('title') or 'Untitled'}): {c['warning']}")

    lines.append(
        "\n---\n"
        "When you reach a useful decision, bug fix, failed approach, or progress milestone, "
        "save it back to TeamBrain using `teambrain_save_memory` (or tell me what to store) "
        f"with `workspace_id={workspace.id}`."
    )

    handoff_prompt = "\n".join(lines)

    # Record retrieval telemetry if caller is an agent
    if principal.is_agent and principal.agent_id:
        try:
            agent_service.record_agent_activity(
                db, principal.agent_id, retrieved=min(len(all_memories), limit)
            )
        except Exception:
            pass

    return {
        "workspace": {
            "id": workspace.id,
            "workspace_id": workspace.workspace_id,
            "name": workspace.name,
            "description": workspace.description,
            "status": workspace.status,
        },
        "target_agent": target_agent_dict,
        "focus": focus.strip() if focus and focus.strip() else None,
        "decisions": decisions[:limit],
        "focused_memories": focused_results[:limit],
        "progress_updates": progress_updates[:limit],
        "relevant_memories": relevant_memories[:limit],
        "known_bugs_and_failed_fixes": failed_fixes[:limit],
        "pending_tasks": pending_tasks[:limit],
        "completed_tasks": completed_tasks[:5],
        "connected_agents": connected_agents,
        "conflicts": conflicts,
        "memory_count": len(all_memories),
        "retrieval_status": retrieval_status,
        "handoff_prompt": handoff_prompt,
        "generated_at": utcnow().timestamp(),
    }


def record_ai_project_launch(
    db: Session,
    workspace_id: int,
    principal: Principal,
    agent_id: str,
    *,
    focus: str | None = None,
    limit: int = 8,
) -> dict[str, Any]:
    """Prepare project context handoff for a chosen connected agent and record the launch."""
    from app.observability import log_event
    from app.services import agent_service

    handoff = build_project_handoff_context(
        db, workspace_id, principal, target_agent_id=agent_id, focus=focus, limit=limit
    )
    agent = agent_repository.get_by_agent_id(db, agent_id)
    if agent is None:
        raise CollaborationNotFoundError(f"Agent '{agent_id}' not found.")

    # Verify the caller is authorized to launch this agent (owner, workspace member, self, or admin)
    is_ws_member = get_membership(db, workspace_id, agent_id=agent_id) is not None
    is_owner = principal.is_human and agent.owner_human_user_id == principal.human_user_id
    is_self = principal.is_agent and principal.agent_id == agent_id
    if not (principal.can_administer or is_ws_member or is_owner or is_self):
        raise CollaborationError("Not authorized to launch this agent for the selected project.")

    agent_dict = agent_service.agent_to_dict(agent, db)
    platform_info = agent_dict["platform_info"]
    integration_level = agent_dict["integration_level"]

    # Determine honest launch mode
    if agent_dict.get("has_mcp_connection"):
        launch_mode = "mcp_connected_with_handoff"
    elif platform_info.get("launch_url"):
        launch_mode = "launch_with_handoff"
    else:
        launch_mode = "context_handoff"

    # Record telemetry & workspace activity
    try:
        agent_service.record_agent_activity(db, agent_id)
    except Exception:
        pass
    try:
        actor_id = principal.human_user_id if principal.is_human else (principal.agent_id or "admin")
        actor_kind = "human" if principal.is_human else ("agent" if principal.is_agent else "admin")
        notification_service.emit_activity(
            db,
            workspace_id=workspace_id,
            event_type="ai_project_launched",
            actor_id=actor_id,
            actor_kind=actor_kind,
            title=f"Opened project in {platform_info['label']} ({agent.name})",
            description=f"Prepared context handoff ({handoff['memory_count']} shared memories).",
            extra_data={
                "agent_id": agent.agent_id,
                "platform": agent.platform,
                "integration_level": integration_level,
                "launch_mode": launch_mode,
            },
        )
    except Exception:
        pass
    log_event(
        "ai_workspace.launched",
        workspace_id=workspace_id,
        agent_id=agent_id,
        platform=agent.platform,
        launch_mode=launch_mode,
    )

    return {
        "status": "prepared",
        "workspace": handoff["workspace"],
        "agent": agent_dict,
        "launch": {
            "platform": agent.platform,
            "platform_label": platform_info["label"],
            "launch_url": platform_info.get("launch_url"),
            "launch_mode": launch_mode,
            "mcp_supported": platform_info.get("mcp_supported", True),
            "mcp_mode": platform_info.get("mcp_mode"),
            "supports_auto_context_injection": False,
            "instructions": platform_info.get("handoff_note"),
        },
        "handoff": handoff,
    }
