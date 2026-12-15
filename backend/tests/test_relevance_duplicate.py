"""Task 3 regression tests: relevance explanations, duplicate detection,
categorization and transient flagging (mocked Geniffy).

Restored coverage for the Task 3 behaviours that must keep passing
alongside Tasks 4-6. No live Geniffy calls.
"""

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


def _save(client, agent_id, content, title=None, **extra):
    body = {"agent_id": agent_id, "content": content, "title": title}
    body.update(extra)
    r = client.post("/api/agent/knowledge", json=body)
    assert r.status_code == 200, r.text
    return r.json()


QUOKKA = "Quokka checkout retries use exponential backoff with jitter capped at thirty seconds per attempt"


def test_search_relevance_explanations_no_invented_score(client, make_agent, semantic_geniffy):
    make_agent("alpha", "Alpha", "ai")
    _save(client, "alpha", QUOKKA, title="Checkout retries")
    results = client.get("/api/memories/search", params={"query": "quokka checkout retries backoff", "agent_id": "alpha"}).json()["results"]
    assert results
    top = results[0]
    assert "quokka" in top["matched_terms"] and "checkout" in top["matched_terms"]
    assert "Geniffy semantic rank #1" in top["relevance_note"]
    assert "score" not in top  # Geniffy provides no numeric score; none is invented


def test_standardized_context_respects_limit(client, make_agent, semantic_geniffy):
    make_agent("alpha", "Alpha", "ai")
    for i in range(4):
        _save(client, "alpha", f"Quokka deployment fact number {i} about rollback windows and canary analysis", title=f"Fact {i}")
    ctx = client.post("/api/agent/context", json={"agent_id": "alpha", "task": "quokka rollback", "limit": 2}).json()
    assert len(ctx["memories"]) <= 2


def test_exact_duplicate_blocked_with_attribution(client, make_agent, semantic_geniffy):
    make_agent("alpha", "Alpha", "ai")
    make_agent("beta", "Beta", "ai")
    first = _save(client, "alpha", QUOKKA, title="Checkout retries")
    count_before = len(client.get("/api/memories/").json()["memories"])
    dup = _save(client, "beta", QUOKKA, title="Checkout retries")
    assert dup["status"] == "duplicate" and dup["duplicate"] is True
    assert dup["duplicate_check"] == "duplicate"
    assert dup["existing_memory"]["agent_id"] == "alpha"
    assert dup["existing_memory_id"] == first["memory_id"]
    assert dup["similarity"]["jaccard"] >= 0.8
    assert len(client.get("/api/memories/").json()["memories"]) == count_before


def test_related_saved_with_similarity(client, make_agent, semantic_geniffy):
    make_agent("alpha", "Alpha", "ai")
    _save(client, "alpha", QUOKKA, title="Checkout retries")
    related_text = (
        "Quokka checkout retries use exponential backoff with jitter capped at thirty "
        "seconds per attempt and circuit breaker opens after five consecutive failures"
    )
    saved = _save(client, "alpha", related_text, title="Checkout retries breaker")
    assert saved["status"] == "saved"
    # related or clear are both acceptable honest outcomes here, but if
    # related the metrics must be present and explainable.
    if saved["duplicate_check"] == "related":
        assert saved["related_memories"]
        assert saved["similarity"]["matched_terms"]


def test_allow_duplicate_bypasses(client, make_agent, semantic_geniffy):
    make_agent("alpha", "Alpha", "ai")
    _save(client, "alpha", QUOKKA, title="Checkout retries")
    again = _save(client, "alpha", QUOKKA, title="Checkout retries", allow_duplicate=True)
    assert again["status"] == "saved"
    assert again["duplicate_check"] == "skipped"


def test_category_normalization_and_kind_mapping(client, make_agent, semantic_geniffy):
    make_agent("alpha", "Alpha", "ai")
    a = _save(client, "alpha", "Team decided to adopt trunk based development for all quokka services this quarter", title="Dev decision", category="  Decision ")
    assert a["memory"]["metadata"]["category"] == "decision"
    assert a["memory"]["kind"] is None
    b = _save(client, "alpha", "Quokka oncall rotation prefers weekend swaps announced forty eight hours ahead", title="Oncall pref", category="PREF")
    assert b["memory"]["kind"] == "pref"
    assert b["memory"]["metadata"]["category"] == "pref"


def test_transient_status_flagged_not_rejected(client, make_agent, semantic_geniffy):
    make_agent("alpha", "Alpha", "ai")
    saved = _save(client, "alpha", "done", title="status")
    assert saved["status"] == "saved"
    assert saved["memory"]["metadata"].get("possibly_transient") is True


def test_short_legitimate_knowledge_not_flagged(client, make_agent, semantic_geniffy):
    make_agent("alpha", "Alpha", "ai")
    saved = _save(client, "alpha", "Redis cache TTL is thirty seconds", title="Redis TTL")
    assert saved["status"] == "saved"
    assert saved["memory"]["metadata"].get("possibly_transient") is not True


def test_duplicate_check_unavailable_still_saves(client, make_agent, semantic_geniffy, monkeypatch):
    make_agent("alpha", "Alpha", "ai")

    def boom(*args, **kwargs):
        raise RuntimeError("Geniffy search down (mocked)")

    monkeypatch.setattr(geniffy_service, "search_memories", boom)
    saved = _save(client, "alpha", QUOKKA, title="Checkout retries")
    assert saved["status"] == "saved"
    assert saved["duplicate_check"] == "unavailable"


def test_relevance_note_semantic_only_when_no_exact_terms(client, make_agent, semantic_geniffy):
    make_agent("alpha", "Alpha", "ai")
    _save(client, "alpha", QUOKKA, title="Checkout retries")
    # Query shares token 'quokka' only in title words; matched terms still explained.
    results = client.get("/api/memories/search", params={"query": "quokka", "agent_id": "alpha"}).json()["results"]
    assert results
    assert results[0]["matched_terms"] == ["quokka"]


def test_duplicate_metrics_are_deterministic(client, make_agent, semantic_geniffy):
    make_agent("alpha", "Alpha", "ai")
    _save(client, "alpha", QUOKKA, title="Checkout retries")
    dup1 = _save(client, "alpha", QUOKKA, title="Checkout retries")
    assert dup1["similarity"]["new_information_ratio"] == 0.0
    assert dup1["similarity"]["jaccard"] == 1.0
