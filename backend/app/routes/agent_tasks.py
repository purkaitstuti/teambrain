"""Task lifecycle API for automatic agent knowledge capture.

An authenticated agent starts a task (receiving shared context), may
report progress checkpoints, and finishes by submitting a structured
report. Findings explicitly supplied in those reports are captured as
shared memories through the existing memory service (duplicate
detection, secret filtering, honest per-entry results). TeamBrain
observes nothing implicitly: only information submitted through this
interface is captured.

Endpoints (all authenticated; the credential identity is authoritative):

- ``POST /api/agent/tasks``                    start + retrieve context
- ``GET  /api/agent/tasks``                    list (admin: all; agent: own)
- ``GET  /api/agent/tasks/{task_ref}``         detail (owner/admin)
- ``POST /api/agent/tasks/{task_ref}/progress`` checkpoint (+ explicit findings)
- ``POST /api/agent/tasks/{task_ref}/complete`` completion report -> capture
- ``POST /api/agent/tasks/{task_ref}/fail``     failure report -> capture supplied error info only
- ``POST /api/agent/tasks/{task_ref}/cancel``   cancel (+ explicit findings only)

Completion is idempotent: repeating it returns the stored capture
results without creating duplicate knowledge.
"""

import time

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.db.database import get_db
from app.models.agent_task import TASK_CANCELLED, TASK_COMPLETED, TASK_FAILED, TERMINAL_STATUSES
from app.security import Principal, effective_agent_id, get_principal
from app.services import capture_service, memory_service, task_service, workspace_service
from app.services.task_service import (
    DuplicateTaskRefError,
    TaskNotFoundError,
    task_to_dict,
)

router = APIRouter(prefix="/api/agent/tasks", tags=["Agent Tasks"])


class TaskCreate(BaseModel):
    agent_id: str | None = Field(default=None, max_length=100)
    title: str = Field(min_length=1, max_length=500)
    description: str = Field(default="", max_length=2000000)
    project: str | None = Field(default=None, max_length=200)
    workspace_id: int | None = None
    metadata: dict | None = None
    task_ref: str | None = Field(default=None, max_length=100, pattern="^[a-zA-Z0-9_\\-\\.]+$")
    capture_enabled: bool = True
    limit: int = Field(default=5, ge=1, le=50)


class EntryInput(BaseModel):
    content: str | None = Field(default=None, max_length=2000000)
    text: str | None = Field(default=None, max_length=2000000)
    title: str | None = Field(default=None, max_length=500)
    category: str | None = Field(default=None, max_length=50)
    metadata: dict | None = None
    allow_duplicate: bool = False


Entry = str | EntryInput


class ProgressReport(BaseModel):
    agent_id: str | None = Field(default=None, max_length=100)
    summary: str | None = Field(default=None, max_length=2000000)
    reusable_findings: list[Entry] = Field(default_factory=list)
    findings: list[Entry] = Field(default_factory=list)
    metadata: dict | None = None
    capture_enabled: bool | None = None


class CompletionReport(BaseModel):
    agent_id: str | None = Field(default=None, max_length=100)
    summary: str | None = Field(default=None, max_length=2000000)
    accomplished: list[Entry] = Field(default_factory=list)
    discoveries: list[Entry] = Field(default_factory=list)
    decisions: list[Entry] = Field(default_factory=list)
    problems_encountered: list[Entry] = Field(default_factory=list)
    solutions_implemented: list[Entry] = Field(default_factory=list)
    lessons_learned: list[Entry] = Field(default_factory=list)
    known_limitations: list[Entry] = Field(default_factory=list)
    unresolved_issues: list[Entry] = Field(default_factory=list)
    reusable_information: list[Entry] = Field(default_factory=list)
    findings: list[Entry] = Field(default_factory=list)
    metadata: dict | None = None
    capture_enabled: bool | None = None


class FailReport(BaseModel):
    agent_id: str | None = Field(default=None, max_length=100)
    reason: str | None = Field(default=None, max_length=2000000)
    error: str | None = Field(default=None, max_length=2000000)
    attempted_resolutions: list[Entry] = Field(default_factory=list)
    findings: list[Entry] = Field(default_factory=list)
    metadata: dict | None = None
    capture_enabled: bool | None = None


class CancelReport(BaseModel):
    agent_id: str | None = Field(default=None, max_length=100)
    reason: str | None = Field(default=None, max_length=2000)
    reusable_findings: list[Entry] = Field(default_factory=list)
    findings: list[Entry] = Field(default_factory=list)
    metadata: dict | None = None
    capture_enabled: bool | None = None


def _entry_dict(entry) -> object:
    if isinstance(entry, EntryInput):
        return entry.model_dump()
    return entry


def _require_task_access(principal: Principal, task) -> None:
    if principal.can_administer:
        return
    if principal.agent_id == task.agent_id:
        return
    raise HTTPException(status_code=403, detail="Agents may only access their own tasks.")


def _resolve_task(db: Session, task_ref: str) -> object:
    try:
        return task_service.get_task_or_raise(db, task_ref)
    except TaskNotFoundError as error:
        raise HTTPException(status_code=404, detail="Task not found.") from error


def _check_actor(principal: Principal, supplied_agent_id: str | None, task) -> None:
    """The authenticated identity determines the actor: agent credentials
    must own the task (mismatched body agent_id -> 403 via effective id)."""
    effective = effective_agent_id(principal, supplied_agent_id)
    if principal.is_agent and task.agent_id != principal.agent_id:
        raise HTTPException(status_code=403, detail="Agents may only act on their own tasks.")
    _require_task_access(principal, task)
    return effective


def _run_capture(db, task, raw_entries, *, source, capture_enabled=None, default_category=None):
    results = capture_service.capture_entries(
        db,
        task.agent_id,
        task,
        [_entry_dict(e) for e in raw_entries],
        source=source,
        capture_enabled=capture_enabled,
        default_category=default_category,
    )
    capture_service.apply_results_to_counters(task, results)
    return results


def _summarize(results: list[dict]) -> dict:
    summary = {"saved": 0, "related": 0, "duplicate": 0, "skipped": 0, "failed": 0}
    for result in results:
        if result.get("status") in summary:
            summary[result["status"]] += 1
    return summary


def _replay_response(task) -> dict:
    return {
        "task": task_to_dict(task),
        "capture_results": task.capture_results or [],
        "capture_summary": _summarize(task.capture_results or []),
        "idempotent_replay": True,
    }


def _begin_terminal(db, task, target_status: str):
    """Resolve terminal-transition concurrency (Task 8).

    Returns ("claimed", task) when this caller owns the transition and
    must run capture, or ("replay", response) when the same outcome was
    already applied. Conflicting terminal outcomes raise 409. The
    claim itself is an atomic conditional UPDATE committed before
    capture, so two simultaneous completions cannot both capture.
    """
    for _ in range(3):
        if task.status == target_status and task.capture_results is not None:
            return "replay", _replay_response(task)
        if task.status in TERMINAL_STATUSES and task.status != target_status:
            raise HTTPException(status_code=409, detail="Task is already finished with a different outcome.")
        if task.status == target_status:
            # Claimed by a concurrent request whose capture is still in
            # flight (or crashed before storing results). Poll briefly
            # for the winner's results; capture dedupe makes resuming
            # safe if they never appear.
            for _poll in range(20):
                time.sleep(0.1)
                db.expire_all()
                fresh = task_service.get_task(db, task.task_ref)
                if fresh is not None and fresh.capture_results is not None:
                    return "replay", _replay_response(fresh)
            return "claimed", task
        if task_service.claim_terminal_transition(db, task, target_status):
            return "claimed", task
        db.expire_all()
        task = task_service.get_task(db, task.task_ref)
    raise HTTPException(status_code=409, detail="Task is already finished with a different outcome.")


@router.post("")
def start_task(
    data: TaskCreate,
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_principal),
):
    """Record the task and return shared context retrieved by the
    existing semantic service (all agents, attribution preserved)."""
    agent_id = effective_agent_id(principal, data.agent_id)
    if not agent_id:
        raise HTTPException(status_code=400, detail="agent_id is required.")
    if data.workspace_id is not None:
        try:
            if principal.is_agent:
                workspace_service.require_workspace_access(
                    db, data.workspace_id, agent_id=principal.agent_id, permission="knowledge.read"
                )
            elif principal.is_human:
                workspace_service.require_workspace_access(
                    db, data.workspace_id, human_user_id=principal.human.user_id, permission="knowledge.read"
                )
            elif not principal.can_administer:
                raise HTTPException(status_code=403, detail="Insufficient workspace permissions.")
        except workspace_service.WorkspacePermissionError:
            raise HTTPException(status_code=403, detail="Insufficient workspace permissions.")
    task_metadata = dict(data.metadata or {})
    if data.workspace_id is not None:
        task_metadata["workspace_id"] = data.workspace_id
    try:
        task = task_service.create_task(
            db,
            agent_id=agent_id,
            title=data.title,
            description=data.description,
            project=data.project,
            metadata=task_metadata,
            task_ref=data.task_ref,
            capture_enabled=data.capture_enabled,
        )
    except DuplicateTaskRefError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error

    query_text = f"{data.title} {data.description}".strip()
    try:
        context = memory_service.get_context(
            db, query_text, agent_id, limit=data.limit, workspace_id=data.workspace_id, principal=principal
        )
        memories = memory_service.search_memories(
            db, query_text, data.limit, agent_id, workspace_id=data.workspace_id, principal=principal
        )
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error
    except Exception as error:
        print("TASK START CONTEXT ERROR:", type(error).__name__)
        raise HTTPException(status_code=502, detail="Geniffy context retrieval failed.") from error
    notes: list[str] = []
    try:
        from app.services import relationship_service

        notes = relationship_service.context_notes(db, memories)
    except Exception as error:
        print("CONTEXT NOTES UNAVAILABLE:", type(error).__name__)
    return {
        "task": task_to_dict(task),
        "context": context,
        "memories": memories,
        "knowledge_state_notes": notes,
    }


@router.get("")
def list_all_tasks(
    agent_id: str | None = Query(default=None, max_length=100),
    status: str | None = Query(default=None, pattern="^(started|in_progress|completed|failed|cancelled)$"),
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_principal),
):
    if principal.is_agent:
        effective = effective_agent_id(principal, agent_id)
        rows, total = task_service.list_tasks(db, agent_id=effective, status=status, limit=limit, offset=offset)
    else:
        rows, total = task_service.list_tasks(db, agent_id=agent_id, status=status, limit=limit, offset=offset)
    return {"tasks": [task_to_dict(t) for t in rows], "total": total}


@router.get("/{task_ref}")
def get_one_task(
    task_ref: str,
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_principal),
):
    task = _resolve_task(db, task_ref)
    _require_task_access(principal, task)
    payload = task_to_dict(task)
    payload["capture_results"] = task.capture_results or []
    return payload


@router.post("/{task_ref}/progress")
def report_progress(
    task_ref: str,
    data: ProgressReport,
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_principal),
):
    """Checkpoint: records progress only. Permanent knowledge is created
    solely for findings explicitly supplied in reusable_findings/findings."""
    task = _resolve_task(db, task_ref)
    _check_actor(principal, data.agent_id, task)
    if task.status in TERMINAL_STATUSES:
        raise HTTPException(status_code=409, detail="Task is already finished and cannot accept progress.")
    task_service.record_checkpoint(db, task)
    entries = list(data.reusable_findings) + list(data.findings)
    results = _run_capture(
        db, task, entries, source="task_progress", capture_enabled=data.capture_enabled
    )
    db.commit()
    db.refresh(task)
    return {
        "task": task_to_dict(task),
        "capture_results": results,
        "capture_summary": _summarize(results),
    }


_COMPLETION_FIELDS = [
    ("accomplished", "implementation"),
    ("discoveries", "detail"),
    ("decisions", "decision"),
    ("problems_encountered", "bug_report"),
    ("solutions_implemented", "bug_resolution"),
    ("lessons_learned", "lesson_learned"),
    ("known_limitations", "known_limitation"),
    ("unresolved_issues", "unresolved_problem"),
    ("reusable_information", None),
    ("findings", None),
]


@router.post("/{task_ref}/complete")
def complete_task(
    task_ref: str,
    data: CompletionReport,
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_principal),
):
    """Process a structured completion report into shared knowledge.

    Idempotent: repeating completion for an already-completed task
    returns the stored capture results and creates nothing new.
    """
    task = _resolve_task(db, task_ref)
    _check_actor(principal, data.agent_id, task)
    _mode, _payload = _begin_terminal(db, task, TASK_COMPLETED)
    if _mode == "replay":
        return _payload
    task = _payload

    results: list[dict] = []
    if data.summary and data.summary.strip():
        results += _run_capture(
            db,
            task,
            [{"content": data.summary, "title": task.title, "category": "implementation"}],
            source="task_completion",
            capture_enabled=data.capture_enabled,
        )
    for field_name, category in _COMPLETION_FIELDS:
        entries = getattr(data, field_name)
        if entries:
            results += _run_capture(
                db,
                task,
                entries,
                source="task_completion",
                capture_enabled=data.capture_enabled,
                default_category=category,
            )
    task_service.finish_task(
        db,
        task,
        TASK_COMPLETED,
        capture_results=results,
        extra_metadata=data.metadata or None,
    )
    return {
        "task": task_to_dict(task),
        "capture_results": results,
        "capture_summary": _summarize(results),
        "idempotent_replay": False,
    }


@router.post("/{task_ref}/fail")
def fail_task(
    task_ref: str,
    data: FailReport,
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_principal),
):
    """Capture only explicitly supplied error information and attempted
    resolutions; a bare failure creates no permanent knowledge."""
    task = _resolve_task(db, task_ref)
    _check_actor(principal, data.agent_id, task)
    _mode, _payload = _begin_terminal(db, task, TASK_FAILED)
    if _mode == "replay":
        return _payload
    task = _payload

    results: list[dict] = []
    error_text = " ".join(part for part in (data.reason, data.error) if part and part.strip()).strip()
    if error_text:
        results += _run_capture(
            db,
            task,
            [{
                "content": f"Task failed: {error_text}",
                "title": f"Task failure: {task.title}"[:500],
                "category": "bug_report",
            }],
            source="task_failure",
            capture_enabled=data.capture_enabled,
        )
    if data.attempted_resolutions:
        results += _run_capture(
            db,
            task,
            data.attempted_resolutions,
            source="task_failure",
            capture_enabled=data.capture_enabled,
            default_category="bug_resolution",
        )
    if data.findings:
        results += _run_capture(
            db, task, data.findings, source="task_failure", capture_enabled=data.capture_enabled
        )
    task_service.finish_task(
        db, task, TASK_FAILED, capture_results=results, extra_metadata=data.metadata or None
    )
    return {
        "task": task_to_dict(task),
        "capture_results": results,
        "capture_summary": _summarize(results),
        "idempotent_replay": False,
    }


@router.post("/{task_ref}/cancel")
def cancel_task(
    task_ref: str,
    data: CancelReport,
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_principal),
):
    """Cancel: no permanent knowledge unless reusable findings were
    explicitly supplied."""
    task = _resolve_task(db, task_ref)
    _check_actor(principal, data.agent_id, task)
    _mode, _payload = _begin_terminal(db, task, TASK_CANCELLED)
    if _mode == "replay":
        return _payload
    task = _payload

    entries = list(data.reusable_findings) + list(data.findings)
    results = _run_capture(
        db, task, entries, source="task_cancellation", capture_enabled=data.capture_enabled
    )
    extra = dict(data.metadata or {})
    if data.reason:
        extra.setdefault("cancel_reason", data.reason)
    task_service.finish_task(db, task, TASK_CANCELLED, capture_results=results, extra_metadata=extra or None)
    return {
        "task": task_to_dict(task),
        "capture_results": results,
        "capture_summary": _summarize(results),
        "idempotent_replay": False,
    }
