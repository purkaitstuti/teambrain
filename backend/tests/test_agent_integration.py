"""Standardized agent integration interface tests (MOCKED Geniffy).

Exercises POST /api/agent/context, POST /api/agent/knowledge and
GET /api/agent/search through the real routes, services and database.
Only Geniffy is replaced (SemanticFakeGeniffy, same faithful label-filter
semantics as test_cross_agent_workflow.py, plus failure switches).
No live Geniffy connection is used in this file.
"""

import re

import pytest

from app.services import geniffy_service

AGENT_A = {"agent_id": "agent-a", "name": "Alpha Agent", "type": "ai"}
AGENT_B = {"agent_id": "agent-b", "name": "Beta Agent", "type": "ai"}


class SemanticFakeGeniffy:
    def __init__(self):
        self.store = []
        self._next_id = 2000
        self.fail_save = False
        self.fail_context = False
        self.fail_search = False

    def save_memory(self, text, title=None, labels=None, external_id=None):
        if self.fail_save:
            raise RuntimeError("Geniffy unavailable (mocked)")
        self._next_id += 1
        source_id = f"hash-{self._next_id}"
        self.store.append(
            {
                "id": self._next_id,
                "text": text,
                "about": title,
                "kind": "detail",
                "source": {"id": source_id, "title": title, "kind": "note", "labels": dict(labels or {})},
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
            item for item in self.store
            if self._labels_match(item, labels) and self._rank(query, item) > 0
        ]
        ranked.sort(key=lambda item: -self._rank(query, item))
        return ranked

    def search_memories(self, query, limit=5, labels=None):
        if self.fail_search:
            raise RuntimeError("Geniffy search unavailable (mocked)")
        return [dict(item) for item in self._relevant(query, labels)[:limit]]

    def get_context(self, question, limit=12, agent_labels=None):
        if self.fail_context:
            raise RuntimeError("Geniffy context unavailable (mocked)")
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
def fake_geniffy2(monkeypatch):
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


def test_two_agents_exchange_knowledge_via_standardized_interface(client, fake_geniffy2):
    _register(client, AGENT_A)
    _register(client, AGENT_B)

    # Identification: each agent can retrieve its own registered information.
    me = client.get("/api/agents/agent-a")
    assert me.status_code == 200
    assert me.json()["agent_id"] == "agent-a"
    assert me.json()["name"] == "Alpha Agent"

    # Agent A completes a task and submits knowledge via the standard operation.
    knowledge_text = "Quokka checkout retries use exponential backoff with jitter, capped at thirty seconds."
    saved = client.post(
        "/api/agent/knowledge",
        json={
            "agent_id": "agent-a",
            "content": knowledge_text,
            "title": "Checkout retry policy",
            "task_ref": "Fix flaky checkout tests",
            "category": "detail",
            "metadata": {"service": "checkout"},
        },
    )
    assert saved.status_code == 200, saved.text
    body = saved.json()
    assert body["status"] == "saved"
    assert body["sync_status"] == "synced"
    assert body["memory_id"] == body["memory"]["id"]
    assert body["memory"]["agent_id"] == "agent-a"
    assert body["memory"]["kind"] == "detail"
    assert body["memory"]["metadata"]["task_ref"] == "Fix flaky checkout tests"
    assert body["memory"]["metadata"]["service"] == "checkout"

    # Agent B starts a related task: pre-task context before doing any work.
    context_response = client.post(
        "/api/agent/context",
        json={
            "agent_id": "agent-b",
            "task": "Investigate quokka checkout retries timing out",
            "project": "teambrain",
        },
    )
    assert context_response.status_code == 200, context_response.text
    context_body = context_response.json()
    assert knowledge_text in context_body["context"]
    assert context_body["project"] == "teambrain"
    assert context_body["memories"], "B received no attributed memories"
    top = context_body["memories"][0]
    assert top["agent_id"] == "agent-a"
    assert top["agent_name"] == "Alpha Agent"
    assert top["title"] == "Checkout retry policy"

    # Agent B contributes its own finding; unknown category kept in metadata.
    b_saved = client.post(
        "/api/agent/knowledge",
        json={
            "agent_id": "agent-b",
            "content": "Quokka checkout timeouts came from the payment gateway, not retries.",
            "category": "runbook",
        },
    )
    assert b_saved.status_code == 200, b_saved.text
    assert b_saved.json()["memory"]["kind"] is None
    assert b_saved.json()["memory"]["metadata"]["category"] == "runbook"

    # Agent A can now look up Agent B's knowledge independently of any task.
    search_response = client.get(
        "/api/agent/search",
        params={"agent_id": "agent-a", "query": "quokka checkout payment gateway timeouts"},
    )
    assert search_response.status_code == 200, search_response.text
    results = search_response.json()["results"]
    assert any(
        r["agent_id"] == "agent-b" and "payment gateway" in r["text"] for r in results
    ), results


@pytest.mark.parametrize("endpoint", ["context", "knowledge", "search"])
def test_unknown_agent_rejected(client, fake_geniffy2, endpoint):
    if endpoint == "context":
        response = client.post("/api/agent/context", json={"agent_id": "ghost", "task": "do a thing"})
    elif endpoint == "knowledge":
        response = client.post("/api/agent/knowledge", json={"agent_id": "ghost", "content": "some finding"})
    else:
        response = client.get("/api/agent/search", params={"agent_id": "ghost", "query": "anything"})
    assert response.status_code == 400, response.text
    assert "Unknown agent_id" in response.json()["detail"]


@pytest.mark.parametrize(
    "payload",
    [
        {"agent_id": "agent-a", "task": ""},
        {"agent_id": "agent-a", "task": "   "},
    ],
)
def test_empty_task_rejected(client, fake_geniffy2, payload):
    _register(client, AGENT_A)
    response = client.post("/api/agent/context", json=payload)
    assert response.status_code == 422, response.text


@pytest.mark.parametrize("content", ["", "   "])
def test_empty_knowledge_content_rejected(client, fake_geniffy2, content):
    _register(client, AGENT_A)
    response = client.post(
        "/api/agent/knowledge", json={"agent_id": "agent-a", "content": content}
    )
    assert response.status_code == 422, response.text


def test_sync_failure_is_reported_and_record_persisted(client, fake_geniffy2):
    _register(client, AGENT_A)
    fake_geniffy2.fail_save = True
    response = client.post(
        "/api/agent/knowledge",
        json={"agent_id": "agent-a", "content": "Knowledge that cannot sync right now."},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    # Never reported as saved when synchronization failed.
    assert body["status"] == "sync_failed"
    assert body["sync_status"] == "failed"
    assert body["sync_error"]
    # But the record is persisted locally and visible for retry.
    detail = client.get(f"/api/memories/{body['memory_id']}")
    assert detail.status_code == 200
    assert detail.json()["sync_status"] == "failed"
    assert detail.json()["content"] == "Knowledge that cannot sync right now."


def test_geniffy_unavailable_context_and_search_return_502(client, fake_geniffy2):
    _register(client, AGENT_A)
    fake_geniffy2.fail_context = True
    response = client.post(
        "/api/agent/context", json={"agent_id": "agent-a", "task": "anything at all"}
    )
    assert response.status_code == 502, response.text
    assert "Geniffy" in response.json()["detail"]

    fake_geniffy2.fail_context = False
    fake_geniffy2.fail_search = True
    response = client.get(
        "/api/agent/search", params={"agent_id": "agent-a", "query": "anything"}
    )
    assert response.status_code == 502, response.text
    assert "Geniffy" in response.json()["detail"]
