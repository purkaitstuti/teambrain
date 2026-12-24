"""Notification service for workspace collaboration."""

import hashlib
import json
from datetime import datetime
from sqlalchemy import select, func
from sqlalchemy.orm import Session

from app.models.human_user import HumanUser
from app.models.workspace import WorkspaceMembership
from app.models.notification import Notification, NotificationType, ActivityEvent
from app.models.agent import utcnow


def _make_dedupe_key(
    workspace_id: int,
    event_type: str,
    actor_id: str | None,
    related_memory_id: int | None = None,
    related_task_id: int | None = None,
    related_message_id: int | None = None,
    related_review_id: int | None = None,
) -> str:
    """Create a deterministic deduplication key for a notification event."""
    parts = [
        f"ws:{workspace_id}",
        f"type:{event_type}",
        f"actor:{actor_id or 'system'}",
    ]
    if related_memory_id:
        parts.append(f"mem:{related_memory_id}")
    if related_task_id:
        parts.append(f"task:{related_task_id}")
    if related_message_id:
        parts.append(f"msg:{related_message_id}")
    if related_review_id:
        parts.append(f"rev:{related_review_id}")
    # Hash to keep key length reasonable
    key_str = "|".join(parts)
    return hashlib.sha256(key_str.encode()).hexdigest()[:64]


def emit_activity(
    db: Session,
    workspace_id: int,
    event_type: str,
    actor_id: str | None,
    actor_kind: str,
    title: str,
    description: str | None = None,
    related_memory_id: int | None = None,
    related_task_id: int | None = None,
    related_message_id: int | None = None,
    related_review_id: int | None = None,
    extra_data: dict | None = None,
) -> ActivityEvent:
    """Record an activity event for the workspace feed."""
    event = ActivityEvent(
        workspace_id=workspace_id,
        type=event_type,
        actor_kind=actor_kind,
        actor_human_user_id=actor_id if actor_kind == "human" else None,
        actor_agent_id=actor_id if actor_kind == "agent" else None,
        title=title,
        description=description,
        related_memory_id=related_memory_id,
        related_task_id=related_task_id,
        related_message_id=related_message_id,
        related_review_id=related_review_id,
        extra_data=extra_data or {},
    )
    db.add(event)
    db.commit()
    return event


def create_notification(
    db: Session,
    workspace_id: int,
    recipient_human_user_id: str | None = None,
    recipient_agent_id: str | None = None,
    event_type: NotificationType = NotificationType.MEMORY_CREATED,
    actor_human_user_id: str | None = None,
    actor_agent_id: str | None = None,
    related_memory_id: int | None = None,
    related_task_id: int | None = None,
    related_message_id: int | None = None,
    related_review_id: int | None = None,
    title: str = "",
    message: str = "",
    extra_data: dict | None = None,
) -> Notification | None:
    """Create a notification for a recipient, deduplicated by event.

    Returns None if a notification with the same dedupe_key already exists
    for this recipient (idempotent).
    """
    if not recipient_human_user_id and not recipient_agent_id:
        return None

    # Build dedupe key for this recipient + event
    dedupe_base = _make_dedupe_key(
        workspace_id=workspace_id,
        event_type=event_type.value,
        actor_id=actor_human_user_id or actor_agent_id,
        related_memory_id=related_memory_id,
        related_task_id=related_task_id,
        related_message_id=related_message_id,
        related_review_id=related_review_id,
    )
    dedupe_key = f"{dedupe_base}|recip:{recipient_human_user_id or recipient_agent_id}"

    # Check if already notified
    existing = db.scalar(select(Notification).where(Notification.dedupe_key == dedupe_key))
    if existing:
        return None

    notification = Notification(
        workspace_id=workspace_id,
        human_user_id=recipient_human_user_id,
        agent_id=recipient_agent_id,
        type=event_type,
        actor_human_user_id=actor_human_user_id,
        actor_agent_id=actor_agent_id,
        related_memory_id=related_memory_id,
        related_task_id=related_task_id,
        related_message_id=related_message_id,
        related_review_id=related_review_id,
        title=title,
        message=message,
        dedupe_key=dedupe_key,
        extra_data=extra_data or {},
    )
    db.add(notification)
    db.commit()
    db.refresh(notification)
    return notification


def notify_workspace_members(
    db: Session,
    workspace_id: int,
    event_type: NotificationType,
    actor_human_user_id: str | None = None,
    actor_agent_id: str | None = None,
    related_memory_id: int | None = None,
    related_task_id: int | None = None,
    related_message_id: int | None = None,
    related_review_id: int | None = None,
    title: str = "",
    message: str = "",
    extra_data: dict | None = None,
    exclude_actor: bool = True,
) -> list[Notification]:
    """Create notifications for all workspace members with appropriate permissions.

    Returns list of created notifications (excludes duplicates).
    """
    memberships = db.scalars(
        select(WorkspaceMembership).where(WorkspaceMembership.workspace_id == workspace_id)
    ).all()

    created = []
    for membership in memberships:
        # Skip if this is the actor
        if exclude_actor and (
            (membership.human_user_id == actor_human_user_id) or
            (membership.agent_id == actor_agent_id)
        ):
            continue

        # Determine recipient
        recip_human = membership.human_user_id
        recip_agent = membership.agent_id

        notification = create_notification(
            db=db,
            workspace_id=workspace_id,
            recipient_human_user_id=recip_human,
            recipient_agent_id=recip_agent,
            event_type=event_type,
            actor_human_user_id=actor_human_user_id,
            actor_agent_id=actor_agent_id,
            related_memory_id=related_memory_id,
            related_task_id=related_task_id,
            related_message_id=related_message_id,
            related_review_id=related_review_id,
            title=title,
            message=message,
            extra_data=extra_data,
        )
        if notification:
            created.append(notification)

    return created


def list_notifications(
    db: Session,
    workspace_id: int,
    human_user_id: str | None = None,
    agent_id: str | None = None,
    unread_only: bool = False,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[Notification], int]:
    """List notifications for a recipient in a workspace."""
    query = select(Notification).where(Notification.workspace_id == workspace_id)
    count_query = select(func.count()).select_from(Notification).where(Notification.workspace_id == workspace_id)

    if human_user_id:
        query = query.where(Notification.human_user_id == human_user_id)
        count_query = count_query.where(Notification.human_user_id == human_user_id)
    elif agent_id:
        query = query.where(Notification.agent_id == agent_id)
        count_query = count_query.where(Notification.agent_id == agent_id)
    else:
        return [], 0

    if unread_only:
        query = query.where(Notification.read_at.is_(None))
        count_query = count_query.where(Notification.read_at.is_(None))

    total = db.scalar(count_query) or 0
    query = query.order_by(Notification.created_at.desc()).offset(offset).limit(limit)
    return list(db.scalars(query).all()), int(total)


def mark_notifications_read(
    db: Session,
    notification_ids: list[int],
    human_user_id: str | None = None,
    agent_id: str | None = None,
) -> int:
    """Mark notifications as read."""
    if not notification_ids:
        return 0

    query = select(Notification).where(Notification.id.in_(notification_ids))
    if human_user_id:
        query = query.where(Notification.human_user_id == human_user_id)
    elif agent_id:
        query = query.where(Notification.agent_id == agent_id)
    else:
        return 0

    updated = 0
    for notif in db.scalars(query).all():
        if notif.read_at is None:
            notif.read_at = utcnow()
            updated += 1

    if updated:
        db.commit()
    return updated


def list_activity(
    db: Session,
    workspace_id: int,
    limit: int = 50,
    offset: int = 0,
    visibility_filter=None,
) -> tuple[list[ActivityEvent], int]:
    """List activity events for a workspace feed."""
    query = select(ActivityEvent).where(ActivityEvent.workspace_id == workspace_id)
    if visibility_filter is not None:
        rows = [e for e in db.scalars(query.order_by(ActivityEvent.created_at.desc())) if visibility_filter(e)]
        return rows[offset:offset + limit], len(rows)
    count_query = select(func.count()).select_from(ActivityEvent).where(ActivityEvent.workspace_id == workspace_id)

    total = db.scalar(count_query) or 0
    query = query.order_by(ActivityEvent.created_at.desc()).offset(offset).limit(limit)
    return list(db.scalars(query).all()), int(total)
