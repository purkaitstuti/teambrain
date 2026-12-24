"""Focused deletion recovery regressions, using the mocked Geniffy service."""

import pytest
from concurrent.futures import ThreadPoolExecutor
from threading import Event
from sqlalchemy import select
from geniffy import NotFoundError
from geniffy._types import Memory as GeniffyMemory, SourceRef

from app.models.memory import Memory, SYNC_FAILED
from app.models.background_job import BackgroundJob, JOB_FAILED, JOB_PENDING
from app.services import job_service, memory_service


def test_pending_deletion_blocks_queued_and_stale_saves(db_setup, fake_geniffy):
    with db_setup["factory"]() as db:
        memory = Memory(content="pending deletion", extra_metadata={"deletion_pending": True}, sync_status=SYNC_FAILED)
        db.add(memory)
        db.commit()
        memory_id = memory.id
        job_service.enqueue_memory_sync(db, memory_id)
        assert job_service.enqueue_stale_sync_jobs(db, older_than_seconds=0) == 0
        with pytest.raises(memory_service.GeniffySyncError):
            memory_service.retry_sync(db, memory_id)
        with pytest.raises(memory_service.GeniffySyncError):
            memory_service.correct_memory(db, memory_id, "replacement")
        job_service.process_due_jobs(db, max_jobs=1)
        assert fake_geniffy.save_calls == 0
        assert fake_geniffy.correct_calls == 0


def test_concurrent_save_and_deletion_waits_for_save(db_setup, fake_geniffy, monkeypatch):
    entered, release, deleting_started = Event(), Event(), Event()
    remote = set()
    def save(*args, **kwargs):
        entered.set()
        assert release.wait(10)
        remote.add(123)
        return {"id": 123, "source_id": "source-123"}
    monkeypatch.setattr(memory_service.geniffy_service, "save_memory", save)
    def remote_delete(memory_id):
        remote.remove(memory_id)
        fake_geniffy.delete_calls += 1
    monkeypatch.setattr(memory_service.geniffy_service, "delete_memory", remote_delete)
    def create():
        with db_setup["factory"]() as db:
            return memory_service.create_memory(db, "race", None, None)
    def delete(memory_id):
        with db_setup["factory"]() as db:
            deleting_started.set()
            return memory_service.delete_memory(db, memory_id)
    with ThreadPoolExecutor(max_workers=2) as pool:
        saving = pool.submit(create)
        assert entered.wait(10)
        with db_setup["factory"]() as db:
            memory_id = db.scalar(select(Memory.id))
        deleting = pool.submit(delete, memory_id)
        assert deleting_started.wait(10)
        assert not deleting.done()
        release.set()
        assert saving.result(timeout=15)
        assert deleting.result(timeout=15)["status"] == "deleted"
    with db_setup["factory"]() as db:
        assert db.get(Memory, memory_id).deleted_at is not None
    assert fake_geniffy.delete_calls == 1
    assert not remote


def test_uncertain_save_remains_pending_then_recovers_by_external_id(db_setup, fake_geniffy, monkeypatch):
    fake_geniffy.fail_save = True
    with db_setup["factory"]() as db:
        created = memory_service.create_memory(db, "uncertain", None, None)
        memory_id = created["id"]
        monkeypatch.setattr(memory_service.geniffy_service, "get_source_by_external_id", lambda external_id: (_ for _ in ()).throw(NotFoundError("missing")))
        assert memory_service.delete_memory(db, memory_id)["status"] == "pending"
        assert db.get(Memory, memory_id).deleted_at is None
        monkeypatch.setattr(memory_service.geniffy_service, "get_source_by_external_id", lambda external_id: {"id": "late-source", "status": "reading"})
        assert memory_service.delete_memory(db, memory_id)["status"] == "pending"
        monkeypatch.setattr(memory_service.geniffy_service, "get_source_by_external_id", lambda external_id: {"id": "late-source", "status": "learned"})
        fake_geniffy.search_results = [{"id": 321, "source": {"id": "late-source"}}]
        assert memory_service.delete_memory(db, memory_id)["status"] == "deleted"
        assert db.get(Memory, memory_id).geniffy_source_id == "late-source"
        assert fake_geniffy.save_calls == 1


def test_restart_and_delayed_index_recovery(db_setup, fake_geniffy):
    with db_setup["factory"]() as db:
        m = Memory(content="delayed", geniffy_source_id="source", extra_metadata={})
        db.add(m)
        db.commit()
        memory_id = m.id
        assert memory_service.delete_memory(db, memory_id)["status"] == "pending"
    with db_setup["factory"]() as db:
        assert db.get(Memory, memory_id).extra_metadata["deletion_pending"] is True
        fake_geniffy.search_results = [GeniffyMemory(id=412, text="delayed", kind="detail", source=SourceRef(id="source", kind="note", title=""))]
        job_service.enqueue_pending_deletions(db)
        assert job_service.process_due_jobs(db, max_jobs=1)["completed"] == 1
        row = db.get(Memory, memory_id)
        db.refresh(row)
        assert row.deleted_at is not None and not row.extra_metadata.get("deletion_pending")
        assert row.geniffy_id == 412 and row.geniffy_source_id == "source"


def test_provider_outage_and_exhausted_deletion_retries_recover(db_setup, fake_geniffy):
    with db_setup["factory"]() as db:
        m = Memory(content="outage", geniffy_id=619, extra_metadata={})
        db.add(m)
        db.commit()
        memory_id = m.id
        fake_geniffy.fail_delete = True
        with pytest.raises(memory_service.GeniffySyncError):
            memory_service.delete_memory(db, memory_id)
        job = db.scalar(select(BackgroundJob).where(BackgroundJob.job_type == "geniffy_delete"))
        job.max_attempts = 1
        db.commit()
        assert job_service.process_due_jobs(db, max_jobs=1)["failed"] == 1
        db.refresh(job)
        assert job.status == JOB_FAILED
        assert db.get(Memory, memory_id).extra_metadata["deletion_pending"]
        fake_geniffy.fail_delete = False
        job_service.enqueue_pending_deletions(db)
        db.refresh(job)
        assert job.status == JOB_PENDING
        assert job_service.process_due_jobs(db, max_jobs=1)["completed"] == 1
        db.refresh(m)
        assert m.deleted_at is not None


def test_duplicate_delete_and_remote_success_before_local_failure(db_setup, fake_geniffy, monkeypatch):
    with db_setup["factory"]() as db:
        m = Memory(content="crash", geniffy_id=812, extra_metadata={})
        db.add(m)
        db.commit()
        memory_id = m.id
        original_commit = db.commit
        def delete_then_fail(memory_id):
            monkeypatch.setattr(db, "commit", lambda: (_ for _ in ()).throw(RuntimeError("local write failed")))
        monkeypatch.setattr(memory_service.geniffy_service, "delete_memory", delete_then_fail)
        with pytest.raises(RuntimeError, match="local write failed"):
            memory_service.delete_memory(db, memory_id)
        db.rollback()
        monkeypatch.setattr(db, "commit", original_commit)
        monkeypatch.setattr(memory_service.geniffy_service, "delete_memory", lambda memory_id: (_ for _ in ()).throw(NotFoundError("gone", status=404)))
        assert memory_service.delete_memory(db, memory_id)["status"] == "deleted"
        assert memory_service.delete_memory(db, memory_id)["already_deleted"] is True
        job_service.enqueue(db, "geniffy_delete", {"memory_id": memory_id})
        job_service.enqueue_pending_deletions(db)
        assert job_service.process_due_jobs(db, max_jobs=2)["completed"] == 2
        db.refresh(m)
        assert m.geniffy_id == 812 and not m.extra_metadata.get("deletion_pending")
