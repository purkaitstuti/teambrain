"""Task 6 memory intelligence tests (mocked Geniffy).

Covers relationships, contradiction candidates, explicit/heuristic
supersession, lifecycle labels, consolidation (provenance, staleness,
idempotency), context enrichment, admin review, and graceful Geniffy
failure. No live Geniffy calls are made here.
"""

import pytest

from app.services import geniffy_service
from app.models.memory import Memory
from app.services import relationship_service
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


def _save(client, agent_id, content, title=None, **extra):
    body = {"agent_id": agent_id, "content": content, "title": title}
    body.update(extra)
    r = client.post("/api/agent/knowledge", json=body)
    assert r.status_code == 200, r.text
    return r.json()


def _rels(client, memory_id):
    r = client.get(f"/api/memories/{memory_id}/relationships")
    assert r.status_code == 200, r.text
    return r.json()["relationships"]


def _detail(client, memory_id):
    return client.get(f"/api/memories/{memory_id}").json()


CACHE_OLD = "Zebra cache TTL is thirty seconds for catalog pages because the origin database is small and cheap to query"
CACHE_NEW = "Zebra cache TTL is now three hundred seconds for catalog pages after origin capacity was upgraded substantially"


def test_related_and_duplicate_relationships(client, make_agent, semantic_geniffy):
    make_agent("alpha", "Alpha", "ai")
    make_agent("beta", "Beta", "ai")
    first = _save(client, "alpha", CACHE_OLD, title="Zebra cache TTL", category="detail")
    fid = first["memory_id"]

    # Related (same subject, substantial new info) -> related_to confirmed
    related_text = (
        "Zebra cache TTL for catalog pages uses thirty seconds currently because the "
        "origin database is small and cheap to query during morning peak traffic load"
    )
    second = _save(client, "beta", related_text, title="Zebra cache load", category="detail", allow_duplicate=True)
    sid = second["memory_id"]
    rels = _rels(client, fid)
    related = [r for r in rels if r["relationship_type"] == "related_to"]
    assert related, rels
    assert related[0]["status"] == "confirmed"
    assert related[0]["actor_agent_id"] in ("alpha", "beta")  # provenance: creating agent
    assert related[0]["explanation"]
    assert "metrics" in related[0]["evidence"]
    # symmetric: visible from the other side too, single record
    assert [r["id"] for r in _rels(client, sid) if r["relationship_type"] == "related_to"] == [related[0]["id"]]

    # Exact duplicate (allowed through) -> duplicate_of confirmed
    dup = _save(client, "beta", CACHE_OLD, title="Zebra cache TTL", category="detail", allow_duplicate=True)
    did = dup["memory_id"]
    dup_rels = [r for r in _rels(client, did) if r["relationship_type"] == "duplicate_of"]
    assert dup_rels and dup_rels[0]["status"] == "confirmed"
    assert any({r["source_memory_id"], r["target_memory_id"]} == {fid, did} for r in dup_rels)
    # original preserved untouched
    assert _detail(client, fid)["text"] == CACHE_OLD


def test_contradiction_candidate_preserves_both(client, make_agent, semantic_geniffy):
    make_agent("alpha", "Alpha", "ai")
    make_agent("beta", "Beta", "ai")
    a = _save(client, "alpha",
              "Quokka service persists production records in PostgreSQL with daily backups retained for ninety days",
              title="Quokka storage")
    b = _save(client, "beta",
              "Quokka service persists production records in SQLite with daily backups retained for ninety days",
              title="Quokka storage", allow_duplicate=True)
    aid, bid = a["memory_id"], b["memory_id"]
    rels = [r for r in _rels(client, aid) if r["relationship_type"] == "contradicts"]
    assert rels, _rels(client, aid)
    rel = rels[0]
    assert rel["status"] == "candidate" and rel["needs_review"] is True
    assert rel["review_status"] == "pending"
    assert "PostgreSQL" in str(rel["evidence"]) or "postgresql" in str(rel["evidence"]).lower()
    # both preserved, both labelled conflicted, neither deleted/overwritten
    assert _detail(client, aid)["lifecycle_status"] == "conflicted"
    assert _detail(client, bid)["lifecycle_status"] == "conflicted"
    assert "PostgreSQL" in _detail(client, aid)["text"]
    assert "SQLite" in _detail(client, bid)["text"]

    # context/search annotate the conflict but keep attribution + rank fields
    search = client.get("/api/agent/search", params={"agent_id": "beta", "query": "quokka service production records"}).json()
    hits = {r["db_id"]: r for r in search["results"] if r.get("db_id") in (aid, bid)}
    assert hits[aid]["agent_id"] == "alpha" and hits[bid]["agent_id"] == "beta"
    assert hits[aid].get("conflict_warning")
    assert "matched_terms" in hits[aid] and "relevance_note" in hits[aid]

    # admin can resolve the contradiction -> lifecycle recomputed to current
    r = client.post(f"/api/admin/relationships/{rel['id']}/review",
                    json={"decision": "resolve", "reason": "Beta was describing the old prototype; corrected separately"})
    assert r.status_code == 200, r.text
    assert r.json()["relationship"]["status"] == "resolved"
    assert r.json()["relationship"]["reviewed_by"]
    assert _detail(client, aid)["lifecycle_status"] == "current"


def test_explicit_supersession_and_context(client, make_agent, semantic_geniffy, db_setup):
    make_agent("alpha", "Alpha", "ai")
    make_agent("beta", "Beta", "ai")
    old = _save(client, "alpha", CACHE_OLD, title="Zebra cache TTL")
    old_id = old["memory_id"]
    new = _save(client, "beta", CACHE_NEW, title="Zebra cache TTL", supersedes_memory_id=old_id)
    new_id = new["memory_id"]
    with db_setup["factory"]() as db:
        sup = relationship_service.find_relationship(db, new_id, old_id, "supersedes")
        assert sup.status == "confirmed" and sup.actor_agent_id == "beta"
        old_row = db.get(Memory, old_id)
        assert old_row.lifecycle_status == "superseded" and old_row.superseded_by_id == new_id
        assert old_row.agent_id == "alpha" and old_row.content == CACHE_OLD
    assert client.get(f"/api/memories/{old_id}").status_code == 404
    ctx = client.post("/api/agent/context", json={
        "agent_id": "beta", "task": "zebra cache TTL catalog pages"}).json()
    by_id = {m["db_id"]: m for m in ctx["memories"]}
    assert old_id not in by_id and CACHE_OLD not in ctx["context"]
    assert by_id[new_id]["agent_id"] == "beta"


def test_heuristic_supersession_candidate_requires_review(client, make_agent, semantic_geniffy, db_setup):
    make_agent("alpha", "Alpha", "ai")
    old = _save(client, "alpha", CACHE_OLD, title="Zebra cache TTL")
    old_id = old["memory_id"]
    new_text = (
        "This supersedes the earlier zebra cache TTL decision for catalog pages: "
        "the TTL is now three hundred seconds following the origin capacity upgrade"
    )
    new = _save(client, "alpha", new_text, title="Zebra cache TTL decision", allow_duplicate=True)
    new_id = new["memory_id"]
    sup = [r for r in _rels(client, old_id) if r["relationship_type"] == "supersedes"]
    assert sup, _rels(client, old_id)
    assert sup[0]["status"] == "candidate" and sup[0]["needs_review"] is True
    # not yet applied: old is under_review, not superseded
    assert _detail(client, old_id)["lifecycle_status"] == "under_review"

    r = client.post(f"/api/admin/relationships/{sup[0]['id']}/review",
                    json={"decision": "approve", "reason": "Capacity upgrade verified"})
    assert r.status_code == 200, r.text
    with db_setup["factory"]() as db:
        old_row = db.get(Memory, old_id)
        assert old_row.lifecycle_status == "superseded" and old_row.superseded_by_id == new_id
    assert client.get(f"/api/memories/{old_id}").status_code == 404


def test_review_authorization_and_rejection(client, agent_client, make_agent_with_key, semantic_geniffy):
    _, ka = make_agent_with_key("alpha", "Alpha", "ai")
    alpha = agent_client(ka)
    client.post("/api/agent/knowledge", json={"agent_id": "alpha",
        "content": "Quokka service persists production records in PostgreSQL with daily backups retained for ninety days"})
    client.post("/api/agent/knowledge", json={"agent_id": "alpha", "allow_duplicate": True,
        "content": "Quokka service persists production records in SQLite with daily backups retained for ninety days"})
    listing = client.get("/api/agent/relationships", params={"status": "candidate"}).json()["relationships"]
    assert listing
    rel_id = listing[0]["id"]
    # ordinary agent cannot review (even its own relationship)
    assert alpha.post(f"/api/admin/relationships/{rel_id}/review", json={"decision": "approve"}).status_code == 403
    assert alpha.post("/api/admin/review-queue").status_code in (403, 405)
    assert alpha.get("/api/admin/review-queue").status_code == 403
    # admin queue contains it
    queue = client.get("/api/admin/review-queue").json()
    assert any(r["id"] == rel_id for r in queue["relationships"])
    # admin rejects -> lifecycle recomputed
    src = listing[0]["source_memory_id"]
    r = client.post(f"/api/admin/relationships/{rel_id}/review", json={"decision": "reject", "reason": "different prototypes, no conflict"})
    assert r.status_code == 200
    assert _detail(client, src)["lifecycle_status"] in ("current", "conflicted")  # other rels may remain
    assert client.post(f"/api/admin/relationships/{rel_id}/review", json={"decision": "approve"}).status_code == 400


def test_declare_relationship_idempotent(client, make_agent, semantic_geniffy):
    make_agent("alpha", "Alpha", "ai")
    a = _save(client, "alpha", CACHE_OLD, title="Zebra cache TTL")
    b = _save(client, "alpha", "Zebra cache TTL for catalog pages uses thirty seconds because origin database is small and cheap to query during morning peak traffic", title="Zebra cache load", allow_duplicate=True)
    body = {"agent_id": "alpha", "source_memory_id": b["memory_id"], "target_memory_id": a["memory_id"],
            "relationship_type": "derived_from", "explanation": "Beta analysis built on Alpha finding"}
    r1 = client.post("/api/agent/relationships", json=body)
    assert r1.status_code == 200 and r1.json()["created"] is True
    r2 = client.post("/api/agent/relationships", json=body)
    assert r2.json()["created"] is False
    assert r2.json()["relationship"]["id"] == r1.json()["relationship"]["id"]
    # self-relationship rejected
    bad = client.post("/api/agent/relationships", json={**body, "target_memory_id": b["memory_id"]})
    assert bad.status_code == 400
    # unknown memory -> 404
    missing = client.post("/api/agent/relationships", json={**body, "target_memory_id": 999999})
    assert missing.status_code == 404


def test_consolidation_lifecycle(client, make_agent, semantic_geniffy):
    make_agent("alpha", "Alpha", "ai")
    make_agent("beta", "Beta", "ai")
    a = _save(client, "alpha", CACHE_OLD, title="Zebra cache TTL")
    b = _save(client, "beta", CACHE_NEW, title="Zebra cache capacity", allow_duplicate=True)
    ids = [a["memory_id"], b["memory_id"]]

    # fewer than two sources -> 400, nothing created
    assert client.post("/api/agent/consolidations", json={"agent_id": "alpha", "title": "Solo", "source_memory_ids": [ids[0]]}).status_code == 400

    r = client.post("/api/agent/consolidations", json={"agent_id": "alpha", "title": "Zebra cache knowledge", "source_memory_ids": ids})
    assert r.status_code == 200, r.text
    cons = r.json()["consolidation"]
    assert cons["status"] == "candidate" and cons["needs_review"] is True
    assert cons["derived"] is True
    assert "derived" in cons["summary"].lower()
    assert cons["retrieval_status"] == "available" and CACHE_OLD in cons["summary"]
    assert cons["source_memory_ids"] == ids
    by_id = {s["id"]: s for s in cons["sources"]}
    assert by_id[ids[0]]["agent_id"] == "alpha" and by_id[ids[1]]["agent_id"] == "beta"

    # idempotent retry
    retry = client.post("/api/agent/consolidations", json={"agent_id": "alpha", "title": "Zebra cache knowledge", "source_memory_ids": ids})
    assert retry.json()["created"] is False
    assert retry.json()["consolidation"]["id"] == cons["id"]

    # agent cannot publish; admin can
    pub = client.post(f"/api/admin/consolidations/{cons['id']}/review", json={"decision": "approve"})
    assert pub.status_code == 200 and pub.json()["consolidation"]["status"] == "published"

    # correcting a source marks it stale (original history preserved)
    client.patch(f"/api/memories/{ids[0]}", json={"text": CACHE_OLD + " with corrected measurement window", "agent_id": "beta"})
    detail = client.get(f"/api/agent/consolidations/{cons['id']}").json()
    assert detail["status"] == "stale"
    assert detail["retrieval_status"] == "degraded" and CACHE_OLD not in detail["summary"]
    assert client.get(f"/api/memories/{ids[0]}").json()["history"]

    # stale cannot be approved directly
    assert client.post(f"/api/admin/consolidations/{cons['id']}/review", json={"decision": "approve"}).status_code == 400


def test_analysis_graceful_when_geniffy_unavailable(client, make_agent, semantic_geniffy, monkeypatch):
    make_agent("alpha", "Alpha", "ai")
    a = _save(client, "alpha", CACHE_OLD, title="Zebra cache TTL")
    mid = a["memory_id"]

    def boom(*args, **kwargs):
        raise RuntimeError("Geniffy down (mocked)")

    monkeypatch.setattr(geniffy_service, "search_memories", boom)
    # manual analyze: warnings, no 500, memory intact
    r = client.post(f"/api/agent/memories/{mid}/analyze")
    assert r.status_code == 200, r.text
    assert r.json()["warnings"]
    # normal creation still works and reports sync honestly (save path uses save_memory, still mocked ok)
    monkeypatch.setattr(geniffy_service, "search_memories", semantic_geniffy.search_memories)
    b = _save(client, "alpha", "Completely unrelated orchid pollination schedule for spring greenhouse volunteers staffing", title="Orchids")
    assert b["status"] in ("saved", "sync_failed")


def test_capture_triggers_intelligence(client, make_agent, semantic_geniffy):
    make_agent("alpha", "Alpha", "ai")
    seed = _save(client, "alpha", CACHE_OLD, title="Zebra cache TTL")
    client.post("/api/agent/tasks", json={"agent_id": "alpha", "title": "Cache work", "task_ref": "t-int-1"})
    r = client.post("/api/agent/tasks/t-int-1/complete", json={"agent_id": "alpha",
        "discoveries": ["Zebra cache TTL for catalog pages uses thirty seconds because origin database is small and cheap to query during morning peak traffic"]})
    assert r.status_code == 200, r.text
    captured_id = None
    for res in r.json()["capture_results"]:
        if res.get("db_id"):
            captured_id = res["db_id"]
    assert captured_id
    rels = _rels(client, seed["memory_id"])
    assert any(x["relationship_type"] == "related_to" for x in rels)


def test_unauthenticated_intelligence_endpoints(raw_client, make_agent, semantic_geniffy):
    assert raw_client.get("/api/memories/1/relationships").status_code == 401
    assert raw_client.get("/api/agent/relationships").status_code == 401
    assert raw_client.get("/api/agent/consolidations").status_code == 401
    assert raw_client.get("/api/admin/review-queue").status_code == 401
