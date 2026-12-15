from sqlalchemy import select

from app.models.memory import Memory
from app.models.memory_history import MemoryHistory


def _set_geniffy_id(db_setup, memory_db_id, geniffy_id):
    session = db_setup["factory"]()
    try:
        memory = session.get(Memory, memory_db_id)
        memory.geniffy_id = geniffy_id
        session.commit()
    finally:
        session.close()


def _get_row(db_setup, memory_db_id):
    session = db_setup["factory"]()
    try:
        return session.get(Memory, memory_db_id)
    finally:
        session.close()


def test_create_memory_sync_success(client, fake_geniffy, make_agent, db_setup):
    make_agent()
    response = client.post(
        "/api/memories/",
        json={"text": "A synced memory", "title": "Synced", "agent_id": "agent-1"},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["sync_status"] == "synced"
    assert body["status"] == "saved"
    assert fake_geniffy.save_calls == 1

    row = _get_row(db_setup, body["db_id"])
    assert row.sync_status == "synced"
    assert row.geniffy_source_id == "hash-1"
    assert row.agent_id == "agent-1"
    assert row.sync_error is None


def test_create_memory_sync_failure_retains_failed_record(client, fake_geniffy, db_setup):
    fake_geniffy.fail_save = True
    response = client.post(
        "/api/memories/",
        json={"text": "Will fail to sync", "title": "Failed"},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["sync_status"] == "failed"
    assert body["status"] == "sync_failed"
    assert body["sync_error"]

    row = _get_row(db_setup, body["db_id"])
    assert row is not None
    assert row.sync_status == "failed"
    assert row.content == "Will fail to sync"


def test_retry_sync_after_failure_and_idempotency(client, fake_geniffy, db_setup):
    fake_geniffy.fail_save = True
    created = client.post("/api/memories/", json={"text": "Retry me"}).json()
    db_id = created["db_id"]
    assert created["sync_status"] == "failed"

    fake_geniffy.fail_save = False
    response = client.post(f"/api/memories/{db_id}/retry-sync")
    assert response.status_code == 200
    assert response.json()["sync_status"] == "synced"
    assert fake_geniffy.save_calls == 2

    response = client.post(f"/api/memories/{db_id}/retry-sync")
    assert response.json()["sync_status"] == "synced"
    assert fake_geniffy.save_calls == 2


def test_retry_sync_with_existing_geniffy_ref_does_not_duplicate(client, fake_geniffy, db_setup):
    created = client.post("/api/memories/", json={"text": "Crash window"}).json()
    db_id = created["db_id"]
    session = db_setup["factory"]()
    row = session.get(Memory, db_id)
    row.sync_status = "failed"
    row.sync_error = "simulated crash after Geniffy save"
    session.commit()
    session.close()

    calls_before = fake_geniffy.save_calls
    response = client.post(f"/api/memories/{db_id}/retry-sync")
    assert response.json()["sync_status"] == "synced"
    assert fake_geniffy.save_calls == calls_before


def test_create_memory_unknown_agent_rejected(client, fake_geniffy):
    response = client.post(
        "/api/memories/", json={"text": "x", "agent_id": "ghost-agent"}
    )
    assert response.status_code == 400
    assert fake_geniffy.save_calls == 0


def test_listing_pagination_and_filters(client, fake_geniffy, make_agent, db_setup):
    make_agent()
    for i in range(3):
        client.post(
            "/api/memories/",
            json={"text": f"memory {i}", "agent_id": "agent-1" if i < 2 else None},
        )
    fake_geniffy.fail_save = True
    client.post("/api/memories/", json={"text": "failed one"})

    response = client.get("/api/memories/?limit=2&cursor=0")
    body = response.json()
    assert body["total"] == 4
    assert len(body["memories"]) == 2
    assert body["next_cursor"] == 2

    response = client.get("/api/memories/?limit=2&cursor=2")
    assert len(response.json()["memories"]) == 2
    assert response.json()["next_cursor"] is None

    response = client.get("/api/memories/?agent_id=agent-1")
    assert response.json()["total"] == 2

    response = client.get("/api/memories/?sync_status=failed")
    assert response.json()["total"] == 1
    assert response.json()["memories"][0]["sync_status"] == "failed"


def test_detail_by_database_id(client, fake_geniffy):
    created = client.post("/api/memories/", json={"text": "detail me", "title": "Detail"}).json()
    response = client.get(f"/api/memories/{created['db_id']}")
    assert response.status_code == 200
    body = response.json()
    assert body["content"] == "detail me"
    assert body["title"] == "Detail"
    assert body["sync_status"] == "synced"
    assert body["history"] == []

    response = client.get("/api/memories/999999")
    assert response.status_code == 404


def test_search_enrichment_backfills_unmatched_geniffy_result(client, fake_geniffy, db_setup):
    fake_geniffy.search_results = [
        {
            "id": 555,
            "text": "Pre-existing Geniffy memory",
            "kind": "plan",
            "about": "Legacy",
            "status": "current",
            "source": {"id": "hash-old", "kind": "note", "title": "Legacy", "labels": {}},
        }
    ]
    first = client.get("/api/memories/search?query=legacy").json()["results"]
    assert len(first) == 1
    assert first[0]["db_id"] is not None
    assert first[0]["text"] == "Pre-existing Geniffy memory"

    second = client.get("/api/memories/search?query=legacy").json()["results"]
    assert second[0]["db_id"] == first[0]["db_id"]

    session = db_setup["factory"]()
    try:
        assert session.scalar(select(Memory).where(Memory.geniffy_id == 555)) is not None
    finally:
        session.close()


def test_search_matches_local_record_and_backfills_geniffy_id(client, fake_geniffy, db_setup):
    created = client.post("/api/memories/", json={"text": "local memory"}).json()
    row = _get_row(db_setup, created["db_id"])
    source_hash = row.geniffy_source_id

    fake_geniffy.search_results = [
        {
            "id": 777,
            "text": "local memory",
            "kind": "plan",
            "about": "t",
            "status": "current",
            "source": {"id": source_hash, "kind": "note", "title": "t", "labels": {}},
        }
    ]
    results = client.get("/api/memories/search?query=local").json()["results"]
    assert results[0]["db_id"] == created["db_id"]
    assert _get_row(db_setup, created["db_id"]).geniffy_id == 777


def test_context_passthrough(client, fake_geniffy, make_agent):
    make_agent()
    response = client.get("/api/memories/context?question=what+do+we+know&agent_id=agent-1")
    assert response.status_code == 200
    assert response.json()["context"] == "fake geniffy context"


def test_correction_records_history_and_syncs(client, fake_geniffy, db_setup):
    created = client.post("/api/memories/", json={"text": "original text"}).json()
    db_id = created["db_id"]
    _set_geniffy_id(db_setup, db_id, 4242)

    response = client.patch(f"/api/memories/{db_id}", json={"text": "corrected text"})
    assert response.status_code == 200
    body = response.json()
    assert body["content"] == "corrected text"
    assert body["sync_status"] == "synced"
    assert fake_geniffy.correct_calls == 1
    assert len(body["history"]) == 1
    assert body["history"][0]["previous_text"] == "original text"
    assert body["history"][0]["text"] == "corrected text"

    session = db_setup["factory"]()
    try:
        history = session.scalars(select(MemoryHistory)).all()
        assert len(history) == 1
    finally:
        session.close()


def test_correction_geniffy_failure_keeps_local_content_and_history(client, fake_geniffy, db_setup):
    created = client.post("/api/memories/", json={"text": "v1"}).json()
    db_id = created["db_id"]
    _set_geniffy_id(db_setup, db_id, 4242)
    fake_geniffy.fail_correct = True

    response = client.patch(f"/api/memories/{db_id}", json={"text": "v2"})
    assert response.status_code == 200
    body = response.json()
    assert body["content"] == "v2"
    assert body["sync_status"] == "failed"
    assert len(body["history"]) == 1


def test_deletion_soft_deletes_and_preserves_history(client, fake_geniffy, db_setup):
    created = client.post("/api/memories/", json={"text": "to delete"}).json()
    db_id = created["db_id"]
    _set_geniffy_id(db_setup, db_id, 3131)
    client.patch(f"/api/memories/{db_id}", json={"text": "edited then deleted"})

    response = client.delete(f"/api/memories/{db_id}")
    assert response.status_code == 200
    assert response.json()["status"] == "deleted"
    assert response.json()["geniffy_deleted"] is True
    assert fake_geniffy.delete_calls == 1

    listing = client.get("/api/memories/").json()
    assert listing["total"] == 0

    assert client.get(f"/api/memories/{db_id}").status_code == 404

    session = db_setup["factory"]()
    try:
        row = session.get(Memory, db_id)
        assert row is not None
        assert row.deleted_at is not None
        history = session.scalars(select(MemoryHistory)).all()
        assert len(history) == 1
    finally:
        session.close()


def test_deletion_geniffy_failure_retains_active_record(client, fake_geniffy, db_setup):
    created = client.post("/api/memories/", json={"text": "keep me"}).json()
    db_id = created["db_id"]
    _set_geniffy_id(db_setup, db_id, 2222)
    fake_geniffy.fail_delete = True

    response = client.delete(f"/api/memories/{db_id}")
    assert response.status_code == 502

    listing = client.get("/api/memories/").json()
    assert listing["total"] == 1
    assert listing["memories"][0]["sync_status"] == "failed"
