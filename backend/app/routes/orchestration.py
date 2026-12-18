"""AI collaboration orchestration REST endpoints.

Coordinates autonomous AI-to-AI collaboration runs across OpenAI and
Anthropic providers. Business logic lives in
``app.services.orchestration_service``. Provider API keys are never exposed
to the frontend.
"""

from __future__ import annotations

import os

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.db.database import get_db
from app.security import Principal, get_principal
from app.services.workspace_service import WorkspaceNotFoundError, WorkspacePermissionError
from app.services.orchestration_service import (
    OrchestrationError,
    OrchestrationNotFoundError,
    ProviderNotConfiguredError,
    assign_agent_task,
    cancel_collaboration_run,
    complete_collaboration_run,
    continue_collaboration,
    deliver_agent_result,
    get_collaboration_run,
    invoke_provider_task,
    list_collaboration_runs,
    pause_collaboration_run,
    record_run_usage,
    request_agent_review,
    start_collaboration_run,
)

def _orchestration_enabled() -> bool:
    """Optional server-side provider orchestration is OFF by default.

    Normal TeamBrain collaboration goes through user-authorized MCP OAuth
    connections and never requires OpenAI/Anthropic API keys. This flag only
    gates the optional, separately-billed server-side orchestration feature.
    """
    return os.getenv("AI_ORCHESTRATION_ENABLED", "false").strip().lower() in (
        "1",
        "true",
        "yes",
    )


def require_orchestration_enabled() -> None:
    if not _orchestration_enabled():
        raise HTTPException(
            status_code=503,
            detail=(
                "AI orchestration is disabled. Set AI_ORCHESTRATION_ENABLED=true to "
                "enable optional server-side provider orchestration (requires your own "
                "OpenAI/Anthropic API keys). Normal collaboration does not need this."
            ),
        )


router = APIRouter(
    prefix="/api/orchestration",
    tags=["AI Orchestration"],
    dependencies=[Depends(require_orchestration_enabled)],
)


# ---------------------------------------------------------------------------
# Request/response schemas
# ---------------------------------------------------------------------------

class RunStart(BaseModel):
    workspace_id: int = Field(gt=0)
    title: str = Field(min_length=1, max_length=500)
    description: str = Field(default="", max_length=10000)
    max_turns: int = Field(default=6, ge=1, le=50)
    human_approval_required: bool = Field(default=False)


class AssignmentCreate(BaseModel):
    agent_id: str = Field(min_length=1, max_length=100)
    provider_name: str = Field(min_length=1, max_length=50)
    task_prompt: str = Field(min_length=1)
    system_prompt: str | None = Field(default=None, max_length=10000)
    turn_number: int = Field(default=1, ge=1)


class AssignmentInvoke(BaseModel):
    assignment_id: int = Field(gt=0)


class ResultDeliver(BaseModel):
    assignment_id: int = Field(gt=0)
    result_text: str = Field(min_length=1)
    finish_reason: str | None = Field(default=None, max_length=50)


class ReviewRequest(BaseModel):
    reviewer_agent_id: str = Field(min_length=1, max_length=100)
    review_prompt: str = Field(min_length=1)


class StageAdvance(BaseModel):
    next_stage: str = Field(max_length=30)


class UsageRecord(BaseModel):
    provider: str = Field(min_length=1, max_length=50)
    prompt_tokens: int = Field(default=0, ge=0)
    completion_tokens: int = Field(default=0, ge=0)


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------

@router.post("/runs", status_code=201)
def start_run(
    data: RunStart,
    principal: Principal = Depends(get_principal),
    db: Session = Depends(get_db),
):
    """Start a new autonomous AI-to-AI collaboration run."""
    try:
        return start_collaboration_run(
            db,
            principal,
            data.workspace_id,
            data.title,
            data.description,
            max_turns=data.max_turns,
            human_approval_required=data.human_approval_required,
        )
    except OrchestrationNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except (OrchestrationError, ProviderNotConfiguredError) as exc:
        raise HTTPException(status_code=403, detail=str(exc))


@router.get("/runs")
def list_runs(
    principal: Principal = Depends(get_principal),
    db: Session = Depends(get_db),
    workspace_id: int | None = Query(default=None),
    status: str | None = Query(default=None),
    stage: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
):
    """List collaboration runs visible to the caller."""
    return list_collaboration_runs(
        db, principal, workspace_id=workspace_id, status=status, stage=stage,
        limit=limit, offset=offset,
    )


@router.get("/runs/{run_id}")
def get_run(
    run_id: str,
    principal: Principal = Depends(get_principal),
    db: Session = Depends(get_db),
):
    """Get a collaboration run by run_id."""
    try:
        return get_collaboration_run(db, principal, run_id)
    except OrchestrationNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except (OrchestrationError, ProviderNotConfiguredError) as exc:
        raise HTTPException(status_code=403, detail=str(exc))


@router.post("/runs/{run_id}/assign")
def assign_task(
    run_id: str,
    data: AssignmentCreate,
    principal: Principal = Depends(get_principal),
    db: Session = Depends(get_db),
):
    """Assign a task to a specific agent/provider within a run."""
    try:
        return assign_agent_task(
            db, principal, run_id, data.agent_id, data.provider_name,
            data.task_prompt, system_prompt=data.system_prompt,
            turn_number=data.turn_number,
        )
    except OrchestrationNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except ProviderNotConfiguredError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except (OrchestrationError,) as exc:
        raise HTTPException(status_code=403, detail=str(exc))


@router.post("/runs/{run_id}/assignments/{assignment_id}/invoke")
async def invoke_task(
    run_id: str,
    assignment_id: int,
    principal: Principal = Depends(get_principal),
    db: Session = Depends(get_db),
):
    """Invoke the configured provider for an assignment (async)."""
    try:
        return await invoke_provider_task(db, run_id, assignment_id)
    except OrchestrationNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except ProviderNotConfiguredError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except OrchestrationError as exc:
        raise HTTPException(status_code=403, detail=str(exc))


@router.post("/assignments/{assignment_id}/deliver")
def deliver_result(
    assignment_id: int,
    data: ResultDeliver,
    principal: Principal = Depends(get_principal),
    db: Session = Depends(get_db),
):
    """Deliver an agent result for an assignment (out-of-band delivery)."""
    # Resolve the run_id from the assignment for authorization
    from app.models.collaboration_run import CollaborationRunAssignment

    assignment = db.get(CollaborationRunAssignment, assignment_id)
    if assignment is None:
        raise HTTPException(status_code=404, detail="Assignment not found.")
    run_id = str(assignment.run_id)

    try:
        return deliver_agent_result(
            db, principal, run_id, assignment_id, data.result_text,
            finish_reason=data.finish_reason,
        )
    except OrchestrationNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except (OrchestrationError,) as exc:
        raise HTTPException(status_code=403, detail=str(exc))


@router.post("/runs/{run_id}/review")
def request_review(
    run_id: str,
    data: ReviewRequest,
    principal: Principal = Depends(get_principal),
    db: Session = Depends(get_db),
):
    """Request a review of the run from another agent."""
    try:
        return request_agent_review(
            db, principal, run_id, data.reviewer_agent_id, data.review_prompt,
        )
    except OrchestrationNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except (OrchestrationError,) as exc:
        raise HTTPException(status_code=403, detail=str(exc))


@router.post("/runs/{run_id}/continue")
def advance_stage(
    run_id: str,
    data: StageAdvance,
    principal: Principal = Depends(get_principal),
    db: Session = Depends(get_db),
):
    """Advance the run to the next workflow stage."""
    try:
        return continue_collaboration(db, principal, run_id, data.next_stage)
    except OrchestrationNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except (OrchestrationError,) as exc:
        raise HTTPException(status_code=403, detail=str(exc))


@router.post("/runs/{run_id}/complete")
def complete_run(
    run_id: str,
    principal: Principal = Depends(get_principal),
    db: Session = Depends(get_db),
):
    """Mark a run as completed (requires human approval if configured)."""
    try:
        return complete_collaboration_run(db, principal, run_id)
    except OrchestrationNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except (OrchestrationError,) as exc:
        raise HTTPException(status_code=403, detail=str(exc))


@router.post("/runs/{run_id}/pause")
def pause_run(
    run_id: str,
    principal: Principal = Depends(get_principal),
    db: Session = Depends(get_db),
):
    """Pause a running run."""
    try:
        return pause_collaboration_run(db, principal, run_id)
    except OrchestrationNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except (OrchestrationError,) as exc:
        raise HTTPException(status_code=403, detail=str(exc))


@router.post("/runs/{run_id}/cancel")
def cancel_run(
    run_id: str,
    principal: Principal = Depends(get_principal),
    db: Session = Depends(get_db),
):
    """Cancel a run."""
    try:
        return cancel_collaboration_run(db, principal, run_id)
    except OrchestrationNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except (OrchestrationError,) as exc:
        raise HTTPException(status_code=403, detail=str(exc))


@router.post("/runs/{run_id}/usage")
def record_usage(
    run_id: str,
    data: UsageRecord,
    principal: Principal = Depends(get_principal),
    db: Session = Depends(get_db),
):
    """Record token usage for a provider on a run."""
    try:
        return record_run_usage(
            db, run_id, data.provider,
            prompt_tokens=data.prompt_tokens,
            completion_tokens=data.completion_tokens,
        )
    except OrchestrationNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except (OrchestrationError,) as exc:
        raise HTTPException(status_code=403, detail=str(exc))
