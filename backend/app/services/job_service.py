"""Lightweight database-backed background jobs (Task 8).

No external broker: jobs live in the ``background_jobs`` table, are
claimed by one worker at a time via a lease, retried with bounded
exponential backoff + jitter, and survive backend restarts because
their state is persisted. The in-process worker is started by the
FastAPI lifespan; tests and restricted deployments can call
:func:`process_due_jobs` directly or disable the loop with
``TEAMBRAIN_DISABLE_JOB_WORKER=1``.
"""

import asyncio
import os
import random
import uuid
from datetime import timedelta

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.agent import utcnow
from app.models.background_job import (
    JOB_COMPLETED,
    JOB_FAILED,
    JOB_GENIFFY_SYNC,
    JOB_GENIFFY_DELETE,
    JOB_GENIFFY_CORRECT,
    JOB_PENDING,
    JOB_RUNNING,
    BackgroundJob,
)
from app.models.memory import SYNC_FAILED, SYNC_PENDING, SYNC_SYNCED, Memory
from app.observability import log_event, redact

DEFAULT_MAX_ATTEMPTS = 5
BACKOFF_BASE_SECONDS = 2.0
BACKOFF_CAP_SECONDS = 300.0
LEASE_SECONDS = 120


def _backoff_seconds(attempts: int) -> float:
    base = min(BACKOFF_CAP_SECONDS, BACKOFF_BASE_SECONDS ** max(attempts, 1))
    return base + random.uniform(0, base * 0.25)


def enqueue(
    db: Session,
    job_type: str,
    payload: dict | None = None,
    *,
    dedupe_key: str | None = None,
    max_attempts: int = DEFAULT_MAX_ATTEMPTS,
    delay_seconds: float = 0,
    actor_id: str | None = None,
) -> BackgroundJob:
    """Insert a job, or return/reset the existing job for ``dedupe_key``.

    - existing pending/running: returned unchanged (no duplicate work);
    - existing completed: returned unchanged;
    - existing failed: reset to pending for another round of attempts.
    Commits.
    """
    if dedupe_key:
        existing = db.scalar(select(BackgroundJob).where(BackgroundJob.dedupe_key == dedupe_key))
        if existing is not None:
            if existing.status == JOB_FAILED:
                existing.status = JOB_PENDING
                existing.attempts = 0
                existing.last_error = None
                existing.available_at = utcnow() + timedelta(seconds=delay_seconds)
                existing.claimed_by = None
                existing.claimed_at = None
                existing.lease_expires_at = None
                db.commit()
                db.refresh(existing)
                log_event("job.requeued", job_id=existing.id, job_type=job_type, actor_id=actor_id or "")
            return existing
    job = BackgroundJob(
        job_type=job_type,
        dedupe_key=dedupe_key,
        payload=dict(payload or {}),
        status=JOB_PENDING,
        attempts=0,
        max_attempts=max_attempts,
        available_at=utcnow() + timedelta(seconds=delay_seconds),
    )
    db.add(job)
    try:
        db.commit()
    except IntegrityError:
        # Concurrent enqueue won the race; return the winner's row.
        db.rollback()
        if dedupe_key:
            existing = db.scalar(select(BackgroundJob).where(BackgroundJob.dedupe_key == dedupe_key))
            if existing is not None:
                return existing
        raise
    db.refresh(job)
    log_event("job.enqueued", job_id=job.id, job_type=job_type, actor_id=actor_id or "")
    return job


def enqueue_memory_sync(db: Session, memory_id: int, *, actor_id: str | None = None) -> BackgroundJob | None:
    """Enqueue a Geniffy sync-retry job for one memory (deduplicated)."""
    try:
        return enqueue(
            db,
            JOB_GENIFFY_SYNC,
            {"memory_id": memory_id},
            dedupe_key=f"geniffy_sync:memory:{memory_id}",
            actor_id=actor_id,
        )
    except Exception:
        db.rollback()
        log_event("job.enqueue_failed", level=40, job_type=JOB_GENIFFY_SYNC, memory_id=memory_id, actor_id=actor_id or "")
        return None


def enqueue_deferred_deletion(db: Session, memory_id: int, *, actor_id: str | None = None) -> BackgroundJob | None:
    """Enqueue a deferred Geniffy deletion job (deduplicated)."""
    try:
        return enqueue(
            db,
            JOB_GENIFFY_DELETE,
            {"memory_id": memory_id},
            dedupe_key=f"geniffy_delete:memory:{memory_id}",
            actor_id=actor_id,
        )
    except Exception:
        db.rollback()
        log_event("job.enqueue_failed", level=40, job_type=JOB_GENIFFY_DELETE, memory_id=memory_id, actor_id=actor_id or "")
        return None


def enqueue_stale_sync_jobs(db: Session, *, older_than_seconds: int = 120, limit: int = 100) -> int:
    """Enqueue sync jobs for memories stuck pending/failed too long."""
    cutoff = utcnow() - timedelta(seconds=older_than_seconds)
    rows = list(
        db.scalars(
            select(Memory)
            .where(
                Memory.deleted_at.is_(None),
                func.coalesce(Memory.extra_metadata["deletion_pending"].as_boolean(), False).is_(False),
                func.coalesce(Memory.extra_metadata["correction_pending"].as_boolean(), False).is_(False),
                Memory.extra_metadata["_geniffy_migration"]["state"].as_string().is_(None),
                Memory.extra_metadata["external_id"].as_string().is_not(None),
                Memory.lifecycle_status != "superseded",
                Memory.last_sync_at.is_(None),
                Memory.sync_status.in_([SYNC_PENDING, SYNC_FAILED]),
                Memory.updated_at <= cutoff,
                Memory.geniffy_source_id.is_(None),
                Memory.geniffy_id.is_(None),
            )
            .order_by(Memory.updated_at.asc())
            .limit(limit)
        ).all()
    )
    count = 0
    for memory in rows:
        if enqueue_memory_sync(db, memory.id) is not None:
            count += 1
    return count


def enqueue_pending_deletions(db: Session) -> int:
    """Restore deletion jobs from durable intent, including exhausted jobs."""
    ids = list(db.scalars(select(Memory.id).where(
        Memory.deleted_at.is_(None),
        Memory.extra_metadata["deletion_pending"].as_boolean().is_(True),
    )).all())
    return sum(enqueue_deferred_deletion(db, memory_id) is not None for memory_id in ids)


def enqueue_correction(db: Session, memory_id: int, revision: int):
    return enqueue(db, JOB_GENIFFY_CORRECT, {"memory_id": memory_id, "revision": revision},
                   dedupe_key=f"geniffy_correct:{memory_id}:{revision}")


def enqueue_pending_corrections(db: Session):
    rows = db.execute(select(Memory.id, Memory.extra_metadata["correction_revision"].as_integer()).where(
        Memory.deleted_at.is_(None),
        Memory.lifecycle_status != "superseded",
        Memory.extra_metadata["correction_pending"].as_boolean().is_(True),
        func.coalesce(Memory.extra_metadata["deletion_pending"].as_boolean(), False).is_(False),
    )).all()
    for memory_id, revision in rows:
        if revision is not None:
            enqueue_correction(db, memory_id, revision)


def _expire_stale_leases(db: Session) -> None:
    now = utcnow()
    stale = list(
        db.scalars(
            select(BackgroundJob).where(
                BackgroundJob.status == JOB_RUNNING,
                BackgroundJob.lease_expires_at.is_not(None),
                BackgroundJob.lease_expires_at <= now,
            )
        ).all()
    )
    for job in stale:
        job.status = JOB_PENDING
        job.claimed_by = None
        job.claimed_at = None
        job.lease_expires_at = None
        log_event("job.lease_expired", job_id=job.id, job_type=job.job_type)


def claim_next_job(db: Session, worker_id: str, *, lease_seconds: int = LEASE_SECONDS) -> BackgroundJob | None:
    """Atomically claim the oldest due pending job for this worker."""
    _expire_stale_leases(db)
    db.flush()  # sessions may run with autoflush=False (tests)
    now = utcnow()
    stmt = (
        select(BackgroundJob)
        .where(BackgroundJob.status == JOB_PENDING, BackgroundJob.available_at <= now)
        .order_by(BackgroundJob.created_at.asc(), BackgroundJob.id.asc())
        .limit(1)
    )
    # PostgreSQL: skip rows locked by other workers. SQLite ignores the
    # clause via SQLAlchemy's dialect handling; the conditional UPDATE
    # below is the cross-dialect guard.
    if db.bind is not None and db.bind.dialect.name == "postgresql":
        stmt = stmt.with_for_update(skip_locked=True)
    candidate = db.scalar(stmt)
    if candidate is None:
        db.commit()
        return None
    claimed = db.execute(
        BackgroundJob.__table__.update()
        .where(BackgroundJob.id == candidate.id, BackgroundJob.status == JOB_PENDING)
        .values(
            status=JOB_RUNNING,
            claimed_by=worker_id,
            claimed_at=now,
            lease_expires_at=now + timedelta(seconds=lease_seconds),
            attempts=BackgroundJob.attempts + 1,
        )
    )
    db.commit()
    if claimed.rowcount != 1:
        return None
    db.refresh(candidate)
    return candidate


def complete_job(db: Session, job: BackgroundJob, result: dict | None = None) -> BackgroundJob:
    job.status = JOB_COMPLETED
    job.result = result or {}
    job.last_error = None
    job.completed_at = utcnow()
    job.lease_expires_at = None
    db.commit()
    db.refresh(job)
    log_event("job.completed", job_id=job.id, job_type=job.job_type, attempts=job.attempts)
    return job


def fail_job(db: Session, job: BackgroundJob, error: Exception) -> BackgroundJob:
    job.last_error = redact(f"{type(error).__name__}: {error}")
    job.lease_expires_at = None
    job.claimed_by = None
    job.claimed_at = None
    if job.attempts >= job.max_attempts:
        job.status = JOB_FAILED
        log_event("job.failed", level=40, job_id=job.id, job_type=job.job_type, attempts=job.attempts, error=job.last_error)
    else:
        delay = _backoff_seconds(job.attempts)
        job.status = JOB_PENDING
        job.available_at = utcnow() + timedelta(seconds=delay)
        log_event("job.retry_scheduled", level=30, job_id=job.id, job_type=job.job_type, attempts=job.attempts, retry_in_seconds=round(delay, 1), error=job.last_error)
    db.commit()
    db.refresh(job)
    return job


def retry_job(db: Session, job_id: int) -> BackgroundJob:
    """Administrator retry of a failed job. Raises LookupError if missing,
    ValueError if not in a retryable state."""
    job = db.get(BackgroundJob, job_id)
    if job is None:
        raise LookupError(f"Job {job_id} not found")
    if job.status == JOB_COMPLETED:
        raise ValueError("A completed job cannot be retried.")
    if job.status == JOB_RUNNING:
        raise ValueError("A running job cannot be retried while claimed.")
    # Reset a failed (or pending) job for immediate processing, keeping
    # the attempt history visible in last_error until it next runs.
    job.status = JOB_PENDING
    job.attempts = 0
    job.available_at = utcnow()
    job.claimed_by = None
    job.claimed_at = None
    job.lease_expires_at = None
    job.completed_at = None
    db.commit()
    db.refresh(job)
    log_event("job.admin_retry", job_id=job.id, job_type=job.job_type)
    return job


def _run_geniffy_sync(db: Session, payload: dict) -> dict:
    from app.services.memory_service import MemoryNotFoundError, retry_sync

    memory_id = payload.get("memory_id")
    if not isinstance(memory_id, int):
        raise ValueError("geniffy_sync payload requires integer memory_id")
    result = retry_sync(db, memory_id)
    if result.get("sync_status") != SYNC_SYNCED:
        raise RuntimeError(f"Geniffy sync still {result.get('sync_status')}: {result.get('sync_error') or 'unknown'}")
    return {"memory_id": memory_id, "sync_status": result.get("sync_status")}


def _run_geniffy_delete(db, payload):
    from app.services.memory_service import delete_memory, resolve_memory, MemoryNotFoundError

    memory_id = payload.get('memory_id')
    if not isinstance(memory_id, int):
        raise ValueError('geniffy_delete payload requires integer memory_id')
    record = resolve_memory(db, memory_id, include_deleted=True)
    if record is None:
        raise MemoryNotFoundError(f'Memory {memory_id} not found')
    if record.deleted_at is not None:
        return {'memory_id': memory_id, 'status': 'already_deleted'}
    result = delete_memory(db, memory_id)
    if result.get('status') != 'deleted':
        raise RuntimeError('Geniffy deletion still %s: deferred' % result.get('status'))
    return {'memory_id': memory_id, 'status': result.get('status')}

def _run_correction(db, payload):
    from app.services.memory_service import resume_correction

    if not resume_correction(db, payload["memory_id"], payload["revision"]):
        raise RuntimeError("Geniffy correction awaiting verification")
    return payload


_HANDLERS = {JOB_GENIFFY_SYNC: _run_geniffy_sync, JOB_GENIFFY_DELETE: _run_geniffy_delete,
             JOB_GENIFFY_CORRECT: _run_correction}


def process_due_jobs(db: Session, *, worker_id: str | None = None, max_jobs: int = 10) -> dict:
    """Process up to ``max_jobs`` due jobs. Returns counts. Restart-safe:
    state lives in the database and leases expire after crashes."""
    worker_id = worker_id or f"worker-{uuid.uuid4().hex[:8]}"
    summary = {"processed": 0, "completed": 0, "failed": 0, "rescheduled": 0}
    for _ in range(max_jobs):
        job = claim_next_job(db, worker_id)
        if job is None:
            break
        summary["processed"] += 1
        handler = _HANDLERS.get(job.job_type)
        try:
            if handler is None:
                raise ValueError(f"No handler registered for job type {job.job_type!r}")
            result = handler(db, job.payload or {})
            complete_job(db, job, result)
            summary["completed"] += 1
        except Exception as error:  # per-job isolation: one bad job never kills the worker
            db.rollback()
            fresh = db.get(BackgroundJob, job.id)
            if fresh is None:
                continue
            updated = fail_job(db, fresh, error)
            if updated.status == JOB_FAILED:
                summary["failed"] += 1
            else:
                summary["rescheduled"] += 1
    return summary


def job_to_dict(job: BackgroundJob) -> dict:
    from app.services.memory_service import _epoch

    return {
        "id": job.id,
        "job_type": job.job_type,
        "dedupe_key": job.dedupe_key,
        "payload": job.payload or {},
        "status": job.status,
        "attempts": job.attempts,
        "max_attempts": job.max_attempts,
        "available_at": _epoch(job.available_at),
        "claimed_by": job.claimed_by,
        "claimed_at": _epoch(job.claimed_at),
        "lease_expires_at": _epoch(job.lease_expires_at),
        "last_error": job.last_error,
        "result": job.result,
        "created_at": _epoch(job.created_at),
        "updated_at": _epoch(job.updated_at),
        "completed_at": _epoch(job.completed_at),
    }


def job_counts(db: Session) -> dict:
    counts = {"pending": 0, "running": 0, "completed": 0, "failed": 0}
    for status, count in db.execute(
        select(BackgroundJob.status, func.count()).group_by(BackgroundJob.status)
    ).all():
        if status in counts:
            counts[status] = int(count)
    return counts


async def run_worker_loop(poll_seconds: float | None = None) -> None:
    """In-process worker loop (started from FastAPI lifespan)."""
    from app.db.database import get_session_factory

    interval = poll_seconds or float(os.getenv("TEAMBRAIN_JOB_POLL_SECONDS", "15"))
    worker_id = f"worker-{uuid.uuid4().hex[:8]}"
    stale_seconds = int(os.getenv("TEAMBRAIN_SYNC_STALE_SECONDS", "120"))
    log_event("job.worker_started", worker_id=worker_id, poll_seconds=interval)
    while True:
        try:
            db = get_session_factory()()
            try:
                enqueue_stale_sync_jobs(db, older_than_seconds=stale_seconds)
                enqueue_pending_deletions(db)
                enqueue_pending_corrections(db)
                summary = process_due_jobs(db, worker_id=worker_id, max_jobs=20)
                if summary["processed"]:
                    log_event("job.worker_batch", worker_id=worker_id, **summary)
            finally:
                db.close()
        except asyncio.CancelledError:
            log_event("job.worker_stopped", worker_id=worker_id)
            raise
        except Exception as error:
            log_event("job.worker_error", level=40, worker_id=worker_id, error=redact(error))
        await asyncio.sleep(interval)
