"""AI collaboration orchestration service.

Coordinates autonomous AI-to-AI collaboration runs across multiple providers
(OpenAI, Anthropic). A run progresses through workflow stages
(planning -> execution -> review -> memory save -> human approval -> completed),
assigning tasks to agents, invoking provider APIs, delivering results, and
optionally saving approved output to shared project memory.

Provider API keys are never exposed to the frontend; they are resolved
server-side from environment variables via :data:`get_registry()`.
"""

from __future__ import annotations

from typing import Any
from uuid import uuid4

from sqlalchemy import false, func, select
from sqlalchemy.orm import Session

from app.models import (
    CollaborationRun,
    CollaborationRunAssignment,
    CollaborationRunStatus,
    CollaborationStage,
)
from app.models.agent import utcnow
from app.repositories.agent_repository import get_by_agent_id as agent_repository_get_by_agent_id
from app.services.workspace_service import (
    WorkspaceNotFoundError,
    WorkspacePermissionError,
    get_membership,
    get_workspace,
    require_workspace_access,
)
from app.services.ai_providers import get_registry
from app.services.ai_providers.base import AIProviderError


class OrchestrationError(Exception):
    """Raised when an orchestration operation fails due to business logic."""


class OrchestrationNotFoundError(LookupError):
    """Raised when an orchestration resource is not found."""


class ProviderNotConfiguredError(OrchestrationError):
    """Raised when the requested provider is not configured."""


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

def _run_to_dict(run: CollaborationRun, db: Session) -> dict[str, Any]:
    """Serialize a collaboration run for API responses."""
    created_by = None
    if run.created_by_agent_id:
        agent = agent_repository_get_by_agent_id(db, run.created_by_agent_id)
        if agent:
            created_by = {"kind": "agent", "agent_id": agent.agent_id, "name": agent.name, "type": agent.type}
    current = None
    if run.current_agent_id:
        agent = agent_repository_get_by_agent_id(db, run.current_agent_id)
        if agent:
            current = {"kind": "agent", "agent_id": agent.agent_id, "name": agent.name, "type": agent.type}

    return {
        "id": run.id,
        "run_id": run.run_id,
        "workspace_id": run.workspace_id,
        "title": run.title,
        "description": run.description,
        "status": run.status,
        "stage": run.stage,
        "created_by": created_by,
        "current_agent": current,
        "max_turns": run.max_turns,
        "current_turn": run.current_turn,
        "human_approval_required": run.human_approval_required,
        "human_approved": run.human_approved,
        "context_summary": run.context_summary,
        "result_summary": run.result_summary,
        "usage_summary": run.usage_summary or {},
        "error_message": run.error_message,
        "result_memory_id": run.result_memory_id,
        "created_at": run.created_at.timestamp() if run.created_at else None,
        "updated_at": run.updated_at.timestamp() if run.updated_at else None,
        "started_at": run.started_at.timestamp() if run.started_at else None,
        "completed_at": run.completed_at.timestamp() if run.completed_at else None,
    }


def _assignment_to_dict(assignment, db: Session) -> dict[str, Any]:
    """Serialize a collaboration run assignment for API responses."""
    agent = agent_repository_get_by_agent_id(db, assignment.agent_id) if assignment.agent_id else None
    return {
        "id": assignment.id,
        "run_id": assignment.run_id,
        "agent_id": assignment.agent_id,
        "agent_name": agent.name if agent else None,
        "agent_type": agent.type if agent else None,
        "provider_name": assignment.provider_name,
        "task_prompt": assignment.task_prompt,
        "system_prompt": assignment.system_prompt,
        "status": assignment.status,
        "result_text": assignment.result_text,
        "finish_reason": assignment.finish_reason,
        "usage": assignment.usage or {},
        "error_message": assignment.error_message,
        "turn_number": assignment.turn_number,
        "created_at": assignment.created_at.timestamp() if assignment.created_at else None,
        "updated_at": assignment.updated_at.timestamp() if assignment.updated_at else None,
        "started_at": assignment.started_at.timestamp() if assignment.started_at else None,
        "completed_at": assignment.completed_at.timestamp() if assignment.completed_at else None,
    }


def _merge_usage(existing: dict, provider: str, usage: dict) -> dict:
    """Merge provider usage into a run's usage_summary, keyed by provider."""
    merged = dict(existing)
    provider_usage = merged.get(provider, {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0, "calls": 0})
    provider_usage["prompt_tokens"] = int(provider_usage.get("prompt_tokens", 0)) + int(usage.get("prompt_tokens", 0))
    provider_usage["completion_tokens"] = int(provider_usage.get("completion_tokens", 0)) + int(usage.get("completion_tokens", 0))
    provider_usage["total_tokens"] = int(provider_usage.get("total_tokens", 0)) + int(usage.get("total_tokens", 0))
    provider_usage["calls"] = int(provider_usage.get("calls", 0)) + 1
    merged[provider] = provider_usage
    return merged


# ---------------------------------------------------------------------------
# Run lifecycle
# ---------------------------------------------------------------------------

def start_collaboration_run(
    db: Session,
    principal: Principal,
    workspace_id: int,
    title: str,
    description: str = "",
    *,
    max_turns: int = 6,
    human_approval_required: bool = False,
) -> dict[str, Any]:
    """Create a new collaboration run in a workspace.

    Only agents or humans with ``collaboration.write`` permission on the
    workspace may start a run. The run begins in the ``planning`` stage with
    status ``pending``.
    """
    workspace = get_workspace(db, workspace_id)
    if workspace is None:
        raise OrchestrationNotFoundError("Workspace not found.")

    if principal.is_agent:
        actor_agent_id = principal.agent_id
        from app.services.workspace_service import require_workspace_access

        require_workspace_access(
            db, workspace_id, agent_id=actor_agent_id, permission="collaboration.write"
        )
        actor_kind = "agent"
    elif principal.is_human:
        actor_agent_id = None
        from app.services.workspace_service import require_workspace_access

        require_workspace_access(
            db, workspace_id, human_user_id=principal.human_user_id, permission="collaboration.write"
        )
        actor_kind = "human"
    else:
        raise OrchestrationError("Authentication required.")

    if max_turns < 1 or max_turns > 50:
        raise OrchestrationError("max_turns must be between 1 and 50.")

    run_id = f"run-{uuid4().hex[:12]}"
    run = CollaborationRun(
        run_id=run_id,
        workspace_id=workspace_id,
        title=title,
        description=description,
        status=CollaborationRunStatus.PENDING,
        stage=CollaborationStage.PLANNING,
        created_by_agent_id=actor_agent_id,
        current_agent_id=None,
        max_turns=max_turns,
        current_turn=0,
        human_approval_required=human_approval_required,
        human_approved=False,
        usage_summary={},
    )
    db.add(run)
    db.commit()
    db.refresh(run)

    # Emit activity event
    try:
        notification_service.emit_activity(
            db,
            workspace_id=workspace_id,
            event_type="collaboration_run_started",
            actor_id=actor_agent_id or principal.human_user_id or "",
            actor_kind=actor_kind,
            title="Collaboration run started",
            description=f"{title}: {description[:200]}",
            extra_data={"run_id": run_id, "stage": run.stage, "status": run.status},
        )
    except Exception:
        pass

    return _run_to_dict(run, db)


def get_collaboration_run(db: Session, principal: Principal, run_id: str) -> dict[str, Any]:
    """Get a collaboration run by run_id, enforcing workspace access."""
    run = db.scalar(select(CollaborationRun).where(CollaborationRun.run_id == run_id))
    if run is None:
        raise OrchestrationNotFoundError("Collaboration run not found.")

    from app.services.workspace_service import require_workspace_access

    if principal.is_agent:
        require_workspace_access(
            db, run.workspace_id, agent_id=principal.agent_id, permission="collaboration.read"
        )
    elif principal.is_human:
        require_workspace_access(
            db, run.workspace_id, human_user_id=principal.human_user_id, permission="collaboration.read"
        )
    elif principal.can_administer:
        pass
    else:
        raise OrchestrationError("Authentication required.")

    return _run_to_dict(run, db)


def list_collaboration_runs(
    db: Session,
    principal: Principal,
    workspace_id: int | None = None,
    status: str | None = None,
    stage: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> dict[str, Any]:
    """List collaboration runs, optionally filtered by workspace/status/stage.

    Agents see runs in workspaces where they are members. Administrators see
    all runs.
    """
    from app.services.workspace_service import require_workspace_access

    if principal.is_agent:
        agent_id = principal.agent_id
        accessible = {
            m.workspace_id
            for m in db.scalars(
                select(WorkspaceMembership).where(WorkspaceMembership.agent_id == agent_id)
            ).all()
        }
    elif principal.is_human:
        human_user_id = principal.human_user_id
        accessible = {
            m.workspace_id
            for m in db.scalars(
                select(WorkspaceMembership).where(WorkspaceMembership.human_user_id == human_user_id)
            ).all()
        }
    elif principal.can_administer:
        accessible = None  # all
    else:
        accessible = set()

    query = select(CollaborationRun)
    if accessible is not None and not accessible:
        query = query.where(false())
    elif accessible is not None:
        query = query.where(CollaborationRun.workspace_id.in_(accessible))
    if workspace_id is not None:
        if accessible is not None and workspace_id not in accessible:
            return {"runs": [], "total": 0, "limit": limit, "offset": offset}
        query = query.where(CollaborationRun.workspace_id == workspace_id)
    if status is not None:
        query = query.where(CollaborationRun.status == status)
    if stage is not None:
        query = query.where(CollaborationRun.stage == stage)

    query = query.order_by(CollaborationRun.created_at.desc()).offset(offset).limit(limit)
    runs = list(db.scalars(query).all())

    total_query = select(func.count()).select_from(CollaborationRun)
    if accessible is not None and not accessible:
        total_query = total_query.where(false())
    elif accessible is not None:
        total_query = total_query.where(CollaborationRun.workspace_id.in_(accessible))
    if workspace_id is not None:
        total_query = total_query.where(CollaborationRun.workspace_id == workspace_id)
    if status is not None:
        total_query = total_query.where(CollaborationRun.status == status)
    if stage is not None:
        total_query = total_query.where(CollaborationRun.stage == stage)
    total = db.scalar(total_query) or 0

    return {
        "runs": [_run_to_dict(r, db) for r in runs],
        "total": total,
        "limit": limit,
        "offset": offset,
    }


# ---------------------------------------------------------------------------
# Task assignment
# ---------------------------------------------------------------------------

def assign_agent_task(
    db: Session,
    principal: Principal,
    run_id: str,
    agent_id: str,
    provider_name: str,
    task_prompt: str,
    *,
    system_prompt: str | None = None,
    turn_number: int = 1,
) -> dict[str, Any]:
    """Assign a task to a specific agent/provider within a run.

    The caller must have ``collaboration.write`` access to the run's workspace.
    The agent must be an active member of the workspace. The provider must be
    configured in the provider registry. On success the run stage advances to
    ``execution`` (if not already past it) and ``current_agent`` is set.
    """
    run = db.scalar(select(CollaborationRun).where(CollaborationRun.run_id == run_id))
    if run is None:
        raise OrchestrationNotFoundError("Collaboration run not found.")

    from app.services.workspace_service import require_workspace_access

    if principal.is_agent:
        actor_agent_id = principal.agent_id
        require_workspace_access(
            db, run.workspace_id, agent_id=actor_agent_id, permission="collaboration.write"
        )
    elif principal.is_human:
        require_workspace_access(
            db, run.workspace_id, human_user_id=principal.human_user_id, permission="collaboration.write"
        )
    else:
        raise OrchestrationError("Authentication required.")

    if run.is_terminal():
        raise OrchestrationError(f"Cannot assign tasks to a terminal run (status={run.status}).")

    agent = agent_repository_get_by_agent_id(db, agent_id)
    if agent is None or not agent.active:
        raise OrchestrationError("Agent not found or inactive.")
    if get_membership(db, run.workspace_id, agent_id=agent_id) is None:
        raise OrchestrationError("Agent is not a member of this workspace.")

    # Verify the provider is configured (without exposing the API key)
    try:
        get_registry().get(provider_name)
    except KeyError:
        raise ProviderNotConfiguredError(f"Provider not configured: {provider_name}")

    if turn_number < 1:
        turn_number = 1

    assignment = CollaborationRunAssignment(
        run_id=run.id,
        agent_id=agent_id,
        provider_name=provider_name,
        task_prompt=task_prompt,
        system_prompt=system_prompt,
        status="pending",
        turn_number=turn_number,
    )
    db.add(assignment)
    db.flush()

    # Advance run stage to execution if still in planning
    if run.stage == CollaborationStage.PLANNING.value:
        run.stage = CollaborationStage.EXECUTION.value
        run.current_agent_id = agent_id
        run.status = CollaborationRunStatus.RUNNING.value
        if run.started_at is None:
            run.started_at = utcnow()
    run.current_turn = max(run.current_turn, turn_number)
    run.updated_at = utcnow()

    db.commit()
    db.refresh(assignment)

    return _assignment_to_dict(assignment, db)


# ---------------------------------------------------------------------------
# Provider invocation (async)
# ---------------------------------------------------------------------------

async def invoke_provider_task(
    db: Session,
    run_id: str,
    assignment_id: int,
) -> dict[str, Any]:
    """Invoke the configured provider for one assignment and persist the result.

    This is an async method because provider calls use httpx. It marks the
    assignment as running, calls the provider, then persists the result or
    error. Usage is recorded on the run.
    """
    run = db.scalar(select(CollaborationRun).where(CollaborationRun.run_id == run_id))
    if run is None:
        raise OrchestrationNotFoundError("Collaboration run not found.")

    assignment = db.get(CollaborationRunAssignment, assignment_id)
    if assignment is None or assignment.run_id != run.id:
        raise OrchestrationNotFoundError("Assignment not found.")

    if assignment.status != "pending":
        raise OrchestrationError(f"Assignment already {assignment.status}.")

    try:
        provider = get_registry().get(assignment.provider_name)
    except KeyError:
        assignment.status = "failed"
        assignment.error_message = f"Provider not configured: {assignment.provider_name}"
        assignment.completed_at = utcnow()
        run.updated_at = utcnow()
        db.commit()
        raise ProviderNotConfiguredError(assignment.error_message)

    assignment.status = "running"
    assignment.started_at = utcnow()
    run.current_agent_id = assignment.agent_id
    run.updated_at = utcnow()
    db.commit()

    messages: list[dict[str, str]] = [
        {"role": "user", "content": assignment.task_prompt},
    ]

    try:
        result = await provider.invoke(
            messages,
            system_prompt=assignment.system_prompt,
        )

        assignment.status = "completed"
        assignment.result_text = result.text
        assignment.finish_reason = result.finish_reason
        assignment.usage = result.usage or {}
        assignment.completed_at = utcnow()
        run.updated_at = utcnow()

        # Record usage on the run
        run.usage_summary = _merge_usage(run.usage_summary or {}, assignment.provider_name, result.usage or {})

        db.commit()
        db.refresh(assignment)

        # Emit activity event
        try:
            notification_service.emit_activity(
                db,
                workspace_id=run.workspace_id,
                event_type="collaboration_agent_completed",
                actor_id=assignment.agent_id,
                actor_kind="agent",
                title="Agent task completed",
                description=f"{run.title}: provider={assignment.provider_name}",
                extra_data={
                    "run_id": run_id,
                    "assignment_id": assignment.id,
                    "provider": assignment.provider_name,
                    "finish_reason": result.finish_reason,
                },
            )
        except Exception:
            pass

        return _assignment_to_dict(assignment, db)

    except AIProviderError as error:
        assignment.status = "failed"
        assignment.error_message = str(error)
        assignment.completed_at = utcnow()
        run.updated_at = utcnow()
        db.commit()
        raise OrchestrationError(f"Provider invocation failed: {error}")
    except Exception as error:  # network, timeout, unexpected
        assignment.status = "failed"
        assignment.error_message = f"{type(error).__name__}: {error}"
        assignment.completed_at = utcnow()
        run.updated_at = utcnow()
        db.commit()
        raise OrchestrationError(f"Provider invocation failed: {error}")


# ---------------------------------------------------------------------------
# Result delivery / review
# ---------------------------------------------------------------------------

def deliver_agent_result(
    db: Session,
    principal: Principal,
    run_id: str,
    assignment_id: int,
    result_text: str,
    *,
    finish_reason: str | None = None,
) -> dict[str, Any]:
    """Manually deliver an agent result (e.g. from an out-of-band agent).

    The caller must be the assigned agent or have workspace write access.
    Updates the assignment and advances usage.
    """
    run = db.scalar(select(CollaborationRun).where(CollaborationRun.run_id == run_id))
    if run is None:
        raise OrchestrationNotFoundError("Collaboration run not found.")

    assignment = db.get(CollaborationRunAssignment, assignment_id)
    if assignment is None or assignment.run_id != run.id:
        raise OrchestrationNotFoundError("Assignment not found.")

    from app.services.workspace_service import require_workspace_access

    if principal.is_agent:
        actor_agent_id = principal.agent_id
        if assignment.agent_id != actor_agent_id:
            # Allow only the assigned agent or a workspace admin/owner to deliver
            require_workspace_access(
                db, run.workspace_id, agent_id=actor_agent_id, permission="collaboration.write"
            )
    elif principal.is_human:
        require_workspace_access(
            db, run.workspace_id, human_user_id=principal.human_user_id, permission="collaboration.write"
        )
    else:
        raise OrchestrationError("Authentication required.")

    if assignment.status == "completed":
        raise OrchestrationError("Assignment already completed.")

    assignment.status = "completed"
    assignment.result_text = result_text
    assignment.finish_reason = finish_reason
    assignment.completed_at = utcnow()
    run.updated_at = utcnow()
    db.commit()
    db.refresh(assignment)

    return _assignment_to_dict(assignment, db)


def request_agent_review(
    db: Session,
    principal: Principal,
    run_id: str,
    reviewer_agent_id: str,
    review_prompt: str,
) -> dict[str, Any]:
    """Request a review of the current run state from another agent.

    Creates a review assignment in the ``review`` stage. The reviewer must be
    a workspace member. Advances the run stage to ``review``.
    """
    run = db.scalar(select(CollaborationRun).where(CollaborationRun.run_id == run_id))
    if run is None:
        raise OrchestrationNotFoundError("Collaboration run not found.")

    from app.services.workspace_service import require_workspace_access

    if principal.is_agent:
        actor_agent_id = principal.agent_id
        require_workspace_access(
            db, run.workspace_id, agent_id=actor_agent_id, permission="collaboration.write"
        )
    elif principal.is_human:
        require_workspace_access(
            db, run.workspace_id, human_user_id=principal.human_user_id, permission="collaboration.write"
        )
    else:
        raise OrchestrationError("Authentication required.")

    if run.is_terminal():
        raise OrchestrationError(f"Cannot review a terminal run (status={run.status}).")

    reviewer = agent_repository_get_by_agent_id(db, reviewer_agent_id)
    if reviewer is None or not reviewer.active:
        raise OrchestrationError("Reviewer agent not found or inactive.")
    if get_membership(db, run.workspace_id, agent_id=reviewer_agent_id) is None:
        raise OrchestrationError("Reviewer agent is not a member of this workspace.")

    # Advance stage to review
    run.stage = CollaborationStage.REVIEW.value
    run.current_agent_id = reviewer_agent_id
    run.current_turn = run.current_turn + 1
    run.updated_at = utcnow()

    # Determine provider for the reviewer (default: try to use same provider as
    # the last completed assignment, else first configured provider)
    last_assignment = db.scalars(
        select(CollaborationRunAssignment)
        .where(CollaborationRunAssignment.run_id == run.id)
        .order_by(CollaborationRunAssignment.id.desc())
    ).first()
    provider_name = last_assignment.provider_name if last_assignment else (
        get_registry().names()[0] if get_registry().names() else "openai"
    )

    assignment = CollaborationRunAssignment(
        run_id=run.id,
        agent_id=reviewer_agent_id,
        provider_name=provider_name,
        task_prompt=review_prompt,
        system_prompt=None,
        status="pending",
        turn_number=run.current_turn,
    )
    db.add(assignment)
    db.commit()
    db.refresh(assignment)

    return _assignment_to_dict(assignment, db)


# ---------------------------------------------------------------------------
# Stage advancement / completion
# ---------------------------------------------------------------------------

def continue_collaboration(
    db: Session,
    principal: Principal,
    run_id: str,
    next_stage: str,
) -> dict[str, Any]:
    """Advance the run to the next workflow stage.

    Validates the stage transition against RUN_STAGE_TRANSITIONS. Only a
    workspace member with write access may advance stages.
    """
    run = db.scalar(select(CollaborationRun).where(CollaborationRun.run_id == run_id))
    if run is None:
        raise OrchestrationNotFoundError("Collaboration run not found.")

    from app.services.workspace_service import require_workspace_access

    if principal.is_agent:
        actor_agent_id = principal.agent_id
        require_workspace_access(
            db, run.workspace_id, agent_id=actor_agent_id, permission="collaboration.write"
        )
    elif principal.is_human:
        require_workspace_access(
            db, run.workspace_id, human_user_id=principal.human_user_id, permission="collaboration.write"
        )
    else:
        raise OrchestrationError("Authentication required.")

    if run.is_terminal():
        raise OrchestrationError(f"Cannot advance a terminal run (status={run.status}).")

    if not run.can_transition_stage(next_stage):
        raise OrchestrationError(
            f"Invalid stage transition: {run.stage} -> {next_stage}."
        )

    run.stage = next_stage
    run.updated_at = utcnow()
    if next_stage == CollaborationStage.COMPLETED.value:
        run.status = CollaborationRunStatus.COMPLETED.value
        run.completed_at = utcnow()
    elif next_stage == CollaborationStage.HUMAN_APPROVAL.value:
        run.status = CollaborationRunStatus.PAUSED.value

    db.commit()
    db.refresh(run)

    return _run_to_dict(run, db)


def complete_collaboration_run(
    db: Session,
    principal: Principal,
    run_id: str,
) -> dict[str, Any]:
    """Mark a run as completed.

    Requires human approval if ``human_approval_required`` is True and not yet
    approved. Saves the result to shared memory if a result_summary exists.
    """
    run = db.scalar(select(CollaborationRun).where(CollaborationRun.run_id == run_id))
    if run is None:
        raise OrchestrationNotFoundError("Collaboration run not found.")

    from app.services.workspace_service import require_workspace_access

    if principal.is_agent:
        actor_agent_id = principal.agent_id
        require_workspace_access(
            db, run.workspace_id, agent_id=actor_agent_id, permission="collaboration.write"
        )
    elif principal.is_human:
        require_workspace_access(
            db, run.workspace_id, human_user_id=principal.human_user_id, permission="collaboration.write"
        )
    else:
        raise OrchestrationError("Authentication required.")

    if run.is_terminal():
        raise OrchestrationError(f"Run already terminal (status={run.status}).")

    if run.human_approval_required and not run.human_approved:
        raise OrchestrationError("Human approval required before completing this run.")

    run.status = CollaborationRunStatus.COMPLETED.value
    run.stage = CollaborationStage.COMPLETED.value
    run.completed_at = utcnow()
    run.updated_at = utcnow()
    db.commit()
    db.refresh(run)

    # Emit activity event
    try:
        notification_service.emit_activity(
            db,
            workspace_id=run.workspace_id,
            event_type="collaboration_run_completed",
            actor_id=actor_agent_id if principal.is_agent else (principal.human_user_id or ""),
            actor_kind="agent" if principal.is_agent else "human",
            title="Collaboration run completed",
            description=run.title,
            extra_data={"run_id": run_id, "result_memory_id": run.result_memory_id},
        )
    except Exception:
        pass

    return _run_to_dict(run, db)


def pause_collaboration_run(
    db: Session,
    principal: Principal,
    run_id: str,
) -> dict[str, Any]:
    """Pause a running run."""
    run = db.scalar(select(CollaborationRun).where(CollaborationRun.run_id == run_id))
    if run is None:
        raise OrchestrationNotFoundError("Collaboration run not found.")

    from app.services.workspace_service import require_workspace_access

    if principal.is_agent:
        actor_agent_id = principal.agent_id
        require_workspace_access(
            db, run.workspace_id, agent_id=actor_agent_id, permission="collaboration.write"
        )
    elif principal.is_human:
        require_workspace_access(
            db, run.workspace_id, human_user_id=principal.human_user_id, permission="collaboration.write"
        )
    else:
        raise OrchestrationError("Authentication required.")

    if run.is_terminal():
        raise OrchestrationError(f"Cannot pause a terminal run (status={run.status}).")

    run.status = CollaborationRunStatus.PAUSED.value
    run.updated_at = utcnow()
    db.commit()
    db.refresh(run)

    return _run_to_dict(run, db)


def cancel_collaboration_run(
    db: Session,
    principal: Principal,
    run_id: str,
) -> dict[str, Any]:
    """Cancel a run (cancellable unless already completed/failed)."""
    run = db.scalar(select(CollaborationRun).where(CollaborationRun.run_id == run_id))
    if run is None:
        raise OrchestrationNotFoundError("Collaboration run not found.")

    from app.services.workspace_service import require_workspace_access

    if principal.is_agent:
        actor_agent_id = principal.agent_id
        require_workspace_access(
            db, run.workspace_id, agent_id=actor_agent_id, permission="collaboration.write"
        )
    elif principal.is_human:
        require_workspace_access(
            db, run.workspace_id, human_user_id=principal.human_user_id, permission="collaboration.write"
        )
    else:
        raise OrchestrationError("Authentication required.")

    if run.status in (CollaborationRunStatus.COMPLETED.value, CollaborationRunStatus.FAILED.value):
        raise OrchestrationError(f"Cannot cancel a {run.status} run.")

    run.status = CollaborationRunStatus.CANCELLED.value
    run.completed_at = utcnow()
    run.updated_at = utcnow()
    db.commit()
    db.refresh(run)

    return _run_to_dict(run, db)


def record_run_usage(
    db: Session,
    run_id: str,
    provider: str,
    *,
    prompt_tokens: int = 0,
    completion_tokens: int = 0,
) -> dict[str, Any]:
    """Record token usage for a provider on a run (for external/manual tracking)."""
    run = db.scalar(select(CollaborationRun).where(CollaborationRun.run_id == run_id))
    if run is None:
        raise OrchestrationNotFoundError("Collaboration run not found.")

    usage = {
        "prompt_tokens": int(prompt_tokens),
        "completion_tokens": int(completion_tokens),
        "total_tokens": int(prompt_tokens) + int(completion_tokens),
        "calls": 1,
    }
    run.usage_summary = _merge_usage(run.usage_summary or {}, provider, usage)
    run.updated_at = utcnow()
    db.commit()
    db.refresh(run)

    return _run_to_dict(run, db)


