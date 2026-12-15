"""Task 5 lifecycle + automatic knowledge capture tests (mocked Geniffy)."""

import pytest

from app.services import geniffy_service
from test_cross_agent_workflow import SemanticFakeGeniffy


@pytest.fixture()
def semantic_geniffy(monkeypatch):
    fake = SemanticFakeGeniffy()
    monkeypatch.setattr(geniffy_service, "save_memory", fake.save_memory)
    monkeypatch.setattr(geniffy_service, "correct_memory", fake.correct_memory)
    monkeypatch.setattr(geniffy_service, "delete_memory", fake.delete_memory)
    monkeypatch.setattr(geniffy_service, "search_memories", fake.search_memories)
    monkeypatch.setattr(geniffy_service, "get_context", fake.get_context)
    monkeypatch.setattr(geniffy_service, "get_memory", fake.get_memory)
    return fake


def _agents(make_agent_with_key):
    a, ka = make_agent_with_key("alpha", "Alpha", "ai")
    b, kb = make_agent_with_key("beta", "Beta", "ai")
    return a, ka, b, kb


def test_full_lifecycle_cross_agent(client, agent_client, make_agent_with_key, semantic_geniffy):
    _, ka, _, kb = _agents(make_agent_with_key)
    alpha, beta = agent_client(ka), agent_client(kb)

    # Alpha seeds shared knowledge via completed task
    r = alpha.post("/api/agent/tasks", json={"agent_id": "alpha", "title": "Fix zebra cache", "task_ref": "t-alpha-1"})
    assert r.status_code == 200, r.text
    assert r.json()["task"]["task_ref"] == "t-alpha-1"
    done = alpha.post("/api/agent/tasks/t-alpha-1/complete", json={
        "agent_id": "alpha",
        "discoveries": ["Zebra cache expires after 30 seconds because TTL configured too short in production"],
        "lessons_learned": ["Always inspect cache TTL configuration before investigating upstream latency issues"],
    })
    assert done.status_code == 200, done.text
    assert done.json()["capture_summary"]["saved"] == 2, done.json()

    # Beta starts related task, receives Alpha context, no new knowledge at start
    before = client.get("/api/memories/").json()["memories"]
    start = beta.post("/api/agent/tasks", json={"agent_id": "beta", "title": "Investigate zebra cache latency", "description": "zebra cache latency TTL"})
    assert start.status_code == 200, start.text
    assert "TTL" in start.json()["context"]
    assert any(m["agent_id"] == "alpha" for m in start.json()["memories"])
    assert {m["db_id"] for m in client.get("/api/memories/").json()["memories"]} == {m["db_id"] for m in before}
    ref = start.json()["task"]["task_ref"]

    # progress with only status text captures nothing permanent
    prog = beta.post(f"/api/agent/tasks/{ref}/progress", json={"agent_id": "beta", "summary": "working on it"})
    assert prog.status_code == 200
    assert prog.json()["task"]["checkpoint_count"] == 1
    assert prog.json()["task"]["status"] == "in_progress"

    # progress with explicit reusable finding captures it
    prog2 = beta.post(f"/api/agent/tasks/{ref}/progress", json={
        "agent_id": "beta",
        "reusable_findings": ["Zebra cache should use 300 second TTL for catalog pages based on measured hit rates"]})
    assert prog2.json()["capture_summary"]["saved"] == 1

    # completion: duplicate of Alpha lesson, secret filtered, empty skipped
    comp = beta.post(f"/api/agent/tasks/{ref}/complete", json={
        "agent_id": "beta",
        "lessons_learned": ["Always inspect cache TTL configuration before investigating upstream latency issues"],
        "discoveries": [
            "api_key=tb_agent_supersecretvalue123 should rotate quarterly for security hygiene",
            "done",
            "Zebra catalog pages now served refreshed content within expected latency budget consistently",
        ],
    })
    assert comp.status_code == 200, comp.text
    summary = comp.json()["capture_summary"]
    assert summary["duplicate"] == 1, comp.json()
    assert summary["skipped"] == 2
    assert summary["saved"] == 1
    body = comp.text
    assert "tb_agent_supersecretvalue123" not in body
    # secret not persisted anywhere
    all_mem = client.get("/api/memories/").json()["memories"]
    assert not any("supersecret" in m["text"] for m in all_mem)

    # idempotent replay: no duplicate knowledge created
    count_before = len(all_mem)
    replay = beta.post(f"/api/agent/tasks/{ref}/complete", json={"agent_id": "beta", "discoveries": ["Zebra catalog pages now served refreshed content within expected latency budget consistently"]})
    assert replay.json()["idempotent_replay"] is True
    assert len(client.get("/api/memories/").json()["memories"]) == count_before

    # terminal task rejects progress and different outcome
    assert beta.post(f"/api/agent/tasks/{ref}/progress", json={"agent_id": "beta"}).status_code == 409
    assert beta.post(f"/api/agent/tasks/{ref}/fail", json={"agent_id": "beta", "reason": "x"}).status_code == 409


def test_ownership_and_auth(client, agent_client, make_agent_with_key, semantic_geniffy, raw_client):
    _, ka, _, kb = _agents(make_agent_with_key)
    alpha, beta = agent_client(ka), agent_client(kb)
    r = alpha.post("/api/agent/tasks", json={"title": "Alpha work", "task_ref": "t-own-1"})
    assert r.status_code == 200, r.text  # no agent_id needed: credential is authoritative

    # Beta cannot view/progress/complete Alpha's task
    assert beta.get("/api/agent/tasks/t-own-1").status_code == 403
    assert beta.post("/api/agent/tasks/t-own-1/progress", json={}).status_code == 403
    assert beta.post("/api/agent/tasks/t-own-1/complete", json={}).status_code == 403
    # mismatched body agent_id with own credential -> 403
    assert alpha.post("/api/agent/tasks/t-own-1/progress", json={"agent_id": "beta"}).status_code == 403
    # unauthenticated -> 401 generic
    resp = raw_client.get("/api/agent/tasks/t-own-1")
    assert resp.status_code == 401
    assert resp.json()["detail"] == "Invalid or missing authentication."
    # invalid token -> 401
    assert raw_client.get("/api/agent/tasks/t-own-1", headers={"Authorization": "Bearer garbage"}).status_code == 401
    # admin can view any
    assert client.get("/api/agent/tasks/t-own-1").status_code == 200
    # list scoping: agent sees only own
    beta.post("/api/agent/tasks", json={"title": "Beta work", "task_ref": "t-own-2"})
    listed = beta.get("/api/agent/tasks").json()
    assert {t["task_ref"] for t in listed["tasks"]} == {"t-own-2"}


def test_duplicate_task_ref_and_unknown_agent(client, make_agent, semantic_geniffy):
    make_agent("alpha", "Alpha", "ai")
    assert client.post("/api/agent/tasks", json={"agent_id": "alpha", "title": "One", "task_ref": "dup-1"}).status_code == 200
    assert client.post("/api/agent/tasks", json={"agent_id": "alpha", "title": "Two", "task_ref": "dup-1"}).status_code == 409
    assert client.post("/api/agent/tasks", json={"agent_id": "ghost", "title": "Ghost"}).status_code == 400
    assert client.get("/api/agent/tasks/nope").status_code == 404


def test_capture_disabled_and_cancel_and_fail_policies(client, make_agent, semantic_geniffy):
    make_agent("alpha", "Alpha", "ai")
    # capture disabled per-task
    client.post("/api/agent/tasks", json={"agent_id": "alpha", "title": "Sensitive work", "task_ref": "t-dis-1", "capture_enabled": False})
    r = client.post("/api/agent/tasks/t-dis-1/complete", json={"agent_id": "alpha", "discoveries": ["Sensitive zebra internal diagnostic detail about cache shard layout"]})
    assert r.json()["capture_summary"]["skipped"] == 1
    assert r.json()["capture_results"][0]["reason"] == "capture_disabled"
    assert client.get("/api/memories/search", params={"query": "zebra shard layout", "agent_id": "alpha"}).json()["results"] == []

    # per-request disable overrides
    client.post("/api/agent/tasks", json={"agent_id": "alpha", "title": "Another", "task_ref": "t-dis-2"})
    r = client.post("/api/agent/tasks/t-dis-2/progress", json={"agent_id": "alpha", "capture_enabled": False, "reusable_findings": ["Zebra shard layout detail should not be retained permanently here"]})
    assert r.json()["capture_summary"]["skipped"] == 1

    # cancel with no findings captures nothing
    client.post("/api/agent/tasks", json={"agent_id": "alpha", "title": "Cancel me", "task_ref": "t-can-1"})
    r = client.post("/api/agent/tasks/t-can-1/cancel", json={"agent_id": "alpha", "reason": "deprioritised"})
    assert r.json()["task"]["status"] == "cancelled"
    assert r.json()["capture_summary"] == {"saved": 0, "related": 0, "duplicate": 0, "skipped": 0, "failed": 0}

    # cancel with explicit finding captures only that
    client.post("/api/agent/tasks", json={"agent_id": "alpha", "title": "Cancel with finding", "task_ref": "t-can-2"})
    r = client.post("/api/agent/tasks/t-can-2/cancel", json={"agent_id": "alpha", "reusable_findings": ["Zebra cache TTL shortened during incident mitigated thundering herd database load"]})
    assert r.json()["capture_summary"]["saved"] == 1

    # fail captures supplied error info only; bare fail captures nothing
    client.post("/api/agent/tasks", json={"agent_id": "alpha", "title": "Bare fail", "task_ref": "t-fail-1"})
    r = client.post("/api/agent/tasks/t-fail-1/fail", json={"agent_id": "alpha"})
    assert r.json()["capture_summary"]["saved"] == 0
    client.post("/api/agent/tasks", json={"agent_id": "alpha", "title": "Fail with error", "task_ref": "t-fail-2"})
    r = client.post("/api/agent/tasks/t-fail-2/fail", json={"agent_id": "alpha", "reason": "Deployment failed because zebra cache container exceeded memory limits repeatedly", "attempted_resolutions": ["Raising zebra cache memory limit to 2Gi resolved container restarts during peak traffic"]})
    assert r.json()["task"]["status"] == "failed"
    assert r.json()["capture_summary"]["saved"] == 2, r.json()


def test_geniffy_sync_failure_locally_persisted_and_retryable(client, make_agent, semantic_geniffy, monkeypatch):
    make_agent("alpha", "Alpha", "ai")
    semantic_geniffy.store = []
    def boom(*a, **k):
        raise RuntimeError("Geniffy down (mocked)")
    monkeypatch.setattr(geniffy_service, "save_memory", boom)
    client.post("/api/agent/tasks", json={"agent_id": "alpha", "title": "Offline work", "task_ref": "t-sync-1"})
    r = client.post("/api/agent/tasks/t-sync-1/complete", json={"agent_id": "alpha", "discoveries": ["Zebra cache TTL tuning prevented database overload during morning peak traffic surge"]})
    assert r.status_code == 200, r.text
    assert r.json()["capture_summary"]["failed"] == 1
    res = r.json()["capture_results"][0]
    assert res["reason"] == "sync_failed_locally_persisted" and res["db_id"]
    # restore and retry-sync via legacy endpoint (admin)
    monkeypatch.setattr(geniffy_service, "save_memory", semantic_geniffy.save_memory)
    retry = client.post(f"/api/memories/{res['db_id']}/retry-sync", json={"agent_id": "alpha"})
    assert retry.status_code == 200, retry.text
    assert retry.json()["sync_status"] == "synced"


def test_empty_completion_no_knowledge(client, make_agent, semantic_geniffy):
    make_agent("alpha", "Alpha", "ai")
    client.post("/api/agent/tasks", json={"agent_id": "alpha", "title": "Empty done", "task_ref": "t-empty-1"})
    r = client.post("/api/agent/tasks/t-empty-1/complete", json={"agent_id": "alpha"})
    assert r.status_code == 200
    assert r.json()["task"]["status"] == "completed"
    assert r.json()["capture_results"] == []
    assert client.get("/api/memories/").json()["memories"] == []
