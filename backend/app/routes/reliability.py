"""Administrator reliability/diagnostics endpoints (Task 8).

All routes are admin-only. Payloads contain counts, ages, job state and
redacted error summaries — never credentials, tokens, or stack traces.
Workspace-scoped data is never exposed here: these are platform-level
operational aggregates for administrators only.
"""

import os
from datetime import datetime, timezone
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.database import check_database, get_db
from app.models.background_job import JOB_FAILED, BackgroundJob
from app.models.memory import SYNC_FAILED, SYNC_PENDING, SYNC_SYNCED, Memory
from app.observability import log_event
from app.security import Principal, require_admin
from app.services import job_service

router = APIRouter(prefix="/api/admin", tags=["Reliability"])

ROOT_DIR = Path(__file__).resolve().parents[2]


def _geniffy_configured() -> bool:
    if os.getenv("GENIFFY_API_KEY"):
        return True
    env_file = ROOT_DIR / ".env"
    try:
        for line in env_file.read_text(encoding="utf-8").splitlines():
            if line.startswith("GENIFFY_API_KEY=") and line.split("=", 1)[1].strip():
                return True
    except OSError:
        pass
    return False


def _oldest_age_seconds(db: Session, status: str) -> float | None:
    oldest = db.scalar(
        select(func.min(Memory.updated_at)).where(
            Memory.sync_status == status, Memory.deleted_at.is_(None)
        )
    )
    if oldest is None:
        return None
    if oldest.tzinfo is None:
        oldest = oldest.replace(tzinfo=timezone.utc)
    return round(max((datetime.now(timezone.utc) - oldest).total_seconds(), 0), 1)


def reliability_summary(db: Session) -> dict:
    sync_counts = {"pending": 0, "failed": 0, "synced": 0}
    for status, count in db.execute(
        select(Memory.sync_status, func.count())
        .where(Memory.deleted_at.is_(None))
        .group_by(Memory.sync_status)
    ).all():
        if status in sync_counts:
            sync_counts[status] = int(count)

    recent_errors = []
    failed_jobs = list(
        db.scalars(
            select(BackgroundJob).where(BackgroundJob.status == JOB_FAILED)
            .order_by(BackgroundJob.updated_at.desc()).limit(10)
        ).all()
    )
    for job in failed_jobs:
        recent_errors.append({
            "kind": "job",
            "id": job.id,
            "job_type": job.job_type,
            "attempts": job.attempts,
            "error": job.last_error,
            "updated_at": job.updated_at.timestamp() if job.updated_at else None,
        })
    failed_memories = list(
        db.scalars(
            select(Memory).where(Memory.sync_status == SYNC_FAILED, Memory.deleted_at.is_(None))
            .order_by(Memory.updated_at.desc()).limit(10)
        ).all()
    )
    for memory in failed_memories:
        recent_errors.append({
            "kind": "memory_sync",
            "id": memory.id,
            "memory_id": memory.id,
            "agent_id": memory.agent_id,
            "attempts": memory.sync_attempts,
            "error": memory.sync_error,
            "updated_at": memory.updated_at.timestamp() if memory.updated_at else None,
        })
    recent_errors.sort(key=lambda e: e["updated_at"] or 0, reverse=True)

    return {
        "database": check_database(),
        "geniffy": {"configured": _geniffy_configured()},
        "memory_sync": {
            **sync_counts,
            "oldest_pending_age_seconds": _oldest_age_seconds(db, SYNC_PENDING),
            "oldest_failed_age_seconds": _oldest_age_seconds(db, SYNC_FAILED),
        },
        "jobs": job_service.job_counts(db),
        "recent_errors": recent_errors[:15],
    }


@router.get("/reliability")
def get_reliability(
    principal: Principal = Depends(require_admin),
    db: Session = Depends(get_db),
):
    return reliability_summary(db)


@router.get("/jobs")
def list_jobs(
    status: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    principal: Principal = Depends(require_admin),
    db: Session = Depends(get_db),
):
    stmt = select(BackgroundJob)
    if status:
        stmt = stmt.where(BackgroundJob.status == status)
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = list(
        db.scalars(stmt.order_by(BackgroundJob.created_at.desc()).limit(limit).offset(offset)).all()
    )
    return {"jobs": [job_service.job_to_dict(j) for j in rows], "total": int(total)}


@router.post("/jobs/{job_id}/retry")
def retry_failed_job(
    job_id: int,
    principal: Principal = Depends(require_admin),
    db: Session = Depends(get_db),
):
    try:
        job = job_service.retry_job(db, job_id)
    except LookupError:
        raise HTTPException(status_code=404, detail="Job not found.")
    except ValueError as e:
        raise HTTPException(status_code=409, detail=str(e))
    log_event("reliability.job_retried", job_id=job.id, job_type=job.job_type, actor_id=principal.username or "")
    return job_service.job_to_dict(job)


@router.post("/sync/retry-failed")
def retry_failed_sync(
    principal: Principal = Depends(require_admin),
    db: Session = Depends(get_db),
):
    """Enqueue Geniffy sync-retry jobs for every pending/failed memory."""
    rows = list(
        db.scalars(
            select(Memory).where(
                Memory.deleted_at.is_(None),
                Memory.sync_status.in_([SYNC_PENDING, SYNC_FAILED]),
                Memory.geniffy_source_id.is_(None),
                Memory.geniffy_id.is_(None),
            ).limit(200)
        ).all()
    )
    enqueued = 0
    for memory in rows:
        if job_service.enqueue_memory_sync(db, memory.id, actor_id=principal.username or "") is not None:
            enqueued += 1
    log_event("reliability.sync_retry_enqueued", count=enqueued, actor_id=principal.username or "")
    return {"enqueued": enqueued, "considered": len(rows)}
