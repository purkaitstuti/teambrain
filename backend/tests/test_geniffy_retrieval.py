"""Geniffy-primary retrieval tests, with isolated SQLite and mocked provider."""

from unittest.mock import Mock

from app.models.memory import Memory
from app.models.agent import utcnow
from app.services import geniffy_service


def _hit(source, text, memory_id=701):
    return {"id": memory_id, "text": text, "source": {"id": source}}


def test_search_listing_and_detail_use_provider_content(client, fake_geniffy, db_setup):
    created = client.post("/api/memories/", json={"text": "remote original"}).json()
    memory_id, source = created["db_id"], created["source_id"]
    with db_setup["factory"]() as db:
        db.get(Memory, memory_id).content = "stale local"
        db.commit()
    fake_geniffy.search_results = [_hit(source, "remote semantic result")]
    search = client.get("/api/memories/search?query=remote").json()["results"]
    # Do not return a combined fact that isn't in the authorized source.
    assert search[0]["content"] == "remote original"
    assert search[0]["content_source"] == "geniffy"
    listing = client.get("/api/memories/").json()["memories"]
    assert listing[0]["content"] == "remote original"
    detail = client.get(f"/api/memories/{memory_id}").json()
    assert detail["content"] == "remote original"
    assert detail["retrieval_status"] == "available"


def test_filtered_context_rejects_unknown_deleted_pending_and_duplicate_sources(client, fake_geniffy, db_setup):
    created = client.post("/api/memories/", json={"text": "trusted"}).json()
    with db_setup["factory"]() as db:
        deleted = Memory(content="deleted local", geniffy_source_id="deleted-source", deleted_at=utcnow(), extra_metadata={}, sync_status="synced")
        pending = Memory(content="pending local", geniffy_source_id="pending-source", extra_metadata={"deletion_pending": True}, sync_status="synced")
        db.add_all([deleted, pending])
        db.commit()
        deleted_id, pending_id = deleted.id, pending.id
    source = created["source_id"]
    fake_geniffy.search_results = [_hit(source, "trusted", 701), _hit(source, "another derived fact", 702),
                                   _hit("unknown", "untrusted", 703), _hit("deleted-source", "deleted secret", 704),
                                   _hit("pending-source", "pending secret", 705)]
    results = client.get("/api/memories/search?query=anything").json()["results"]
    assert [r["content"] for r in results] == ["trusted"]
    context = client.get("/api/memories/context?question=anything").json()["context"]
    assert context == "trusted"
    listed = client.get("/api/memories/").json()["memories"]
    assert [m["id"] for m in listed] == [created["db_id"]]
    assert client.get(f"/api/memories/{deleted_id}").status_code == 404
    assert client.get(f"/api/memories/{pending_id}").status_code == 404


def test_delayed_or_unavailable_remote_content_is_explicit(client, fake_geniffy, monkeypatch):
    created = client.post("/api/memories/", json={"text": "local"}).json()
    def unavailable(*args, **kwargs):
        raise RuntimeError("provider unavailable")
    monkeypatch.setattr(geniffy_service, "get_source_text", unavailable)
    detail = client.get(f"/api/memories/{created['db_id']}").json()
    assert detail["content"] is None
    assert detail["retrieval_status"] == "unavailable"
    monkeypatch.setattr(geniffy_service, "search_memories", unavailable)
    assert client.get("/api/memories/search?query=local").status_code == 502
    assert client.get("/api/memories/context?question=local").status_code == 502


def test_integer_detail_uses_nested_provider_memory(client, fake_geniffy, db_setup):
    created = client.post("/api/memories/", json={"text": "old"}).json()
    with db_setup["factory"]() as db:
        db.get(Memory, created["db_id"]).geniffy_id = 900
        db.commit()
    fake_geniffy.known_memories[900] = {"memory": _hit(created["source_id"], "corrected remotely", 900), "history": []}
    fake_geniffy.source_texts[created["source_id"]] = "corrected remotely"
    result = client.get(f"/api/memories/{created['db_id']}").json()
    assert result["content"] == "corrected remotely"
    assert result["id"] == created["db_id"]


def test_ambiguous_source_and_superseded_memory_are_not_returned(client, fake_geniffy, db_setup):
    created = client.post("/api/memories/", json={"text": "live"}).json()
    with db_setup["factory"]() as db:
        db.add(Memory(content="other", geniffy_source_id=created["source_id"],
                      deleted_at=utcnow(), extra_metadata={}, sync_status="synced"))
        superseded = Memory(content="old", geniffy_source_id="old-source", lifecycle_status="superseded",
                            extra_metadata={}, sync_status="synced")
        db.add(superseded)
        db.commit()
        old_id = superseded.id
    fake_geniffy.search_results = [_hit(created["source_id"], "ambiguous"), _hit("old-source", "old", 702)]
    assert client.get("/api/memories/search?query=x").json()["results"] == []
    detail = client.get(f"/api/memories/{created['db_id']}").json()
    assert detail["content"] is None and detail["retrieval_status"] == "ambiguous_source"
    assert client.get(f"/api/memories/{old_id}").status_code == 404


def test_unsynced_recovery_is_labeled_and_never_returned_as_geniffy(client, fake_geniffy, monkeypatch):
    fake_geniffy.fail_save = True
    created = client.post("/api/memories/", json={"text": "outage draft"}).json()
    detail = client.get(f"/api/memories/{created['db_id']}").json()
    assert detail["content"] == "outage draft"
    assert detail["content_source"] == "local_fallback"
    assert detail["retrieval_status"] == "degraded"
    monkeypatch.setattr(geniffy_service, "search_memories", Mock(side_effect=RuntimeError("offline")))
    response = client.post("/api/mcp", json={
        "jsonrpc": "2.0", "id": 1, "method": "tools/call",
        "params": {"name": "teambrain_get_context", "arguments": {"question": "outage"}},
    })
    bundle = response.json()["result"]["structuredContent"]
    assert bundle["retrieval_status"] == "degraded"
    assert bundle["context"] == "[Unsynced local recovery] outage draft"


def test_batch_listing_preserves_logical_pagination_and_bounds_outage_calls(client, fake_geniffy, monkeypatch):
    created = [client.post("/api/memories/", json={"text": s}).json() for s in ("oldest", "earlier", "latest")]
    page = Mock(return_value={"memories": [
        _hit("unknown", "unknown", 799),
        _hit(created[2]["source_id"], "latest", 703),
        _hit(created[2]["source_id"], "second fact", 702),
        _hit(created[1]["source_id"], "earlier", 701),
    ]})
    direct = Mock(side_effect=RuntimeError("unexpected direct read"))
    monkeypatch.setattr(geniffy_service, "list_memories", page)
    monkeypatch.setattr(geniffy_service, "get_source_text", direct)
    listing = client.get("/api/memories/?limit=2").json()
    assert listing["total"] == 3 and listing["next_cursor"] == 2
    assert [(m["id"], m["text"]) for m in listing["memories"]] == [
        (created[2]["db_id"], "latest"), (created[1]["db_id"], "earlier"),
    ]
    page.assert_called_once()
    page.side_effect = RuntimeError("offline")
    unavailable = client.get("/api/memories/").json()
    assert unavailable["retrieval_status"] == "degraded"
    assert len(unavailable["memories"]) == 3
    assert all(m["content"] is None for m in unavailable["memories"])
    assert page.call_count == 2
    direct.assert_not_called()


def test_external_id_recovers_after_delayed_indexing(client, fake_geniffy, db_setup, monkeypatch):
    with db_setup["factory"]() as db:
        row = Memory(content="stale", extra_metadata={"external_id": "stable"}, sync_status="synced")
        db.add(row)
        db.commit()
        memory_id = row.id
    source = {"id": "source-uuid", "external_id": "stable", "status": "reading"}
    lookup = Mock(return_value=source)
    monkeypatch.setattr(geniffy_service, "get_source_by_external_id", lookup)
    assert client.get("/api/memories/search?query=stale").json()["results"] == []
    waiting = client.get(f"/api/memories/{memory_id}").json()
    assert waiting["retrieval_status"] == "not_indexed" and waiting["content"] is None
    lookup.assert_called_once_with("stable")
    source["status"] = "learned"
    fake_geniffy.source_texts["source-uuid"] = "remote"
    found = client.get(f"/api/memories/{memory_id}").json()
    assert found["id"] == memory_id and found["geniffy_id"] is None
    assert found["source_id"] == "source-uuid" and found["content"] == "remote"
