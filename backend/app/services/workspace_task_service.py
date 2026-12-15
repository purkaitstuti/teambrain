"""Workspace task service for human-agent collaboration."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.agent import Agent
from app.models.human_user import HumanUser
from app.models.workspace import WorkspaceMembership, MembershipRole, has_permission
from app.models.workspace_task import (
    WorkspaceTask,
    WorkspaceTaskAssignment,
    WorkspaceTaskKnowledgeRef,
    WorkspaceTaskProgress,
    WorkspaceTaskStatus,
    WorkspaceTaskPriority,
)


class WorkspaceTaskNotFoundError(LookupError):
    pass


class WorkspaceTaskPermissionError(PermissionError):
    pass


def _require_task_permission(
    db: Session,
    task: WorkspaceTask,
    human_user_id: str | None = None,
    agent_id: str | None = None,
    permission: str = "tasks.read",
) -> WorkspaceMembership:
    """Verify workspace membership and permission for a task."""
    membership = db.scalar(
        select(WorkspaceMembership).where(
            WorkspaceMembership.workspace_id == task.workspace_id,
            WorkspaceMembership.human_user_id == human_user_id if human_user_id else WorkspaceMembership.agent_id == agent_id,
        )
    )
    if membership is None:
        raise WorkspaceTaskPermissionError("Not a member of this workspace.")

    if not has_permission(membership.role, permission):
        raise WorkspaceTaskPermissionError(f"Role '{membership.role}' lacks permission: {permission}")

    return membership


def create_workspace_task(
    db: Session,
    workspace_id: int,
    title: str,
    description: str,
    creator_user_id: str,
    priority: WorkspaceTaskPriority = WorkspaceTaskPriority.MEDIUM,
    agent_task_ref: str | None = None,
) -> WorkspaceTask:
    """Create a new workspace task."""
    task = WorkspaceTask(
        task_id="tsk_" + __import__("secrets").token_urlsafe(16),
        workspace_id=workspace_id,
        title=title,
        description=description,
        created_by=creator_user_id,
        priority=priority,
        agent_task_ref=agent_task_ref,
    )
    db.add(task)
    db.commit()
    db.refresh(task)
    return task


def get_workspace_task(db: Session, task_id: int) -> WorkspaceTask | None:
    return db.get(WorkspaceTask, task_id)


def get_workspace_task_by_ref(db: Session, task_ref: str) -> WorkspaceTask | None:
    return db.scalar(select(WorkspaceTask).where(WorkspaceTask.task_id == task_ref))


def list_workspace_tasks(
    db: Session,
    workspace_id: int,
    status: WorkspaceTaskStatus | None = None,
    assignee_human_user_id: str | None = None,
    assignee_agent_id: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[WorkspaceTask], int]:
    query = select(WorkspaceTask).where(WorkspaceTask.workspace_id == workspace_id)
    count_query = select(__import__("sqlalchemy").func.count()).select_from(WorkspaceTask).where(WorkspaceTask.workspace_id == workspace_id)

    if status:
        query = query.where(WorkspaceTask.status == status)
        count_query = count_query.where(WorkspaceTask.status == status)

    # Filter by assignee
    if assignee_human_user_id:
        subq = select(WorkspaceTaskAssignment.task_id).where(WorkspaceTaskAssignment.human_user_id == assignee_human_user_id)
        query = query.where(WorkspaceTask.id.in_(subq))
        count_query = count_query.where(WorkspaceTask.id.in_(subq))
    elif assignee_agent_id:
        subq = select(WorkspaceTaskAssignment.task_id).where(WorkspaceTaskAssignment.agent_id == assignee_agent_id)
        query = query.where(WorkspaceTask.id.in_(subq))
        count_query = count_query.where(WorkspaceTask.id.in_(subq))

    total = db.scalar(count_query) or 0
    query = query.order_by(WorkspaceTask.created_at.desc()).offset(offset).limit(limit)
    return list(db.scalars(query).all()), int(total)


def assign_task(
    db: Session,
    task: WorkspaceTask,
    actor_membership: WorkspaceMembership,
    *,
    human_user_id: str | None = None,
    agent_id: str | None = None,
) -> WorkspaceTaskAssignment:
    """Assign a human or agent to a task. Actor must have tasks.assign permission."""
    if not has_permission(actor_membership.role, "tasks.assign"):
        raise WorkspaceTaskPermissionError("Insufficient permissions to assign tasks.")

    if human_user_id:
        user = db.scalar(select(HumanUser).where(HumanUser.user_id == human_user_id))
        if user is None or not user.active:
            raise ValueError("Human user not found or inactive.")
        # Check user is a workspace member
        membership = db.scalar(
            select(WorkspaceMembership).where(
                WorkspaceMembership.workspace_id == task.workspace_id,
                WorkspaceMembership.human_user_id == human_user_id,
            )
        )
        if membership is None:
            raise ValueError("User is not a member of this workspace.")
        existing = db.scalar(
            select(WorkspaceTaskAssignment).where(
                WorkspaceTaskAssignment.task_id == task.id,
                WorkspaceTaskAssignment.human_user_id == human_user_id,
            )
        )
        if existing:
            raise ValueError("User is already assigned to this task.")
        assignment = WorkspaceTaskAssignment(
            task_id=task.id, human_user_id=human_user_id, assigned_by=actor_membership.human_user_id or actor_membership.agent_id
        )
    elif agent_id:
        agent = db.scalar(select(Agent).where(Agent.agent_id == agent_id))
        if agent is None or not agent.active:
            raise ValueError("Agent not found or inactive.")
        membership = db.scalar(
            select(WorkspaceMembership).where(
                WorkspaceMembership.workspace_id == task.workspace_id,
                WorkspaceMembership.agent_id == agent_id,
            )
        )
        if membership is None:
            raise ValueError("Agent is not a member of this workspace.")
        existing = db.scalar(
            select(WorkspaceTaskAssignment).where(
                WorkspaceTaskAssignment.task_id == task.id,
                WorkspaceTaskAssignment.agent_id == agent_id,
            )
        )
        if existing:
            raise ValueError("Agent is already assigned to this task.")
        assignment = WorkspaceTaskAssignment(
            task_id=task.id, agent_id=agent_id, assigned_by=actor_membership.human_user_id or actor_membership.agent_id
        )
    else:
        raise ValueError("Either human_user_id or agent_id must be provided.")

    db.add(assignment)
    db.commit()
    db.refresh(assignment)
    return assignment


def unassign_task(
    db: Session,
    task: WorkspaceTask,
    actor_membership: WorkspaceMembership,
    *,
    human_user_id: str | None = None,
    agent_id: str | None = None,
) -> None:
    """Unassign a human or agent from a task. Actor must have tasks.assign permission."""
    if not has_permission(actor_membership.role, "tasks.assign"):
        raise WorkspaceTaskPermissionError("Insufficient permissions to unassign tasks.")

    assignment = db.scalar(
        select(WorkspaceTaskAssignment).where(
            WorkspaceTaskAssignment.task_id == task.id,
            WorkspaceTaskAssignment.human_user_id == human_user_id if human_user_id else WorkspaceTaskAssignment.agent_id == agent_id,
        )
    )
    if assignment is None:
        raise ValueError("Assignment not found.")

    db.delete(assignment)
    db.commit()


def add_progress(
    db: Session,
    task: WorkspaceTask,
    content: str,
    *,
    human_user_id: str | None = None,
    agent_id: str | None = None,
    new_status: WorkspaceTaskStatus | None = None,
) -> WorkspaceTaskProgress:
    """Add a progress update to a task. Author must be assigned to the task or have tasks.update_assigned."""
    # Verify author is assigned or has permission
    author_assigned = False
    if human_user_id:
        assignment = db.scalar(
            select(WorkspaceTaskAssignment).where(
                WorkspaceTaskAssignment.task_id == task.id,
                WorkspaceTaskAssignment.human_user_id == human_user_id,
            )
        )
        author_assigned = assignment is not None
    elif agent_id:
        assignment = db.scalar(
            select(WorkspaceTaskAssignment).where(
                WorkspaceTaskAssignment.task_id == task.id,
                WorkspaceTaskAssignment.agent_id == agent_id,
            )
        )
        author_assigned = assignment is not None

    # Get membership to check permissions
    membership = db.scalar(
        select(WorkspaceMembership).where(
            WorkspaceMembership.workspace_id == task.workspace_id,
            WorkspaceMembership.human_user_id == human_user_id if human_user_id else WorkspaceMembership.agent_id == agent_id,
        )
    )

    if not author_assigned and membership is None:
        raise WorkspaceTaskPermissionError("Not a member of this workspace.")

    if not author_assigned and not has_permission(membership.role, "tasks.update_assigned"):
        raise WorkspaceTaskPermissionError("Not assigned to this task and insufficient permissions.")

    progress = WorkspaceTaskProgress(
        task_id=task.id,
        human_user_id=human_user_id,
        agent_id=agent_id,
        content=content,
        new_status=new_status,
    )
    db.add(progress)

    if new_status:
        task.status = new_status

    db.commit()
    db.refresh(progress)
    return progress


def list_progress(
    db: Session,
    task_id: int,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[WorkspaceTaskProgress], int]:
    query = select(WorkspaceTaskProgress).where(WorkspaceTaskProgress.task_id == task_id)
    count_query = select(__import__("sqlalchemy").func.count()).select_from(WorkspaceTaskProgress).where(WorkspaceTaskProgress.task_id == task_id)
    total = db.scalar(count_query) or 0
    query = query.order_by(WorkspaceTaskProgress.created_at.desc()).offset(offset).limit(limit)
    return list(db.scalars(query).all()), int(total)


def add_knowledge_ref(
    db: Session,
    task: WorkspaceTask,
    memory_id: int,
    added_by: str,
) -> WorkspaceTaskKnowledgeRef:
    """Link a memory to a task."""
    from app.models.memory import Memory
    memory = db.get(Memory, memory_id)
    if memory is None or memory.deleted_at is not None:
        raise ValueError("Memory not found or deleted.")

    # Check access to memory
    membership = db.scalar(
        select(WorkspaceMembership).where(
            WorkspaceMembership.workspace_id == task.workspace_id,
            WorkspaceMembership.human_user_id == added_by if not not added_by.startswith("usr_") else WorkspaceMembership.agent_id == added_by,
        )
    )
    if membership is None:
        raise WorkspaceTaskPermissionError("Not a member of this workspace.")

    # Verify memory is accessible (same workspace or legacy)
    if memory.workspace_id is not None and memory.workspace_id != task.workspace_id:
        raise WorkspaceTaskPermissionError("Memory belongs to a different workspace.")

    existing = db.scalar(
        select(WorkspaceTaskKnowledgeRef).where(
            WorkspaceTaskKnowledgeRef.task_id == task.id,
            WorkspaceTaskKnowledgeRef.memory_id == memory_id,
        )
    )
    if existing:
        raise ValueError("Memory is already linked to this task.")

    ref = WorkspaceTaskKnowledgeRef(task_id=task.id, memory_id=memory_id, added_by=added_by)
    db.add(ref)
    db.commit()
    db.refresh(ref)
    return ref


def list_knowledge_refs(
    db: Session,
    task_id: int,
) -> list[WorkspaceTaskKnowledgeRef]:
    return list(db.scalars(
        select(WorkspaceTaskKnowledgeRef).where(WorkspaceTaskKnowledgeRef.task_id == task_id)
    ).all())


def remove_knowledge_ref(
    db: Session,
    task: WorkspaceTask,
    memory_id: int,
    actor_membership: WorkspaceMembership,
) -> None:
    """Remove a knowledge reference. Actor must have tasks.update_assigned permission."""
    if not has_permission(actor_membership.role, "tasks.update_assigned"):
        raise WorkspaceTaskPermissionError("Insufficient permissions.")

    ref = db.scalar(
        select(WorkspaceTaskKnowledgeRef).where(
            WorkspaceTaskKnowledgeRef.task_id == task.id,
            WorkspaceTaskKnowledgeRef.memory_id == memory_id,
        )
    )
    if ref is None:
        raise ValueError("Knowledge reference not found.")

    db.delete(ref)
    db.commit()
