"""Two-agent shared-memory workflow test (MOCKED Geniffy).

These tests exercise the real application routes, services and database.
Only Geniffy is replaced, by SemanticFakeGeniffy below, which stores every
memory saved through the real save path and retrieves them by keyword
overlap. Crucially it reproduces the real Geniffy SDK label semantics:
passing labels to search/context is a strict filter (every name=value must
match the source's labels), exactly as in geniffy _client.py. That makes
the pre-fix cross-agent failure reproducible here: if the requesting
agent's labels are passed as a filter, Agent B cannot see Agent A's memory.

No live Geniffy connection is used in this file.
"""

import re

import pytest

from app.services import geniffy_service

AGENT_A = {"agent_id": "agent-a", "name": "Alpha Agent", "type": "ai", "description": "Agent A"}
AGENT_B = {"agent_id": "agent-b", "name": "Beta Agent", "type": "ai", "description": "Agent B"}


class SemanticFakeGeniffy:
    """In-memory Geniffy stand-in with faithful label-filter semantics."""

    def __init__(self):
        self.store = []
        self._next_id = 1000

    def save_memory(self, text, title=None, labels=None, external_id=None):
        self._next_id += 1
        source_id = f"hash-{self._next_id}"
        self.store.append(
            {
                "id": self._next_id,
                "external_id": external_id,
                "text": text,
                "about": title,
                "kind": "detail",
                "source": {
                    "id": source_id,
                    "title": title,
                    "kind": "note",
                    "labels": dict(labels or {}),
                },
            }
        )
        return {"source_id": source_id, "status": "learned"}

    @staticmethod
    def _labels_match(item, labels):
        source_labels = item["source"].get("labels") or {}
        return all(source_labels.get(k) == v for k, v in (labels or {}).items())

    @staticmethod
    def _rank(query, item):
        tokens = set(re.findall(r"[a-z0-9]+", query.lower()))
        haystack = f"{item.get('text') or ''} {item.get('about') or ''}".lower()
        return sum(1 for token in tokens if token in haystack)

    def _relevant(self, query, labels):
        ranked = [
            item
            for item in self.store
            if self._labels_match(item, labels) and self._rank(query, item) > 0
        ]
        ranked.sort(key=lambda item: -self._rank(query, item))
        return ranked

    def search_memories(self, query, limit=5, labels=None):
        return [dict(item) for item in self._relevant(query, labels)[:limit]]

    def get_context(self, question, limit=12, agent_labels=None):
        return "\n\n".join(item["text"] for item in self._relevant(question, agent_labels)[:limit])

    def correct_memory(self, memory_id, text):
        for item in self.store:
            if item["id"] == memory_id:
                item["text"] = text
                return {"id": memory_id, "source_id": item["source"]["id"]}
        raise RuntimeError("404 memory not found")

    def delete_memory(self, memory_id):
        self.store = [item for item in self.store if item["id"] != memory_id]
        return {"status": "deleted", "memory_id": memory_id}

    def get_memory(self, memory_id):
        for item in self.store:
            if item["id"] == memory_id:
                return item
        raise RuntimeError("404 memory not found")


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


def _register(client, agent):
    response = client.post("/api/agents/", json=agent)
    assert response.status_code == 200, response.text
    return response.json()["agent"]


def test_agent_b_retrieves_agent_a_knowledge_with_attribution(client, semantic_geniffy):
    # 1. Both agents register (identification); duplicate registration rejected.
    _register(client, AGENT_A)
    _register(client, AGENT_B)
    duplicate = client.post("/api/agents/", json=AGENT_A)
    assert duplicate.status_code == 409

    knowledge = "Quokka deployments use blue-green releases with a five minute rollback window."
    # 2. Agent A saves knowledge; attribution stored in DB and Geniffy labels.
    created = client.post(
        "/api/memories/",
        json={"text": knowledge, "title": "Quokka deploys", "agent_id": "agent-a"},
    )
    assert created.status_code == 200, created.text
    body = created.json()
    assert body["status"] == "saved"
    assert body["memory"]["sync_status"] == "synced"
    assert body["memory"]["agent_id"] == "agent-a"
    assert body["memory"]["agent_name"] == "Alpha Agent"
    assert body["source_id"] is not None
    db_id = body["db_id"]

    # 3. Before starting its related task, Agent B retrieves shared context.
    context_response = client.get(
        "/api/memories/context",
        params={"question": "How are quokka deployments rolled out?", "agent_id": "agent-b"},
    )
    assert context_response.status_code == 200, context_response.text
    assert knowledge in context_response.json()["context"]

    # 4. Agent B semantic search returns Agent A's memory, attribution intact.
    search_response = client.get(
        "/api/memories/search",
        params={"query": "quokka deployments rollback", "agent_id": "agent-b"},
    )
    assert search_response.status_code == 200, search_response.text
    results = search_response.json()["results"]
    assert results, "Agent B found no shared memory from Agent A"
    top = results[0]
    assert top["db_id"] == db_id
    assert top["text"] == knowledge
    assert top["agent_id"] == "agent-a"
    assert top["agent_name"] == "Alpha Agent"
    assert top["labels"] == {
        "agent_id": "agent-a",
        "agent_name": "Alpha Agent",
        "agent_type": "ai",
    }

    # 5. Shared listing contains A's memory; ownership filter still works locally.
    listed = client.get("/api/memories/").json()
    assert any(m["db_id"] == db_id and m["agent_id"] == "agent-a" for m in listed["memories"])
    b_own = client.get("/api/memories/", params={"agent_id": "agent-b"}).json()
    assert all(m["agent_id"] == "agent-b" for m in b_own["memories"])


def test_correction_by_other_agent_preserves_original_attribution(client, semantic_geniffy, db_setup):
    from app.models.memory import Memory
    _register(client, AGENT_A)
    _register(client, AGENT_B)
    created = client.post(
        "/api/memories/",
        json={
            "text": "Quokka rollback window is five minutes.",
            "title": "Quokka deploys",
            "agent_id": "agent-a",
        },
    ).json()
    db_id = created["db_id"]

    # A previously linked fact may be retracted by the source replacement.
    with db_setup["factory"]() as db:
        db.get(Memory, db_id).geniffy_id = semantic_geniffy.store[0]["id"]
        db.commit()
    corrected_text = "Quokka rollback window is ninety seconds after the CORRECTIONTOKEN update."
    response = client.patch(
        f"/api/memories/{db_id}",
        json={"text": corrected_text, "agent_id": "agent-b"},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["content"] == corrected_text
    assert body["sync_status"] == "synced"
    # Original attribution preserved; the correcting actor is recorded in history.
    assert body["geniffy_id"] is None
    assert body["history"][0]["previous_refs"]["geniffy_id"] == semantic_geniffy.store[0]["id"]
    assert body["agent_id"] == "agent-a"
    assert body["history"][0]["agent_id"] == "agent-b"

    # Agent B now retrieves the corrected knowledge, still attributed to Agent A.
    search_response = client.get(
        "/api/memories/search",
        params={"query": "CORRECTIONTOKEN rollback window", "agent_id": "agent-b"},
    )
    results = search_response.json()["results"]
    assert results
    assert results[0]["agent_id"] == "agent-a"
    assert results[0]["text"] == corrected_text


def test_unknown_requesting_or_actor_agent_rejected(client, semantic_geniffy):
    _register(client, AGENT_A)
    context_response = client.get(
        "/api/memories/context",
        params={"question": "anything", "agent_id": "ghost-agent"},
    )
    assert context_response.status_code == 400

    search_response = client.get(
        "/api/memories/search",
        params={"query": "anything", "agent_id": "ghost-agent"},
    )
    assert search_response.status_code == 400

    created = client.post(
        "/api/memories/",
        json={"text": "Shared fact about quokkas.", "title": None, "agent_id": "agent-a"},
    ).json()
    patch_response = client.patch(
        f"/api/memories/{created['db_id']}",
        json={"text": "Edited by ghost.", "agent_id": "ghost-agent"},
    )
    assert patch_response.status_code == 400
