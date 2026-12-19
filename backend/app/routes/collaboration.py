"""Collaboration REST endpoints for AI-to-AI communication.

Used by the AI Collaboration frontend (Phase 3) and reusable by MCP tools (Phase 2).
All endpoints enforce authentication and workspace authorization.
Business logic lives in app.services.collaboration_service.
"""

from fastapi import APIRouter, Depends, Header, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.db.database import get_db
from app.models.workspace import MembershipRole
from app.security import Principal, get_principal
from app.services.collaboration_service import (
    CollaborationError,
    CollaborationNotFoundError,
    build_project_handoff_context,
    complete_ai_handoff,
    create_ai_handoff,
    get_pending_handoffs,
    get_project_context,
    list_accessible_projects,
    mark_message_read,
    read_project_messages,
    record_ai_project_launch,
    record_project_decision,
    save_project_memory,
    send_project_message,
)
from app.services.workspace_service import WorkspaceNotFoundError, WorkspacePermissionError

router = APIRouter(prefix="/api/collaboration", tags=["AI Collaboration"])


# ---------------------------------------------------------------------------
# Request/response schemas
# ---------------------------------------------------------------------------

class ProjectContextResponse(BaseModel):
    pass  # Returned as dict from service


class MessageCreate(BaseModel):
    content: str = Field(min_length=1, max_length=10000)
    thread_id: int | None = None
    recipient_agent_id: str | None = None
    message_type: str = Field(default="message", max_length=50)
    referenced_memory_id: int | None = None
    referenced_task_id: int | None = None


class MessageRead(BaseModel):
    pass


class HandoffCreate(BaseModel):
    to_agent_id: str = Field(min_length=1, max_length=100)
    title: str = Field(min_length=1, max_length=500)
    description: str = Field(default="", max_length=10000)
    related_message_id: int | None = None
    related_memory_id: int | None = None


class HandoffUpdate(BaseModel):
    status: str = Field(max_length=30)
    notes: str | None = Field(default=None, max_length=10000)


class MemorySave(BaseModel):
    content: str = Field(min_length=1)
    title: str | None = Field(default=None, max_length=500)
    category: str | None = Field(default=None, max_length=100)
    visibility: str = Field(default="shared", max_length=20)
    agent_id: str | None = Field(default=None, max_length=100)


class DecisionRecord(BaseModel):
    title: str = Field(min_length=1, max_length=500)
    content: str = Field(min_length=1)
    related_memory_ids: list[int] | None = None
    proposing_agent_id: str | None = Field(default=None, max_length=100)


class ProjectLaunchRequest(BaseModel):
    agent_id: str = Field(min_length=1, max_length=100)
    focus: str | None = Field(default=None, max_length=500)
    limit: int = Field(default=8, ge=1, le=25)


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------

@router.get("/projects")
def list_projects(
    principal: Principal = Depends(get_principal),
    db: Session = Depends(get_db),
    permission: str = Query(default="collaboration.read"),
):
    """List workspaces the authenticated caller can access for collaboration."""
    try:
        return list_accessible_projects(db, principal, permission=permission)
    except (CollaborationError, WorkspacePermissionError) as exc:
        raise HTTPException(status_code=403, detail=str(exc))


@router.get("/workspaces/{workspace_id_str}/context")
def get_context(
    workspace_id_str: str,
    principal: Principal = Depends(get_principal),
    db: Session = Depends(get_db),
):
    """Get collaboration context for a workspace: members, recent messages, open handoffs."""
    from app.services.workspace_service import get_workspace_by_id

    workspace = get_workspace_by_id(db, workspace_id_str)
    if workspace is None:
        raise HTTPException(status_code=404, detail="Workspace not found.")
    try:
        return get_project_context(db, workspace.id, principal)
    except CollaborationNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except (CollaborationError, WorkspacePermissionError) as exc:
        raise HTTPException(status_code=403, detail=str(exc))


@router.get("/workspaces/{workspace_id_str}/messages")
def list_messages(
    workspace_id_str: str,
    principal: Principal = Depends(get_principal),
    db: Session = Depends(get_db),
    thread_id: int | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    recipient_agent_id: str | None = Query(default=None),
):
    """Read collaboration messages in a workspace."""
    from app.services.workspace_service import get_workspace_by_id

    workspace = get_workspace_by_id(db, workspace_id_str)
    if workspace is None:
        raise HTTPException(status_code=404, detail="Workspace not found.")
    try:
        return read_project_messages(
            db,
            workspace.id,
            principal,
            thread_id=thread_id,
            limit=limit,
            offset=offset,
            recipient_agent_id=recipient_agent_id,
        )
    except (CollaborationError, WorkspacePermissionError) as exc:
        raise HTTPException(status_code=403, detail=str(exc))


@router.post("/workspaces/{workspace_id_str}/messages")
def create_message(
    workspace_id_str: str,
    data: MessageCreate,
    principal: Principal = Depends(get_principal),
    db: Session = Depends(get_db),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
):
    """Send a collaboration message from the authenticated sender."""
    from app.services.workspace_service import get_workspace_by_id

    workspace = get_workspace_by_id(db, workspace_id_str)
    if workspace is None:
        raise HTTPException(status_code=404, detail="Workspace not found.")
    try:
        return send_project_message(
            db,
            principal,
            workspace.id,
            data.content,
            thread_id=data.thread_id,
            recipient_agent_id=data.recipient_agent_id,
            message_type=data.message_type,
            referenced_memory_id=data.referenced_memory_id,
            referenced_task_id=data.referenced_task_id,
            idempotency_key=idempotency_key,
        )
    except CollaborationNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except (CollaborationError, WorkspacePermissionError) as exc:
        raise HTTPException(status_code=403, detail=str(exc))


@router.post("/messages/{message_id}/read")
def mark_as_read(
    message_id: int,
    principal: Principal = Depends(get_principal),
    db: Session = Depends(get_db),
    workspace_id: int = Query(..., description="Workspace ID for authorization check"),
):
    """Mark a collaboration message as read by the authenticated recipient."""
    try:
        return mark_message_read(db, message_id, principal, workspace_id)
    except CollaborationNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except (CollaborationError, WorkspacePermissionError) as exc:
        raise HTTPException(status_code=403, detail=str(exc))


@router.get("/handoffs")
def list_handoffs(
    principal: Principal = Depends(get_principal),
    db: Session = Depends(get_db),
    workspace_id: int | None = Query(default=None),
    status: str | None = Query(default=None),
):
    """List handoffs relevant to the authenticated agent."""
    try:
        return get_pending_handoffs(db, principal, workspace_id=workspace_id, status=status)
    except (CollaborationError, WorkspacePermissionError) as exc:
        raise HTTPException(status_code=403, detail=str(exc))


@router.post("/workspaces/{workspace_id_str}/handoffs")
def create_handoff(
    workspace_id_str: str,
    data: HandoffCreate,
    principal: Principal = Depends(get_principal),
    db: Session = Depends(get_db),
):
    """Create a pending AI task handoff from the authenticated agent."""
    from app.services.workspace_service import get_workspace_by_id

    workspace = get_workspace_by_id(db, workspace_id_str)
    if workspace is None:
        raise HTTPException(status_code=404, detail="Workspace not found.")
    try:
        return create_ai_handoff(
            db,
            principal,
            workspace.id,
            data.to_agent_id,
            data.title,
            data.description,
            data.related_message_id,
            data.related_memory_id,
        )
    except CollaborationNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except (CollaborationError, WorkspacePermissionError) as exc:
        raise HTTPException(status_code=403, detail=str(exc))


@router.patch("/handoffs/{handoff_id}")
def update_handoff(
    handoff_id: int,
    data: HandoffUpdate,
    principal: Principal = Depends(get_principal),
    db: Session = Depends(get_db),
):
    """Transition a handoff to a new status."""
    try:
        return complete_ai_handoff(db, principal, handoff_id, data.status, data.notes)
    except CollaborationNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except (CollaborationError, WorkspacePermissionError) as exc:
        raise HTTPException(status_code=403, detail=str(exc))


@router.post("/workspaces/{workspace_id_str}/memories")
def save_memory(
    workspace_id_str: str,
    data: MemorySave,
    principal: Principal = Depends(get_principal),
    db: Session = Depends(get_db),
):
    """Save selected knowledge to shared project memory."""
    from app.services.workspace_service import get_workspace_by_id

    workspace = get_workspace_by_id(db, workspace_id_str)
    if workspace is None:
        raise HTTPException(status_code=404, detail="Workspace not found.")
    try:
        return save_project_memory(
            db,
            principal,
            workspace.id,
            data.content,
            title=data.title,
            category=data.category,
            visibility=data.visibility,
            agent_id=data.agent_id,
        )
    except CollaborationNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except (CollaborationError, WorkspacePermissionError) as exc:
        raise HTTPException(status_code=403, detail=str(exc))


@router.post("/workspaces/{workspace_id_str}/decisions")
def record_decision(
    workspace_id_str: str,
    data: DecisionRecord,
    principal: Principal = Depends(get_principal),
    db: Session = Depends(get_db),
):
    """Record a human-approved project decision."""
    from app.services.workspace_service import get_workspace_by_id

    workspace = get_workspace_by_id(db, workspace_id_str)
    if workspace is None:
        raise HTTPException(status_code=404, detail="Workspace not found.")
    try:
        return record_project_decision(
            db,
            principal,
            workspace.id,
            data.title,
            data.content,
            related_memory_ids=data.related_memory_ids,
            proposing_agent_id=data.proposing_agent_id,
        )
    except CollaborationNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except (CollaborationError, WorkspacePermissionError) as exc:
        raise HTTPException(status_code=403, detail=str(exc))


@router.get("/workspaces/{workspace_id_str}/handoff-context")
def get_handoff_context(
    workspace_id_str: str,
    agent_id: str | None = Query(default=None),
    focus: str | None = Query(default=None, max_length=500),
    limit: int = Query(default=8, ge=1, le=25),
    principal: Principal = Depends(get_principal),
    db: Session = Depends(get_db),
):
    """Retrieve concise, authorized project context prepared for AI platform handoff."""
    from app.services.workspace_service import get_workspace_by_id

    workspace = get_workspace_by_id(db, workspace_id_str)
    if workspace is None:
        raise HTTPException(status_code=404, detail="Workspace not found.")
    try:
        return build_project_handoff_context(
            db, workspace.id, principal, target_agent_id=agent_id, focus=focus, limit=limit
        )
    except CollaborationNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except (CollaborationError, WorkspacePermissionError) as exc:
        raise HTTPException(status_code=403, detail=str(exc))


@router.post("/workspaces/{workspace_id_str}/launch")
def launch_project_in_ai(
    workspace_id_str: str,
    data: ProjectLaunchRequest,
    principal: Principal = Depends(get_principal),
    db: Session = Depends(get_db),
):
    """Prepare a project context handoff for the selected AI agent and record the launch."""
    from app.services.workspace_service import get_workspace_by_id

    workspace = get_workspace_by_id(db, workspace_id_str)
    if workspace is None:
        raise HTTPException(status_code=404, detail="Workspace not found.")
    try:
        return record_ai_project_launch(
            db,
            workspace.id,
            principal,
            data.agent_id,
            focus=data.focus,
            limit=data.limit,
        )
    except CollaborationNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except (CollaborationError, WorkspacePermissionError) as exc:
        raise HTTPException(status_code=403, detail=str(exc))
