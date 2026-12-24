"""Workspace task endpoints for human-agent collaboration."""

from sqlalchemy import select
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.db.database import get_db
from app.models.human_user import HumanUser
from app.models.workspace import MembershipRole, WorkspaceMembership
from app.models.workspace_task import (
    WorkspaceTask,
    WorkspaceTaskAssignment,
    WorkspaceTaskKnowledgeRef,
    WorkspaceTaskProgress,
    WorkspaceTaskPriority,
    WorkspaceTaskStatus,
)
from app.security import Principal, get_principal, require_human
from app.services.workspace_service import require_workspace_access
import app.services.workspace_service as workspace_service
from app.services.workspace_task_service import (
    WorkspaceTaskNotFoundError,
    WorkspaceTaskPermissionError,
    assign_task,
    add_knowledge_ref,
    add_progress,
    create_workspace_task,
    get_workspace_task,
    get_workspace_task_by_ref,
    list_knowledge_refs,
    list_progress,
    list_workspace_tasks,
    remove_knowledge_ref,
    unassign_task,
)

router = APIRouter(prefix="/api/workspaces", tags=["Workspace Tasks"])


class WorkspaceTaskCreate(BaseModel):
    title: str = Field(min_length=1, max_length=500)
    description: str = Field(default="", max_length=5000)
    priority: WorkspaceTaskPriority = WorkspaceTaskPriority.MEDIUM
    agent_task_ref: str | None = None


class WorkspaceTaskUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=500)
    description: str | None = Field(default=None, max_length=5000)
    status: WorkspaceTaskStatus | None = None
    priority: WorkspaceTaskPriority | None = None


class TaskAssignmentCreate(BaseModel):
    human_user_id: str | None = None
    agent_id: str | None = None


class ProgressCreate(BaseModel):
    content: str = Field(min_length=1, max_length=5000)
    new_status: WorkspaceTaskStatus | None = None


class KnowledgeRefCreate(BaseModel):
    memory_id: int


def _task_to_dict(task: WorkspaceTask, db: Session, include_details: bool = False, principal=None) -> dict:
    result = {
        "id": task.id,
        "task_id": task.task_id,
        "workspace_id": task.workspace_id,
        "title": task.title,
        "description": task.description,
        "created_by": task.created_by,
        "status": task.status,
        "priority": task.priority,
        "agent_task_ref": task.agent_task_ref,
        "created_at": task.created_at.timestamp() if task.created_at else None,
        "updated_at": task.updated_at.timestamp() if task.updated_at else None,
    }
    if include_details:
        # Assignments
        assignments = db.scalars(
            select(WorkspaceTaskAssignment).where(WorkspaceTaskAssignment.task_id == task.id)
        ).all()
        result["assignments"] = [_assignment_to_dict(a, db) for a in assignments]
        # Progress
        progress = db.scalars(
            select(WorkspaceTaskProgress).where(WorkspaceTaskProgress.task_id == task.id)
        ).all()
        result["progress"] = [_progress_to_dict(p, db) for p in progress]
        # Knowledge refs
        refs = db.scalars(
            select(WorkspaceTaskKnowledgeRef).where(WorkspaceTaskKnowledgeRef.task_id == task.id)
        ).all()
        result["knowledge_refs"] = [entry for r in refs if (entry := _knowledge_ref_to_dict(r, db, principal)) is not None]
    return result


def _assignment_to_dict(assignment: WorkspaceTaskAssignment, db: Session) -> dict:
    identity = {}
    if assignment.human_user_id:
        user = db.scalar(select(HumanUser).where(HumanUser.user_id == assignment.human_user_id))
        if user:
            identity = {"kind": "human", "user_id": user.user_id, "email": user.email, "name": user.name}
    elif assignment.agent_id:
        from app.repositories import agent_repository
        agent = agent_repository.get_by_agent_id(db, assignment.agent_id)
        if agent:
            identity = {"kind": "agent", "agent_id": agent.agent_id, "name": agent.name, "type": agent.type}
    return {
        "id": assignment.id,
        "task_id": assignment.task_id,
        "assigned_by": assignment.assigned_by,
        "assigned_at": assignment.assigned_at.timestamp() if assignment.assigned_at else None,
        "identity": identity,
    }


def _progress_to_dict(progress: WorkspaceTaskProgress, db: Session) -> dict:
    author = {}
    if progress.human_user_id:
        user = db.scalar(select(HumanUser).where(HumanUser.user_id == progress.human_user_id))
        if user:
            author = {"kind": "human", "user_id": user.user_id, "name": user.name}
    elif progress.agent_id:
        from app.repositories import agent_repository
        agent = agent_repository.get_by_agent_id(db, progress.agent_id)
        if agent:
            author = {"kind": "agent", "agent_id": agent.agent_id, "name": agent.name}
    return {
        "id": progress.id,
        "task_id": progress.task_id,
        "content": progress.content,
        "new_status": progress.new_status,
        "created_at": progress.created_at.timestamp() if progress.created_at else None,
        "author": author,
    }


def _knowledge_ref_to_dict(ref: WorkspaceTaskKnowledgeRef, db: Session, principal=None) -> dict | None:
    from app.services import memory_service
    try:
        memory = memory_service.get_memory_detail(db, ref.memory_id, principal=principal)
    except memory_service.MemoryNotFoundError:
        return None
    return {
        "id": ref.id,
        "task_id": ref.task_id,
        "memory_id": ref.memory_id,
        "added_by": ref.added_by,
        "added_at": ref.added_at.timestamp() if ref.added_at else None,
        "memory": memory,
    }


@router.post("/{workspace_id_str}/tasks")
def create_task(
    workspace_id_str: str,
    data: WorkspaceTaskCreate,
    principal: Principal = Depends(require_human),
    db: Session = Depends(get_db),
):
    workspace = workspace_service.get_workspace_by_id(db, workspace_id_str)
    if workspace is None:
        raise HTTPException(status_code=404, detail="Workspace not found.")

    try:
        membership = require_workspace_access(db, workspace.id, human_user_id=principal.human.user_id, permission="tasks.create")
    except Exception as e:
        raise HTTPException(status_code=403, detail=str(e))

    task = create_workspace_task(
        db,
        workspace.id,
        data.title,
        data.description,
        principal.human.user_id,
        data.priority,
        data.agent_task_ref,
    )
    return _task_to_dict(task, db)


@router.get("/{workspace_id_str}/tasks")
def list_tasks(
    workspace_id_str: str,
    status: WorkspaceTaskStatus | None = None,
    assignee_human_user_id: str | None = None,
    assignee_agent_id: str | None = None,
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    principal: Principal = Depends(require_human),
    db: Session = Depends(get_db),
):
    workspace = workspace_service.get_workspace_by_id(db, workspace_id_str)
    if workspace is None:
        raise HTTPException(status_code=404, detail="Workspace not found.")

    try:
        membership = require_workspace_access(db, workspace.id, human_user_id=principal.human.user_id, permission="tasks.read")
    except Exception as e:
        raise HTTPException(status_code=403, detail=str(e))

    tasks, total = list_workspace_tasks(
        db, workspace.id, status, assignee_human_user_id, assignee_agent_id, limit, offset
    )
    return {
        "tasks": [_task_to_dict(t, db) for t in tasks],
        "total": total,
        "limit": limit,
        "offset": offset,
    }


@router.get("/{workspace_id_str}/tasks/{task_id}")
def get_task(
    workspace_id_str: str,
    task_id: int,
    principal: Principal = Depends(require_human),
    db: Session = Depends(get_db),
):
    workspace = workspace_service.get_workspace_by_id(db, workspace_id_str)
    if workspace is None:
        raise HTTPException(status_code=404, detail="Workspace not found.")

    try:
        membership = require_workspace_access(db, workspace.id, human_user_id=principal.human.user_id, permission="tasks.read")
    except Exception as e:
        raise HTTPException(status_code=403, detail=str(e))

    task = get_workspace_task(db, task_id)
    if task is None or task.workspace_id != workspace.id:
        raise HTTPException(status_code=404, detail="Task not found.")

    return _task_to_dict(task, db, include_details=True, principal=principal)


@router.patch("/{workspace_id_str}/tasks/{task_id}")
def update_task(
    workspace_id_str: str,
    task_id: int,
    data: WorkspaceTaskUpdate,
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

    task = get_workspace_task(db, task_id)
    if task is None or task.workspace_id != workspace.id:
        raise HTTPException(status_code=404, detail="Task not found.")

    # Check permissions: creator, assignee, or admin/owner
    is_creator = task.created_by == principal.human.user_id
    is_assigned = db.scalar(
        select(WorkspaceTaskAssignment).where(
            WorkspaceTaskAssignment.task_id == task.id,
            WorkspaceTaskAssignment.human_user_id == principal.human.user_id,
        )
    ) is not None

    if not is_creator and not is_assigned and not has_permission(membership.role, "tasks.update_assigned"):
        raise HTTPException(status_code=403, detail="Insufficient permissions to update this task.")

    if data.title is not None:
        task.title = data.title
    if data.description is not None:
        task.description = data.description
    if data.status is not None:
        task.status = data.status
    if data.priority is not None:
        task.priority = data.priority

    db.commit()
    db.refresh(task)
    return _task_to_dict(task, db)


@router.post("/{workspace_id_str}/tasks/{task_id}/assign")
def assign_task_endpoint(
    workspace_id_str: str,
    task_id: int,
    data: TaskAssignmentCreate,
    principal: Principal = Depends(require_human),
    db: Session = Depends(get_db),
):
    workspace = workspace_service.get_workspace_by_id(db, workspace_id_str)
    if workspace is None:
        raise HTTPException(status_code=404, detail="Workspace not found.")

    try:
        membership = require_workspace_access(db, workspace.id, human_user_id=principal.human.user_id, permission="tasks.assign")
    except Exception as e:
        raise HTTPException(status_code=403, detail=str(e))

    task = get_workspace_task(db, task_id)
    if task is None or task.workspace_id != workspace.id:
        raise HTTPException(status_code=404, detail="Task not found.")

    if not data.human_user_id and not data.agent_id:
        raise HTTPException(status_code=400, detail="Either human_user_id or agent_id required.")

    try:
        assignment = assign_task(
            db, task, membership, human_user_id=data.human_user_id, agent_id=data.agent_id
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except WorkspaceTaskPermissionError as e:
        raise HTTPException(status_code=403, detail=str(e))

    return _assignment_to_dict(assignment, db)


@router.delete("/{workspace_id_str}/tasks/{task_id}/assign")
def unassign_task_endpoint(
    workspace_id_str: str,
    task_id: int,
    human_user_id: str | None = Query(default=None),
    agent_id: str | None = Query(default=None),
    principal: Principal = Depends(require_human),
    db: Session = Depends(get_db),
):
    workspace = workspace_service.get_workspace_by_id(db, workspace_id_str)
    if workspace is None:
        raise HTTPException(status_code=404, detail="Workspace not found.")

    try:
        membership = require_workspace_access(db, workspace.id, human_user_id=principal.human.user_id, permission="tasks.assign")
    except Exception as e:
        raise HTTPException(status_code=403, detail=str(e))

    task = get_workspace_task(db, task_id)
    if task is None or task.workspace_id != workspace.id:
        raise HTTPException(status_code=404, detail="Task not found.")

    if not human_user_id and not agent_id:
        raise HTTPException(status_code=400, detail="Either human_user_id or agent_id required.")

    try:
        unassign_task(db, task, membership, human_user_id=human_user_id, agent_id=agent_id)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except WorkspaceTaskPermissionError as e:
        raise HTTPException(status_code=403, detail=str(e))

    return {"status": "unassigned"}


@router.post("/{workspace_id_str}/tasks/{task_id}/progress")
def add_progress_endpoint(
    workspace_id_str: str,
    task_id: int,
    data: ProgressCreate,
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

    task = get_workspace_task(db, task_id)
    if task is None or task.workspace_id != workspace.id:
        raise HTTPException(status_code=404, detail="Task not found.")

    try:
        progress = add_progress(
            db, task, data.content, human_user_id=principal.human.user_id, new_status=data.new_status
        )
    except WorkspaceTaskPermissionError as e:
        raise HTTPException(status_code=403, detail=str(e))

    return _progress_to_dict(progress, db)


@router.get("/{workspace_id_str}/tasks/{task_id}/progress")
def list_progress_endpoint(
    workspace_id_str: str,
    task_id: int,
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    principal: Principal = Depends(require_human),
    db: Session = Depends(get_db),
):
    workspace = workspace_service.get_workspace_by_id(db, workspace_id_str)
    if workspace is None:
        raise HTTPException(status_code=404, detail="Workspace not found.")

    try:
        membership = require_workspace_access(db, workspace.id, human_user_id=principal.human.user_id, permission="tasks.read")
    except Exception as e:
        raise HTTPException(status_code=403, detail=str(e))

    task = get_workspace_task(db, task_id)
    if task is None or task.workspace_id != workspace.id:
        raise HTTPException(status_code=404, detail="Task not found.")

    progress, total = list_progress(db, task.id, limit, offset)
    return {"progress": [_progress_to_dict(p, db) for p in progress], "total": total}


@router.post("/{workspace_id_str}/tasks/{task_id}/knowledge")
def add_knowledge_ref_endpoint(
    workspace_id_str: str,
    task_id: int,
    data: KnowledgeRefCreate,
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

    task = get_workspace_task(db, task_id)
    if task is None or task.workspace_id != workspace.id:
        raise HTTPException(status_code=404, detail="Task not found.")

    from app.services import memory_service
    record = memory_service.resolve_memory(db, data.memory_id)
    if record is None or not memory_service._retrievable(record) or not workspace_service.can_access_memory(db, record, principal=principal):
        raise HTTPException(status_code=404, detail="Memory not found.")
    try:
        ref = add_knowledge_ref(db, task, data.memory_id, principal.human.user_id)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except WorkspaceTaskPermissionError as e:
        raise HTTPException(status_code=403, detail=str(e))

    return _knowledge_ref_to_dict(ref, db, principal)


@router.get("/{workspace_id_str}/tasks/{task_id}/knowledge")
def list_knowledge_refs_endpoint(
    workspace_id_str: str,
    task_id: int,
    principal: Principal = Depends(require_human),
    db: Session = Depends(get_db),
):
    workspace = workspace_service.get_workspace_by_id(db, workspace_id_str)
    if workspace is None:
        raise HTTPException(status_code=404, detail="Workspace not found.")

    try:
        membership = require_workspace_access(db, workspace.id, human_user_id=principal.human.user_id, permission="tasks.read")
    except Exception as e:
        raise HTTPException(status_code=403, detail=str(e))

    task = get_workspace_task(db, task_id)
    if task is None or task.workspace_id != workspace.id:
        raise HTTPException(status_code=404, detail="Task not found.")

    refs = list_knowledge_refs(db, task.id)
    return {"knowledge_refs": [entry for r in refs if (entry := _knowledge_ref_to_dict(r, db, principal)) is not None]}


@router.delete("/{workspace_id_str}/tasks/{task_id}/knowledge/{memory_id}")
def remove_knowledge_ref_endpoint(
    workspace_id_str: str,
    task_id: int,
    memory_id: int,
    principal: Principal = Depends(require_human),
    db: Session = Depends(get_db),
):
    workspace = workspace_service.get_workspace_by_id(db, workspace_id_str)
    if workspace is None:
        raise HTTPException(status_code=404, detail="Workspace not found.")

    try:
        membership = require_workspace_access(db, workspace.id, human_user_id=principal.human.user_id, permission="tasks.update_assigned")
    except Exception as e:
        raise HTTPException(status_code=403, detail=str(e))

    task = get_workspace_task(db, task_id)
    if task is None or task.workspace_id != workspace.id:
        raise HTTPException(status_code=404, detail="Task not found.")

    try:
        remove_knowledge_ref(db, task, memory_id, membership)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except WorkspaceTaskPermissionError as e:
        raise HTTPException(status_code=403, detail=str(e))

    return {"status": "removed"}
