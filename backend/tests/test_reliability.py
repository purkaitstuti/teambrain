"""Task 8 reliability tests (mocked Geniffy).

Covers: health split + backward compatibility, correlation IDs, secret
redaction, admin-only diagnostics, Geniffy failure -> local persistence
-> background-job recovery without duplicates, job retry limits/leases/
duplicate-worker prevention, Idempotency-Key same-payload replay and
conflicting reuse, actual threaded concurrency (relationship creation,
task completion, review decisions, duplicate membership), and backup ->
isolated restore verification. Live Geniffy/PostgreSQL verification is
separate (see docs/reliability.md).
"""

import threading
import time

import pytest
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError, OperationalError

from app.models.agent import utcnow
from app.models.background_job import JOB_COMPLETED, JOB_FAILED, JOB_PENDING, JOB_RUNNING, BackgroundJob
from app.models.memory import SYNC_FAILED, SYNC_SYNCED, Memory
from app.observability import redact
from app.services import job_service, task_service
from app.services.backup_service import backup_sqlite, restore_sqlite


def _retry_on_locked(fn, attempts=30):
    last = None
    for _ in range(attempts):
        try:
            return fn()
        except OperationalError as e:
            last = e
            if "locked" not in str(e).lower():
                raise
            time.sleep(0.05)
    raise last


def _run_threads(fns):
    results = [None] * len(fns)
    errors = [None] * len(fns)

    def wrap(i, fn):
        try:
            results[i] = _retry_on_locked(fn)
        except Exception as e:  # collected, asserted by caller
            errors[i] = e

    threads = [threading.Thread(target=wrap, args=(i, f)) for i, f in enumerate(fns)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=30)
    return results, errors


# ---------------------------------------------------------------- health

class TestHealthEndpoints:
    def test_backcompat_health(self, raw_client):
        r = raw_client.get("/health")
        assert r.status_code == 200
        body = r.json()
        assert body["status"] == "healthy"
        assert body["database"] == "ok"
        assert "auth_mode" in body and "admin_configured" in body

    def test_live_and_ready(self, raw_client):
        assert raw_client.get("/health/live").json() == {"status": "alive"}
        r = raw_client.get("/health/ready")
        assert r.status_code == 200
        assert r.json()["status"] == "ready"

    def test_correlation_id_header_and_echo(self, raw_client):
        r = raw_client.get("/health/live")
        assert r.headers.get("x-correlation-id")
        r2 = raw_client.get("/health/live", headers={"X-Correlation-ID": "corr-123"})
        assert r2.headers.get("x-correlation-id") == "corr-123"

    def test_secret_redaction(self):
        out = redact("Authorization Bearer tb_agent_supersecretvalue password=hunter2 api_key=abc123")
        assert "tb_agent_supersecretvalue" not in out
        assert "hunter2" not in out
        assert "abc123" not in out
        assert "[REDACTED]" in out


class TestReliabilityEndpoints:
    def test_admin_summary_and_authz(self, client, raw_client, make_agent_with_key, agent_client):
        r = client.get("/api/admin/reliability")
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["database"] == "ok"
        assert "memory_sync" in body and "jobs" in body and "recent_errors" in body
        assert raw_client.get("/api/admin/reliability").status_code == 401
        assert raw_client.get("/health/deps").status_code == 401
        assert client.get("/health/deps").status_code == 200
        _, key = make_agent_with_key("rel-agent")
        assert agent_client(key).get("/api/admin/reliability").status_code in (401, 403)

    def test_jobs_endpoints(self, client, db_setup):
        db = db_setup["factory"]()
        try:
            job = job_service.enqueue(db, "geniffy_sync", {"memory_id": 999999}, dedupe_key="geniffy_sync:memory:999999", max_attempts=1)
            job_id = job.id
        finally:
            db.close()
        r = client.get("/api/admin/jobs?status=pending")
        assert r.status_code == 200 and r.json()["total"] == 1
        r = client.post(f"/api/admin/jobs/{job_id}/retry")
        assert r.status_code == 200 and r.json()["status"] == "pending"
        assert client.post("/api/admin/jobs/999999/retry").status_code == 404


# ------------------------------------------------------- sync recovery

class TestSyncRecovery:
    def test_failure_persists_then_job_recovers_without_duplicates(self, db_setup, fake_geniffy, make_agent_with_key, agent_client):
        agent, key = make_agent_with_key("sync-agent")
        fake_geniffy.fail_save = True
        c = agent_client(key)
        r = c.post("/api/agent/knowledge", json={
            "agent_id": "sync-agent",
            "title": "Cache layer note",
            "content": "The session cache layer uses Redis towers for fast lookups.",
        })
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["status"] == "sync_failed"
        mem_id = body["memory_id"]

        db = db_setup["factory"]()
        try:
            mem = db.get(Memory, mem_id)
            assert mem.sync_status == SYNC_FAILED
            assert mem.sync_error
            job = db.scalar(select(BackgroundJob).where(BackgroundJob.dedupe_key == f"geniffy_sync:memory:{mem_id}"))
            assert job is not None and job.status == JOB_PENDING
        finally:
            db.close()

        # Geniffy recovers; worker processes the persisted job.
        fake_geniffy.fail_save = False
        db = db_setup["factory"]()
        try:
            summary = job_service.process_due_jobs(db, worker_id="test-worker")
            assert summary["completed"] >= 1
            mem = db.get(Memory, mem_id)
            assert mem.sync_status == SYNC_SYNCED
            assert mem.geniffy_source_id
            assert mem.agent_id == "sync-agent"
            saves_after_recovery = fake_geniffy.save_calls
            # Idempotent retry: no further Geniffy save, no duplicate row.
            from app.services.memory_service import retry_sync
            again = retry_sync(db, mem_id)
            assert again["sync_status"] == "synced"
            assert fake_geniffy.save_calls == saves_after_recovery
            count = db.scalar(select(func.count()).select_from(Memory).where(Memory.title == "Cache layer note"))
            assert count == 1
        finally:
            db.close()

    def test_job_retry_limit_then_admin_retry(self, client, db_setup, fake_geniffy):
        db = db_setup["factory"]()
        try:
            job = job_service.enqueue(db, "geniffy_sync", {"memory_id": 424242}, dedupe_key="geniffy_sync:memory:424242", max_attempts=2)
            job_id = job.id
            job_service.process_due_jobs(db, worker_id="w1")
            row = db.get(BackgroundJob, job_id)
            assert row.status == JOB_PENDING and row.attempts == 1  # rescheduled w/ backoff
            row.available_at = utcnow()
            db.commit()
            job_service.process_due_jobs(db, worker_id="w1")
            row = db.get(BackgroundJob, job_id)
            assert row.status == JOB_FAILED and row.attempts == 2
            assert row.last_error
        finally:
            db.close()
        r = client.post(f"/api/admin/jobs/{job_id}/retry")
        assert r.status_code == 200 and r.json()["status"] == "pending" and r.json()["attempts"] == 0

    def test_duplicate_worker_prevention_and_lease_expiry(self, db_setup):
        from datetime import timedelta

        db = db_setup["factory"]()
        try:
            job = job_service.enqueue(db, "geniffy_sync", {"memory_id": 777}, dedupe_key="geniffy_sync:memory:777")
            first = job_service.claim_next_job(db, "worker-a")
            assert first is not None and first.id == job.id and first.status == JOB_RUNNING
            second = job_service.claim_next_job(db, "worker-b")
            assert second is None  # already claimed: no double processing
            # Expire the lease as if worker-a crashed; another worker reclaims.
            row = db.get(BackgroundJob, job.id)
            row.lease_expires_at = utcnow() - timedelta(seconds=1)
            db.commit()
            reclaimed = job_service.claim_next_job(db, "worker-b")
            assert reclaimed is not None and reclaimed.id == job.id and reclaimed.claimed_by == "worker-b"
        finally:
            db.close()

    def test_enqueue_dedupes_pending_work(self, db_setup):
        db = db_setup["factory"]()
        try:
            j1 = job_service.enqueue_memory_sync(db, 31337)
            j2 = job_service.enqueue_memory_sync(db, 31337)
            assert j1.id == j2.id
            count = db.scalar(select(func.count()).select_from(BackgroundJob))
            assert count == 1
        finally:
            db.close()


# ------------------------------------------------------------- idempotency

class TestIdempotency:
    def test_knowledge_replay_and_conflict(self, db_setup, fake_geniffy, make_agent_with_key, agent_client):
        _, key = make_agent_with_key("idem-agent")
        c = agent_client(key)
        payload = {"agent_id": "idem-agent", "title": "Idem note", "content": "Idempotency replay protection note for knowledge saves."}
        headers = {"Idempotency-Key": "key-001"}
        r1 = c.post("/api/agent/knowledge", json=payload, headers=headers)
        assert r1.status_code == 200, r1.text
        saves = fake_geniffy.save_calls
        r2 = c.post("/api/agent/knowledge", json=payload, headers=headers)
        assert r2.status_code == 200
        assert r2.json()["memory_id"] == r1.json()["memory_id"]
        assert fake_geniffy.save_calls == saves  # replay: no second Geniffy save
        db = db_setup["factory"]()
        try:
            count = db.scalar(select(func.count()).select_from(Memory).where(Memory.title == "Idem note"))
            assert count == 1
        finally:
            db.close()
        conflict = c.post("/api/agent/knowledge", json={**payload, "content": "Totally different content here."}, headers=headers)
        assert conflict.status_code == 409

    def test_task_completion_replay_no_duplicate_capture(self, db_setup, fake_geniffy, make_agent_with_key, agent_client):
        _, key = make_agent_with_key("task-idem-agent")
        c = agent_client(key)
        r = c.post("/api/agent/tasks", json={"agent_id": "task-idem-agent", "title": "Ship cache", "task_ref": "task-idem-1"})
        assert r.status_code == 200, r.text
        finding = "Implemented the Redis session cache layer with towers for fast session lookups."
        body = {"agent_id": "task-idem-agent", "accomplished": [finding]}
        r1 = c.post("/api/agent/tasks/task-idem-1/complete", json=body)
        assert r1.status_code == 200, r1.text
        assert r1.json()["capture_summary"]["saved"] == 1, r1.json()
        r2 = c.post("/api/agent/tasks/task-idem-1/complete", json=body)
        assert r2.status_code == 200
        assert r2.json()["capture_summary"]["saved"] == 1
        db = db_setup["factory"]()
        try:
            count = db.scalar(select(func.count()).select_from(Memory).where(Memory.content == finding))
            assert count == 1
        finally:
            db.close()


# -------------------------------------------------------------- concurrency

class TestConcurrency:
    def test_concurrent_duplicate_relationship_submissions(self, db_setup, fake_geniffy, make_agent_with_key):
        from app.services import relationship_service

        _, key = make_agent_with_key("conc-agent")
        db = db_setup["factory"]()
        try:
            from app.services.memory_service import create_memory
            m1 = create_memory(db, "Alpha unique content about zebra caches and towers one.", "Zebra one", "conc-agent")
            m2 = create_memory(db, "Beta unique content about zebra caches and towers two.", "Zebra two", "conc-agent")
        finally:
            db.close()

        def declare():
            s = db_setup["factory"]()
            try:
                rel, _ = relationship_service.declare_relationship(
                    s, m1["id"], m2["id"], "related_to", actor_agent_id="conc-agent", actor_kind="agent", actor_label="conc-agent", explanation="thread"
                )
                return rel.id
            finally:
                s.close()

        results, errors = _run_threads([declare, declare])
        assert len(set(results)) == 1  # both threads got the same single row
        db = db_setup["factory"]()
        try:
            from app.models.memory_relationship import MemoryRelationship
            count = db.scalar(
                select(func.count()).select_from(MemoryRelationship).where(
                    MemoryRelationship.source_memory_id == min(m1["id"], m2["id"]),
                    MemoryRelationship.target_memory_id == max(m1["id"], m2["id"]),
                    MemoryRelationship.relationship_type == "related_to",
                )
            )
            assert count == 1
        finally:
            db.close()

    def test_concurrent_task_completion(self, db_setup, fake_geniffy, make_agent_with_key, agent_client):
        _, key = make_agent_with_key("conc-task-agent")
        c = agent_client(key)
        r = c.post("/api/agent/tasks", json={"agent_id": "conc-task-agent", "title": "Concurrent ship", "task_ref": "conc-task-1"})
        assert r.status_code == 200, r.text
        finding = "Concurrent threads completed the same task exactly once with this finding."
        body = {"agent_id": "conc-task-agent", "accomplished": [finding]}

        def complete():
            client = agent_client(key)
            resp = client.post("/api/agent/tasks/conc-task-1/complete", json=body)
            assert resp.status_code == 200, resp.text
            return resp.json()["capture_summary"]["saved"]

        results, errors = _run_threads([complete, complete])
        assert errors[0] is None and errors[1] is None
        assert results == [1, 1]  # winner captured, replay reports same capture
        db = db_setup["factory"]()
        try:
            count = db.scalar(select(func.count()).select_from(Memory).where(Memory.content == finding))
            assert count == 1
            final = task_service.get_task(db, "conc-task-1")
            assert final.status == "completed"
        finally:
            db.close()

    def test_concurrent_conflicting_review_decisions(self, db_setup, fake_geniffy, make_agent_with_key):
        from app.services import relationship_service
        from app.services.memory_service import create_memory

        _, key = make_agent_with_key("conc-rev-agent")
        db = db_setup["factory"]()
        try:
            m1 = create_memory(db, "First memory about complete cache rollout status.", "Rollout one", "conc-rev-agent")
            m2 = create_memory(db, "Second memory about incomplete cache rollout status.", "Rollout two", "conc-rev-agent")
            rel, _ = relationship_service.declare_relationship(
                db, m1["id"], m2["id"], "contradicts", actor_agent_id="conc-rev-agent", actor_kind="agent", actor_label="conc-rev-agent", explanation="conflict"
            )
            rel_id = rel.id
        finally:
            db.close()

        def review(decision):
            s = db_setup["factory"]()
            try:
                return relationship_service.review_relationship(s, rel_id, decision, "reviewer-x")
            finally:
                s.close()

        results, errors = _run_threads([lambda: review("approve"), lambda: review("reject")])
        successes = [r for r in results if r is not None]
        failures = [e for e in errors if e is not None]
        assert len(successes) == 1 and len(failures) == 1
        db = db_setup["factory"]()
        try:
            final = relationship_service.get_relationship(db, rel_id)
            assert final.reviewed_by == "reviewer-x"
            assert final.review_status in ("approved", "rejected")
            # Sequential replay of the winning decision is idempotent;
            # the losing decision now conflicts terminally.
            winner = "approve" if final.review_status == "approved" else "reject"
            again = relationship_service.review_relationship(db, rel_id, winner, "reviewer-x")
            assert again.id == rel_id
            with pytest.raises(ValueError):
                relationship_service.review_relationship(db, rel_id, "resolve", "reviewer-x")
        finally:
            db.close()

    def test_concurrent_duplicate_workspace_membership(self, client, db_setup, make_agent):
        make_agent("conc-member-agent", "Conc Member", "ai")
        db = db_setup["factory"]()
        try:
            from app.models.human_user import HumanUser
            from app.services.workspace_service import create_workspace

            db.add(HumanUser(user_id="usr_conc_owner", email="conc-owner@example.com", name="Conc Owner", password_hash="unused-test-hash", active=True))
            db.commit()
            ws = create_workspace(db, "Conc WS", "", "usr_conc_owner")
            ws_id = ws.id
        finally:
            db.close()

        def add():
            s = db_setup["factory"]()
            try:
                from app.models.workspace import MembershipRole
                from app.services.workspace_service import add_member, get_membership

                owner = get_membership(s, ws_id, human_user_id="usr_conc_owner")
                m = add_member(s, ws_id, owner, agent_id="conc-member-agent", role=MembershipRole.MEMBER)
                return m.id
            finally:
                s.close()

        results, errors = _run_threads([add, add])
        assert len([r for r in results if r is not None]) == 1
        db = db_setup["factory"]()
        try:
            from app.models.workspace import WorkspaceMembership
            count = db.scalar(
                select(func.count()).select_from(WorkspaceMembership).where(
                    WorkspaceMembership.workspace_id == ws_id,
                    WorkspaceMembership.agent_id == "conc-member-agent",
                )
            )
            assert count == 1
        finally:
            db.close()


# ------------------------------------------------------------------ backup

class TestBackupRestore:
    def test_backup_then_isolated_restore_counts_match(self, db_setup, tmp_path, make_agent):
        make_agent("backup-agent", "Backup Agent", "ai")
        db = db_setup["factory"]()
        try:
            from app.services.memory_service import create_memory
            create_memory(db, "Backup verification memory content that must survive restore.", "Backup note", "backup-agent")
        finally:
            db.close()

        backup_path = str(tmp_path / "backup.db")
        meta = backup_sqlite(str(db_setup["db_file"]), backup_path)
        assert meta["counts"]["memories"] >= 1
        assert meta["counts"]["alembic_version"] is not None or "alembic_version" in meta["counts"]

        target = str(tmp_path / "restored.db")
        result = restore_sqlite(backup_path, target)
        assert result["integrity_check"] == "ok"
        assert result["counts"]["memories"] == meta["counts"]["memories"]
        assert result["counts"]["agents"] == meta["counts"]["agents"]
        # Refuses to clobber an existing target without overwrite.
        with pytest.raises(FileExistsError):
            restore_sqlite(backup_path, target)
