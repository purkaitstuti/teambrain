"""Synthetic migrations on isolated SQLite. No production provider or database."""
from concurrent.futures import ThreadPoolExecutor
from threading import Event
from unittest.mock import Mock

import pytest
from geniffy import NotFoundError
from sqlalchemy import select

from app.models import Agent, HumanUser, Memory, MemoryHistory
from app.security import Principal
from app.services import geniffy_service as provider, job_service, memory_service
from scripts.migrate_memories import run_migration
from test_mcp_and_isolation import _setup_users_and_workspaces


@pytest.fixture()
def remote(monkeypatch):
    sources = {}

    def lookup(key):
        if key not in sources:
            raise NotFoundError("missing")
        return sources[key]

    def by_id(sid):
        return next(s for s in sources.values() if s["id"] == sid)

    def submit(content, title, labels, external):
        assert external and external not in sources
        sources[external] = dict(id=f"source-{len(sources)}", external_id=external,
                                 status="learned", text=content)
        return sources[external]

    monkeypatch.setattr(provider, "submit_source", Mock(side_effect=submit))
    monkeypatch.setattr(provider, "get_source_by_external_id", lookup)
    monkeypatch.setattr(provider, "get_source", by_id)
    monkeypatch.setattr(provider, "get_source_text", lambda sid: by_id(sid)["text"])
    return sources


@pytest.fixture()
def factory(db_setup):
    return db_setup["factory"]


def seed(factory, *rows):
    with factory() as db:
        db.add_all(rows)
        db.commit()


def test_read_only_inventory_and_lifecycle_exclusions(factory, remote):
    seed(factory, Memory(content="eligible"), Memory(content="deleted", deleted_at=memory_service.utcnow()),
         Memory(content="pending", extra_metadata={"deletion_pending": True}),
         Memory(content="historical", lifecycle_status="superseded"),
         Memory(content="untraceable", sync_status="failed", sync_attempts=1),
         Memory(content="missing", sync_status="synced"))
    with factory() as db:
        before = db.execute(select(Memory.__table__)).all()
    dry = run_migration(factory)
    assert dry["total"] == 6 and dry["accepted"] == 0
    assert dry["counts"] == dict(verified=0, needs_migration=1, reconcile=2, awaiting_indexing=0,
                                 failed=0, deleted=1, deletion_pending=1, superseded=1)
    with factory() as db:
        assert before == db.execute(select(Memory.__table__)).all()
    provider.submit_source.assert_not_called()
    first = run_migration(factory, apply=True, limit=2)
    assert first["next_after_id"] == 2 and first["accepted"] == 1
    rest = run_migration(factory, apply=True, after_id=2, through_id=first["through_id"])
    assert rest["accepted"] == 0 and rest["next_after_id"] is None
    assert [s["text"] for s in remote.values()] == ["eligible"]


def test_migrate_preserves_identity_history_permissions_and_remote_reads(factory, db_setup, remote, monkeypatch):
    ids = _setup_users_and_workspaces(db_setup)
    shared = Memory(content="project note", title="Note", kind="plan", human_user_id="iso-u1",
                    workspace_id=ids["ws_shared_id"], extra_metadata={"tags": ["task5"]})
    private = Memory(content="private", agent_id="chatgpt-1", workspace_id=ids["ws_shared_id"],
                     extra_metadata={"visibility": "private"})
    secret = Memory(content="secret", agent_id="chatgpt-1", workspace_id=ids["ws_secret_id"])
    seed(factory, shared, private, secret)
    seed(factory, MemoryHistory(memory_id=shared.id, previous_content="draft", new_content=shared.content))
    assert run_migration(factory, apply=True)["counts"]["verified"] == 3
    assert run_migration(factory, apply=True)["accepted"] == 0
    assert len(remote) == provider.submit_source.call_count == 3
    hits = [dict(id=n, source={"id": s["id"]}, text=s["text"]) for n, s in enumerate(remote.values(), 10)]
    monkeypatch.setattr(provider, "search_memories", lambda *args: hits)
    with factory() as db:
        m = db.get(Memory, shared.id)
        assert (m.id, m.title, m.kind, m.workspace_id, m.created_at, m.updated_at, m.content) == (
            shared.id, shared.title, shared.kind, shared.workspace_id, shared.created_at.replace(tzinfo=None),
            shared.updated_at.replace(tzinfo=None), shared.content)
        assert m.extra_metadata["tags"] == ["task5"] and m.history[0].previous_content == "draft"
        assert db.get(Memory, private.id).agent_id == "chatgpt-1"
        assert db.get(Memory, private.id).extra_metadata["visibility"] == "private"
        m.content = "stale"
        db.commit()
        human = Principal(kind="human", human=db.scalar(select(HumanUser).where(HumanUser.user_id == "iso-u2")))
        agent = Principal(kind="agent", agent=db.scalar(select(Agent).where(Agent.agent_id == "claude-2")))
        for principal in (human, agent):
            result = memory_service.get_memory_detail(db, shared.id, principal=principal)
            assert result["content"] == "project note" and result["content_source"] == "geniffy"
            assert result["human_user_id"] == "iso-u1"
            assert memory_service.get_context_bundle(db, "project", principal=principal)["context"] == "project note"
            assert memory_service.list_memories(db, principal=principal)["total"] == 1
            for denied in (private.id, secret.id):
                with pytest.raises(memory_service.MemoryNotFoundError):
                    memory_service.get_memory_detail(db, denied, principal=principal)


def test_verify_existing_source_integer_and_stale_local_without_reupload(factory, remote, monkeypatch):
    remote["stable"] = dict(external_id="stable", id="sid", status="learned", text="original")
    m = Memory(content="original", geniffy_source_id="sid", geniffy_id=45, sync_status="synced",
               extra_metadata={"external_id": "stable"})
    seed(factory, m)
    fact = dict(id=45, text="one derived fact", source={"id": "sid"})
    monkeypatch.setattr(provider, "get_memory", lambda _: {"memory": fact})
    assert run_migration(factory, apply=True)["counts"]["verified"] == 1
    with factory() as db:
        row = db.get(Memory, m.id)
        row.content = "stale"
        db.commit()
    assert run_migration(factory, apply=True)["records"][0]["reason"] == "content_differs"
    fact["source"]["id"] = "different"
    assert run_migration(factory)["records"][0]["reason"] == "integer_source_mismatch"
    with factory() as db:
        row = db.get(Memory, m.id)
        assert row.geniffy_id == 45 and row.geniffy_source_id == "sid"
    assert remote["stable"]["text"] == "original"
    provider.submit_source.assert_not_called()


def test_ambiguous_and_missing_references_fail_closed(factory, remote):
    seed(factory, Memory(content="a", extra_metadata={"external_id": "duplicate"}),
         Memory(content="b", extra_metadata={"external_id": "duplicate"}),
         Memory(content="c", geniffy_source_id="same"),
         Memory(content="d", geniffy_source_id="same", deleted_at=memory_service.utcnow()),
         Memory(content="e", sync_status="synced", extra_metadata={"external_id": "missing"}),
         Memory(content="f", geniffy_source_id="old", extra_metadata={"external_id": "wrong"}))
    remote["wrong"] = dict(id="another", status="learned", external_id="wrong", text="f")
    result = run_migration(factory, apply=True)
    assert [r["reason"] for r in result["records"]] == [
        "ambiguous_owner", "ambiguous_owner", "ambiguous_owner", "deleted", "missing_remote_source", "source_mismatch"]
    provider.submit_source.assert_not_called()


def test_restart_after_remote_acceptance_before_local_commit(factory, remote, monkeypatch):
    m = Memory(content="uncertain")
    seed(factory, m)
    submit = provider.submit_source

    def crash(*args):
        with factory() as other:
            assert other.get(Memory, m.id).extra_metadata["external_id"] == args[-1]
        submit(*args)
        raise KeyboardInterrupt

    monkeypatch.setattr(provider, "submit_source", crash)
    with pytest.raises(KeyboardInterrupt):
        run_migration(factory, apply=True)
    assert run_migration(factory)["records"][0]["reason"] == "link_only"
    resumed = run_migration(factory, apply=True)
    assert resumed["accepted"] == 0 and resumed["counts"]["verified"] == 1
    submit.assert_called_once()


def test_outage_delayed_indexing_and_queued_retry(factory, remote, monkeypatch):
    m = Memory(content="delayed", sync_status="failed", extra_metadata={"external_id": "stable"})
    seed(factory, m)
    with monkeypatch.context() as patch:
        patch.setattr(provider, "get_source_by_external_id", Mock(side_effect=TimeoutError))
        assert run_migration(factory, apply=True)["counts"]["failed"] == 1
        provider.submit_source.assert_not_called()
    submit = provider.submit_source

    def delayed(*args):
        source = submit(*args)
        source["status"] = "reading"
        return source

    monkeypatch.setattr(provider, "submit_source", delayed)
    accepted = run_migration(factory, apply=True)
    assert accepted["accepted"] == 1 and accepted["counts"]["awaiting_indexing"] == 1
    with factory() as db:
        assert db.get(Memory, m.id).sync_status != "synced"
        job_service.enqueue_memory_sync(db, m.id)
        job_service.process_due_jobs(db, max_jobs=1)
        assert job_service.enqueue_stale_sync_jobs(db, older_than_seconds=0) == 0
    remote["stable"]["status"] = "learned"
    assert run_migration(factory, apply=True)["counts"]["verified"] == 1
    submit.assert_called_once()


def test_overlapping_migrations_submit_once(factory, remote, monkeypatch):
    seed(factory, Memory(content="overlap", extra_metadata={"external_id": "stable"}))
    entered, release = Event(), Event()
    submit = provider.submit_source

    def slow_submit(*args):
        entered.set()
        assert release.wait(5)
        return submit(*args)

    monkeypatch.setattr(provider, "submit_source", slow_submit)
    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(run_migration, factory, apply=True)
        assert entered.wait(5)
        second = pool.submit(run_migration, factory, apply=True)
        release.set()
        for task in (first, second):
            assert task.result(timeout=10)["counts"]["verified"] == 1
    submit.assert_called_once()


def test_legacy_source_key_recovered_and_queued_retry_cannot_replace_remote(factory, remote, monkeypatch):
    legacy = Memory(content="original", geniffy_source_id="sid", sync_status="synced")
    uncertain = Memory(content="outdated", sync_status="failed", extra_metadata={"external_id": "second"})
    seed(factory, legacy, uncertain)
    remote["first"] = dict(id="sid", external_id="first", text="original", status="learned")
    remote["second"] = dict(id="other", external_id="second", text="newer", status="learned")
    monkeypatch.setattr(provider, "save_memory", Mock(side_effect=AssertionError("unexpected save")))
    with factory() as db:
        job_service.enqueue_memory_sync(db, uncertain.id)
        job_service.process_due_jobs(db, max_jobs=1)
    provider.save_memory.assert_not_called()
    result = run_migration(factory, apply=True)
    assert [r["reason"] for r in result["records"]] == ["link_recovered", "content_differs"]
    with factory() as db:
        assert db.get(Memory, legacy.id).extra_metadata["external_id"] == "first"
        assert db.get(Memory, uncertain.id).geniffy_source_id is None
    provider.submit_source.assert_not_called()


def test_deletion_between_receipt_and_verification_stops_migration(factory, remote, monkeypatch):
    from scripts import migrate_memories
    m = Memory(content="soon deleted")
    seed(factory, m)
    checkpoint = migrate_memories._save_progress

    def interrupt(db, row, state, **kwargs):
        checkpoint(db, row, state, **kwargs)
        if state == "accepted":
            with factory() as other:
                pending = other.get(Memory, m.id)
                pending.extra_metadata = {**pending.extra_metadata, "deletion_pending": True}
                other.commit()

    monkeypatch.setattr(migrate_memories, "_save_progress", interrupt)
    for _ in range(2):
        assert run_migration(factory, apply=True)["counts"]["deletion_pending"] == 1
    with factory() as db:
        assert db.get(Memory, m.id).sync_status != "synced"
    provider.submit_source.assert_called_once()
