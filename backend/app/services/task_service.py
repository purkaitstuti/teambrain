"""Task lifecycle records backing automatic knowledge capture.

A task is a lightweight record of one agent's unit of work: who owns it,
its status, capture policy and outcome counters. Lifecycle transitions
are idempotent where it matters (repeated completion returns the stored
capture results instead of creating duplicate knowledge).
"""

import uuid
from datetime import datetime, timezone

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.agent import utcnow
from app.models.agent_task import (
    TASK_CANCELLED,
    TASK_COMPLETED,
    TASK_FAILED,
    TASK_IN_PROGRESS,
    TASK_STARTED,
    TERMINAL_STATUSES,
    AgentTask,
)
from app.repositories import agent_repository


class TaskNotFoundError(LookupError):
    pass


class DuplicateTaskRefError(ValueError):
    pass


class InvalidTaskTransitionError(ValueError):
    pass


def _epoch(value: datetime | None) -> float | None:
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.timestamp()


def task_to_dict(task: AgentTask) -> dict:
    """Public task view. Deliberately excludes raw completion reports
    (only sanitized capture results are retained on the record)."""
    return {
        "id": task.id,
        "task_ref": task.task_ref,
        "agent_id": task.agent_id,
        "title": task.title,
        "description": task.description or "",
        "project": task.project,
        "status": task.status,
        "capture_enabled": bool(task.capture_enabled),
        "checkpoint_count": task.checkpoint_count,
        "captured_count": task.captured_count,
        "duplicate_count": task.duplicate_count,
        "failed_count": task.failed_count,
        "skipped_count": task.skipped_count,
        "metadata": task.extra_metadata or {},
        "started_at": _epoch(task.started_at),
        "completed_at": _epoch(task.completed_at),
        "updated_at": _epoch(task.updated_at),
        "terminal": task.status in TERMINAL_STATUSES,
    }


def resolve_agent_id(db: Session, agent_id: str) -> str:
    if agent_repository.get_by_agent_id(db, agent_id) is None:
        raise ValueError(f"Unknown agent_id: {agent_id}")
    return agent_id


def create_task(
    db: Session,
    agent_id: str,
    title: str,
    description: str = "",
    project: str | None = None,
    metadata: dict | None = None,
    task_ref: str | None = None,
    capture_enabled: bool = True,
) -> AgentTask:
    resolve_agent_id(db, agent_id)
    ref = (task_ref or "").strip() or f"task_{uuid.uuid4().hex[:16]}"
    if db.scalar(select(AgentTask).where(AgentTask.task_ref == ref)) is not None:
        raise DuplicateTaskRefError(f"Task with reference '{ref}' already exists")
    task = AgentTask(
        task_ref=ref,
        agent_id=agent_id,
        title=title,
        description=description or "",
        project=project,
        status=TASK_STARTED,
        extra_metadata=dict(metadata or {}),
        capture_enabled=bool(capture_enabled),
    )
    db.add(task)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise DuplicateTaskRefError(f"Task with reference '{ref}' already exists") from exc
    db.refresh(task)
    return task


def get_task(db: Session, task_ref: str) -> AgentTask | None:
    return db.scalar(select(AgentTask).where(AgentTask.task_ref == task_ref))


def get_task_or_raise(db: Session, task_ref: str) -> AgentTask:
    task = get_task(db, task_ref)
    if task is None:
        raise TaskNotFoundError(f"Task not found: {task_ref}")
    return task


def list_tasks(
    db: Session,
    agent_id: str | None = None,
    status: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[AgentTask], int]:
    query = select(AgentTask).order_by(AgentTask.started_at.desc(), AgentTask.id.desc())
    if agent_id:
        query = query.where(AgentTask.agent_id == agent_id)
    if status:
        query = query.where(AgentTask.status == status)
    total = len(db.scalars(query).all())
    rows = list(db.scalars(query.limit(limit).offset(offset)).all())
    return rows, total


def record_checkpoint(db: Session, task: AgentTask) -> AgentTask:
    task.checkpoint_count += 1
    if task.status == TASK_STARTED:
        task.status = TASK_IN_PROGRESS
    db.commit()
    db.refresh(task)
    return task


def claim_terminal_transition(db: Session, task: AgentTask, target_status: str) -> bool:
    """Atomically claim the terminal transition (Task 8 concurrency).

    Exactly one concurrent caller wins: the conditional UPDATE only
    applies while the task is non-terminal. The claim is committed
    immediately so other workers observe the terminal status before
    capture runs; capture itself is deduped per entry, so a resumed
    claim after a mid-capture crash does not duplicate knowledge.
    Returns True iff this caller claimed the transition.
    """
    result = db.execute(
        update(AgentTask)
        .where(AgentTask.id == task.id, AgentTask.status.notin_(TERMINAL_STATUSES))
        .values(status=target_status, completed_at=utcnow())
    )
    if result.rowcount != 1:
        db.rollback()
        return False
    db.commit()
    db.refresh(task)
    return True


def finish_task(
    db: Session,
    task: AgentTask,
    status: str,
    capture_results: list[dict] | None = None,
    extra_metadata: dict | None = None,
) -> AgentTask:
    """Move a task to a terminal status, storing sanitized capture
    results (never raw report content). Callers handle idempotent
    replay for repeated completion before reaching here."""
    task.status = status
    task.completed_at = utcnow()
    if capture_results is not None:
        task.capture_results = capture_results
    if extra_metadata:
        merged = dict(task.extra_metadata or {})
        merged.update(extra_metadata)
        task.extra_metadata = merged
    db.commit()
    db.refresh(task)
    return task


__all__ = [
    "DuplicateTaskRefError",
    "InvalidTaskTransitionError",
    "TASK_CANCELLED",
    "TASK_COMPLETED",
    "TASK_FAILED",
    "TASK_IN_PROGRESS",
    "TASK_STARTED",
    "TERMINAL_STATUSES",
    "claim_terminal_transition",
    "create_task",
    "finish_task",
    "get_task",
    "get_task_or_raise",
    "list_tasks",
    "record_checkpoint",
    "task_to_dict",
]
