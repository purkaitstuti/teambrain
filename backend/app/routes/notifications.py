"""Notification and activity endpoints."""

from sqlalchemy import select
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.db.database import get_db
from app.models.human_user import HumanUser
from app.models.memory import Memory
from app.services import memory_service
from app.models.workspace import WorkspaceMembership
from app.models.notification import Notification, NotificationType, ActivityEvent
from app.security import Principal, get_principal, require_human
from app.services.workspace_service import require_workspace_access
import app.services.workspace_service as workspace_service
from app.services.notification_service import (
    list_notifications,
    mark_notifications_read,
    list_activity,
)

router = APIRouter(prefix="/api/workspaces", tags=["Notifications"])


class NotificationRead(BaseModel):
    notification_ids: list[int]


def _notification_to_dict(notif: Notification, db: Session) -> dict:
    actor = None
    if notif.actor_human_user_id:
        user = db.scalar(select(HumanUser).where(HumanUser.user_id == notif.actor_human_user_id))
        if user:
            actor = {"kind": "human", "user_id": user.user_id, "name": user.name}
    elif notif.actor_agent_id:
        from app.repositories import agent_repository
        agent = agent_repository.get_by_agent_id(db, notif.actor_agent_id)
        if agent:
            actor = {"kind": "agent", "agent_id": agent.agent_id, "name": agent.name}

    return {
        "id": notif.id,
        "workspace_id": notif.workspace_id,
        "type": notif.type,
        "title": notif.title,
        "message": notif.message,
        "actor": actor,
        "related_memory_id": notif.related_memory_id,
        "related_task_id": notif.related_task_id,
        "related_message_id": notif.related_message_id,
        "related_review_id": notif.related_review_id,
        "read": notif.read_at is not None,
        "read_at": notif.read_at.timestamp() if notif.read_at else None,
        "created_at": notif.created_at.timestamp() if notif.created_at else None,
        "metadata": notif.extra_data,
    }


def _activity_to_dict(event: ActivityEvent, db: Session) -> dict:
    actor = None
    if event.actor_kind == "human" and event.actor_human_user_id:
        user = db.scalar(select(HumanUser).where(HumanUser.user_id == event.actor_human_user_id))
        if user:
            actor = {"kind": "human", "user_id": user.user_id, "name": user.name}
    elif event.actor_kind == "agent" and event.actor_agent_id:
        from app.repositories import agent_repository
        agent = agent_repository.get_by_agent_id(db, event.actor_agent_id)
        if agent:
            actor = {"kind": "agent", "agent_id": agent.agent_id, "name": agent.name}

    return {
        "id": event.id,
        "workspace_id": event.workspace_id,
        "type": event.type,
        "title": event.title,
        # Activity is an audit reference. Its saved excerpt may be obsolete.
        "description": None if event.related_memory_id and event.type in (
            "memory.created", "memory_created", "decision_recorded"
        ) else event.description,
        "actor": actor,
        "related_memory_id": event.related_memory_id,
        "related_task_id": event.related_task_id,
        "related_message_id": event.related_message_id,
        "related_review_id": event.related_review_id,
        "created_at": event.created_at.timestamp() if event.created_at else None,
        "metadata": event.extra_data,
    }


@router.get("/{workspace_id_str}/notifications")
def get_notifications(
    workspace_id_str: str,
    unread_only: bool = False,
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    principal: Principal = Depends(require_human),
    db: Session = Depends(get_db),
):
    workspace = workspace_service.get_workspace_by_id(db, workspace_id_str)
    if workspace is None:
        raise HTTPException(status_code=404, detail="Workspace not found.")

    try:
        membership = require_workspace_access(db, workspace.id, human_user_id=principal.human.user_id)
    except Exception as e:
        raise HTTPException(status_code=403, detail=str(e))

    notifications, total = list_notifications(
        db, workspace.id, human_user_id=principal.human.user_id, unread_only=unread_only, limit=limit, offset=offset
    )
    return {
        "notifications": [_notification_to_dict(n, db) for n in notifications],
        "total": total,
        "unread_count": len([n for n in notifications if n.read_at is None]) if not unread_only else total,
        "limit": limit,
        "offset": offset,
    }


@router.post("/{workspace_id_str}/notifications/read")
def mark_read(
    workspace_id_str: str,
    data: NotificationRead,
    principal: Principal = Depends(require_human),
    db: Session = Depends(get_db),
):
    workspace = workspace_service.get_workspace_by_id(db, workspace_id_str)
    if workspace is None:
        raise HTTPException(status_code=404, detail="Workspace not found.")

    try:
        membership = require_workspace_access(db, workspace.id, human_user_id=principal.human.user_id)
    except Exception as e:
        raise HTTPException(status_code=403, detail=str(e))

    updated = mark_notifications_read(
        db, data.notification_ids, human_user_id=principal.human.user_id
    )
    return {"marked_read": updated}


@router.get("/{workspace_id_str}/activity")
def get_activity(
    workspace_id_str: str,
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    principal: Principal = Depends(require_human),
    db: Session = Depends(get_db),
):
    workspace = workspace_service.get_workspace_by_id(db, workspace_id_str)
    if workspace is None:
        raise HTTPException(status_code=404, detail="Workspace not found.")

    try:
        membership = require_workspace_access(db, workspace.id, human_user_id=principal.human.user_id)
    except Exception as e:
        raise HTTPException(status_code=403, detail=str(e))

    def visible(event):
        if not event.related_memory_id:
            return True
        memory = db.get(Memory, event.related_memory_id)
        return (memory is not None and memory.workspace_id == workspace.id
                and memory_service._retrievable(memory)
                and workspace_service.can_access_memory(db, memory, principal=principal))

    events, total = list_activity(db, workspace.id, limit=limit, offset=offset, visibility_filter=visible)
    return {
        "activity": [_activity_to_dict(e, db) for e in events],
        "total": total,
        "limit": limit,
        "offset": offset,
    }
