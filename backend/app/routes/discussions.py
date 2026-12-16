"""Discussion endpoints for workspace collaboration."""

from fastapi import APIRouter, Depends, Header, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.database import get_db
from app.models.human_user import HumanUser
from app.models.workspace import MembershipRole, WorkspaceMembership
from app.models.discussion import DiscussionAuthorKind, DiscussionMessage
from app.models.workspace_task import WorkspaceTask
from app.security import Principal, get_principal, require_human
from app.services import idempotency_service
from app.services.workspace_service import require_workspace_access
import app.services.workspace_service as workspace_service

router = APIRouter(prefix="/api/workspaces", tags=["Discussions"])


class MessageCreate(BaseModel):
    content: str = Field(min_length=1, max_length=10000)
    thread_id: int | None = None
    referenced_memory_id: int | None = None
    referenced_task_id: int | None = None


class MessageUpdate(BaseModel):
    content: str = Field(min_length=1, max_length=10000)


def _message_to_dict(message: DiscussionMessage, db: Session, include_replies: bool = False) -> dict:
    author = {}
    if message.author_kind == DiscussionAuthorKind.HUMAN and message.author_human_user_id:
        user = db.scalar(select(HumanUser).where(HumanUser.user_id == message.author_human_user_id))
        if user:
            author = {"kind": "human", "user_id": user.user_id, "name": user.name, "email": user.email}
    elif message.author_kind == DiscussionAuthorKind.AGENT and message.author_agent_id:
        from app.repositories import agent_repository
        agent = agent_repository.get_by_agent_id(db, message.author_agent_id)
        if agent:
            author = {"kind": "agent", "agent_id": agent.agent_id, "name": agent.name, "type": agent.type}

    editor = None
    if message.edited_by:
        # Could be human or agent
        user = db.scalar(select(HumanUser).where(HumanUser.user_id == message.edited_by))
        if user:
            editor = {"kind": "human", "user_id": user.user_id, "name": user.name}
        else:
            from app.repositories import agent_repository
            agent = agent_repository.get_by_agent_id(db, message.edited_by)
            if agent:
                editor = {"kind": "agent", "agent_id": agent.agent_id, "name": agent.name}

    result = {
        "id": message.id,
        "workspace_id": message.workspace_id,
        "thread_id": message.thread_id,
        "content": message.content,
        "author": author,
        "referenced_memory_id": message.referenced_memory_id,
        "referenced_task_id": message.referenced_task_id,
        "edited_at": message.edited_at.timestamp() if message.edited_at else None,
        "edited_by": editor,
        "deleted_at": message.deleted_at.timestamp() if message.deleted_at else None,
        "created_at": message.created_at.timestamp() if message.created_at else None,
    }

    if include_replies and message.thread_id is None:
        # Fetch replies for top-level messages
        replies = db.scalars(
            select(DiscussionMessage)
            .where(DiscussionMessage.thread_id == message.id, DiscussionMessage.deleted_at.is_(None))
            .order_by(DiscussionMessage.created_at.asc())
        ).all()
        result["replies"] = [_message_to_dict(r, db) for r in replies]

    return result


@router.post("/{workspace_id_str}/discussions")
def create_message(
    workspace_id_str: str,
    data: MessageCreate,
    principal: Principal = Depends(require_human),
    db: Session = Depends(get_db),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
):
    workspace = workspace_service.get_workspace_by_id(db, workspace_id_str)
    if workspace is None:
        raise HTTPException(status_code=404, detail="Workspace not found.")

    try:
        membership = require_workspace_access(db, workspace.id, human_user_id=principal.human.user_id, permission="discussions.post")
    except Exception as e:
        raise HTTPException(status_code=403, detail=str(e))

    _idem_payload = data.model_dump()
    _idem_scope = f"discussion.post:{workspace.id}"
    if idempotency_key:
        _stored, _conflict = idempotency_service.lookup(
            db, _idem_scope, idempotency_key, principal.human.user_id, _idem_payload
        )
        if _conflict:
            raise HTTPException(status_code=409, detail="Idempotency-Key already used with a different payload.")
        if _stored is not None:
            return _stored

    # If replying to a thread, verify the parent message exists and is in the same workspace
    if data.thread_id:
        parent = db.get(DiscussionMessage, data.thread_id)
        if parent is None or parent.workspace_id != workspace.id or parent.deleted_at is not None:
            raise HTTPException(status_code=404, detail="Parent message not found.")

    # Verify referenced memory is accessible
    if data.referenced_memory_id:
        from app.models.memory import Memory
        memory = db.get(Memory, data.referenced_memory_id)
        if memory is None or memory.deleted_at is not None:
            raise HTTPException(status_code=404, detail="Referenced memory not found.")
        if memory.workspace_id is not None and memory.workspace_id != workspace.id:
            raise HTTPException(status_code=403, detail="Memory belongs to a different workspace.")

    # Verify referenced task is accessible
    if data.referenced_task_id:
        # Actually check WorkspaceTask
        from app.models.workspace_task import WorkspaceTask
        task = db.get(WorkspaceTask, data.referenced_task_id)
        if task is None:
            raise HTTPException(status_code=404, detail="Referenced task not found.")
        if task.workspace_id != workspace.id:
            raise HTTPException(status_code=403, detail="Task belongs to a different workspace.")

    message = DiscussionMessage(
        workspace_id=workspace.id,
        thread_id=data.thread_id,
        author_kind=DiscussionAuthorKind.HUMAN,
        author_human_user_id=principal.human.user_id,
        content=data.content,
        referenced_memory_id=data.referenced_memory_id,
        referenced_task_id=data.referenced_task_id,
    )
    db.add(message)
    db.commit()
    db.refresh(message)

    # Emit activity event
    try:
        from app.services.notification_service import emit_activity
        emit_activity(db, workspace.id, "message_posted", principal.human.user_id, "human", "Message posted", data.content[:200], related_message_id=message.id, extra_data={"message_id": message.id, "thread_id": message.thread_id})
    except Exception:
        pass

    response_body = _message_to_dict(message, db)
    if idempotency_key:
        idempotency_service.store(
            db, _idem_scope, idempotency_key, principal.human.user_id, _idem_payload,
            200, response_body, resource_id=message.id,
        )
    return response_body


@router.get("/{workspace_id_str}/discussions")
def list_messages(
    workspace_id_str: str,
    thread_id: int | None = Query(default=None, description="Filter by thread (top-level messages when null)"),
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    principal: Principal = Depends(require_human),
    db: Session = Depends(get_db),
):
    workspace = workspace_service.get_workspace_by_id(db, workspace_id_str)
    if workspace is None:
        raise HTTPException(status_code=404, detail="Workspace not found.")

    try:
        membership = require_workspace_access(db, workspace.id, human_user_id=principal.human.user_id, permission="discussions.read")
    except Exception as e:
        raise HTTPException(status_code=403, detail=str(e))

    query = select(DiscussionMessage).where(
        DiscussionMessage.workspace_id == workspace.id,
        DiscussionMessage.deleted_at.is_(None),
    )
    if thread_id is not None:
        query = query.where(DiscussionMessage.thread_id == thread_id)
    else:
        # Top-level messages only
        query = query.where(DiscussionMessage.thread_id.is_(None))

    count_query = select(__import__("sqlalchemy").func.count()).select_from(DiscussionMessage).where(
        DiscussionMessage.workspace_id == workspace.id,
        DiscussionMessage.deleted_at.is_(None),
        DiscussionMessage.thread_id.is_(thread_id) if thread_id else DiscussionMessage.thread_id.is_(None)
    )

    total = db.scalar(count_query) or 0
    query = query.order_by(DiscussionMessage.created_at.desc()).offset(offset).limit(limit)
    messages = list(db.scalars(query).all())

    return {
        "messages": [_message_to_dict(m, db, include_replies=(thread_id is None)) for m in messages],
        "total": total,
        "limit": limit,
        "offset": offset,
    }


@router.get("/{workspace_id_str}/discussions/{message_id}")
def get_message(
    workspace_id_str: str,
    message_id: int,
    principal: Principal = Depends(require_human),
    db: Session = Depends(get_db),
):
    workspace = workspace_service.get_workspace_by_id(db, workspace_id_str)
    if workspace is None:
        raise HTTPException(status_code=404, detail="Workspace not found.")

    try:
        membership = require_workspace_access(db, workspace.id, human_user_id=principal.human.user_id, permission="discussions.read")
    except Exception as e:
        raise HTTPException(status_code=403, detail=str(e))

    message = db.get(DiscussionMessage, message_id)
    if message is None or message.workspace_id != workspace.id:
        raise HTTPException(status_code=404, detail="Message not found.")

    return _message_to_dict(message, db, include_replies=True)


@router.patch("/{workspace_id_str}/discussions/{message_id}")
def update_message(
    workspace_id_str: str,
    message_id: int,
    data: MessageUpdate,
    principal: Principal = Depends(require_human),
    db: Session = Depends(get_db),
):
    workspace = workspace_service.get_workspace_by_id(db, workspace_id_str)
    if workspace is None:
        raise HTTPException(status_code=404, detail="Workspace not found.")

    try:
        membership = require_workspace_access(db, workspace.id, human_user_id=principal.human.user_id, permission="discussions.edit_own")
    except Exception as e:
        raise HTTPException(status_code=403, detail=str(e))

    message = db.get(DiscussionMessage, message_id)
    if message is None or message.workspace_id != workspace.id or message.deleted_at is not None:
        raise HTTPException(status_code=404, detail="Message not found.")

    # Only author or admin/owner can edit
    is_author = message.author_kind == DiscussionAuthorKind.HUMAN and message.author_human_user_id == principal.human.user_id
    is_admin = membership.role in (MembershipRole.ADMIN, MembershipRole.OWNER)

    if not is_author and not is_admin:
        raise HTTPException(status_code=403, detail="Only the author or workspace admin/owner can edit this message.")

    message.content = data.content
    message.edited_at = __import__("app.models.agent", fromlist=["utcnow"]).utcnow()
    message.edited_by = principal.human.user_id
    db.commit()
    db.refresh(message)

    return _message_to_dict(message, db)


@router.delete("/{workspace_id_str}/discussions/{message_id}")
def delete_message(
    workspace_id_str: str,
    message_id: int,
    principal: Principal = Depends(require_human),
    db: Session = Depends(get_db),
):
    workspace = workspace_service.get_workspace_by_id(db, workspace_id_str)
    if workspace is None:
        raise HTTPException(status_code=404, detail="Workspace not found.")

    try:
        membership = require_workspace_access(db, workspace.id, human_user_id=principal.human.user_id, permission="discussions.delete_own")
    except Exception as e:
        raise HTTPException(status_code=403, detail=str(e))

    message = db.get(DiscussionMessage, message_id)
    if message is None or message.workspace_id != workspace.id:
        raise HTTPException(status_code=404, detail="Message not found.")

    # Only author or admin/owner can delete
    is_author = message.author_kind == DiscussionAuthorKind.HUMAN and message.author_human_user_id == principal.human.user_id
    is_admin = membership.role in (MembershipRole.ADMIN, MembershipRole.OWNER)

    if not is_author and not is_admin:
        raise HTTPException(status_code=403, detail="Only the author or workspace admin/owner can delete this message.")

    message.deleted_at = __import__("app.models.agent", fromlist=["utcnow"]).utcnow()
    message.deleted_by = principal.human.user_id
    db.commit()

    return {"status": "deleted"}
