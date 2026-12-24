"""End-to-end verification of Scenarios TEST 1 through TEST 10
for the TeamBrain Universal Shared Memory System.
"""

from concurrent.futures import ThreadPoolExecutor
import os
import re
import threading

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.models.human_user import HumanUser
from app.routes import human_auth
from app.security import hash_human_password
from app.services import geniffy_service


class ThreadSafeFakeGeniffy:
    def __init__(self):
        self._lock = threading.Lock()
        self.store = []
        self._next_id = 5000
        self.fail_save = False
        self.fail_search = False
        self.fail_context = False

    def save_memory(self, text, title=None, labels=None, external_id=None):
        with self._lock:
            if self.fail_save:
                raise RuntimeError("Geniffy temporary outage")
            self._next_id += 1
            gid = self._next_id
            sid = f"u-{gid}"
            self.store.append(
                {
                    "id": gid,
                    "text": text,
                    "about": title,
                    "kind": "detail",
                    "source": {"id": sid, "title": title, "labels": dict(labels or {})},
                }
            )
            return {"source_id": sid, "status": "learned"}

    @staticmethod
    def _score(query, item):
        q_tokens = set(re.findall(r"[a-z0-9]+", query.lower())) - {
            "what", "should", "i", "know", "about", "this", "the", "a", "an", "and", "or", "for", "to", "in"
        }
        hay = f"{item.get('text') or ''} {item.get('about') or ''}".lower()
        h_tokens = set(re.findall(r"[a-z0-9]+", hay))
        return len(q_tokens & h_tokens)

    def search_memories(self, query, limit=5, labels=None):
        with self._lock:
            if self.fail_search:
                raise RuntimeError("Geniffy search outage")
            ranked = [dict(item) for item in self.store if self._score(query, item) > 0]
            ranked.sort(key=lambda it: -self._score(query, it))
            return ranked[:limit]

    def get_context(self, question, limit=12, agent_labels=None):
        with self._lock:
            if self.fail_context:
                raise RuntimeError("Geniffy context outage")
            ranked = [dict(item) for item in self.store if self._score(question, item) > 0]
            ranked.sort(key=lambda it: -self._score(question, it))
            return "\n\n".join(i["text"] for i in ranked[:limit])

    def correct_memory(self, memory_id, text):
        with self._lock:
            for item in self.store:
                if item["id"] == memory_id:
                    item["text"] = text
                    return {"id": memory_id, "source_id": item["source"]["id"]}
            raise RuntimeError("404 not found")

    def delete_memory(self, memory_id):
        with self._lock:
            self.store = [i for i in self.store if i["id"] != memory_id]
            return {"status": "deleted"}

    def get_memory(self, memory_id):
        with self._lock:
            for item in self.store:
                if item["id"] == memory_id:
                    return dict(item)
            raise RuntimeError("404 not found")


@pytest.fixture()
def fake_geniffy_universal(monkeypatch):
    fake = ThreadSafeFakeGeniffy()
    monkeypatch.setattr(geniffy_service, "save_memory", fake.save_memory)
    monkeypatch.setattr(geniffy_service, "correct_memory", fake.correct_memory)
    monkeypatch.setattr(geniffy_service, "delete_memory", fake.delete_memory)
    monkeypatch.setattr(geniffy_service, "search_memories", fake.search_memories)
    monkeypatch.setattr(geniffy_service, "get_context", fake.get_context)
    monkeypatch.setattr(geniffy_service, "get_memory", fake.get_memory)
    return fake


def _create_human(factory, user_id, email, name):
    s = factory()
    try:
        u = HumanUser(
            user_id=user_id,
            email=email,
            name=name,
            password_hash=hash_human_password("secretpass123"),
            active=True,
        )
        s.add(u)
        s.commit()
    finally:
        s.close()


def _login_human(client, email):
    res = client.post("/api/auth/login", json={"email": email, "password": "secretpass123"})
    assert res.status_code == 200, res.text
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


def test_universal_shared_memory_scenarios_1_through_9(db_setup, fake_geniffy_universal):
    """Covers TEST 1 through TEST 9 in a realistic multi-user, multi-platform workflow."""
    factory = db_setup["factory"]
    _create_human(factory, "u1-alice", "alice@example.com", "Alice")
    _create_human(factory, "u2-bob", "bob@example.com", "Bob")
    _create_human(factory, "u3-carol", "carol@example.com", "Carol")
    _create_human(factory, "u4-mallory", "mallory@example.com", "Mallory")

    client = TestClient(app)
    h_u1 = _login_human(client, "alice@example.com")
    h_u2 = _login_human(client, "bob@example.com")
    h_u3 = _login_human(client, "carol@example.com")
    h_u4 = _login_human(client, "mallory@example.com")

    # Alice creates a collaborative workspace and invites Bob & Carol
    ws_res = client.post(
        "/api/workspaces/",
        json={"name": "Apollo Core", "description": "Shared multi-agent platform"},
        headers=h_u1,
    )
    assert ws_res.status_code == 200, ws_res.text
    ws_id = ws_res.json()["id"]
    ws_str = ws_res.json()["workspace_id"]

    assert client.post(
        "/api/workspaces/invite-by-email",
        json={"email": "bob@example.com", "role": "member", "workspace_id": ws_str},
        headers=h_u1,
    ).status_code == 200
    assert client.post(
        "/api/workspaces/invite-by-email",
        json={"email": "carol@example.com", "role": "member", "workspace_id": ws_str},
        headers=h_u1,
    ).status_code == 200

    # Connect ChatGPT (User 1), Claude (User 2), and Antigravity (User 3)
    chatgpt = client.post(
        "/api/agents/my",
        json={"name": "Alice ChatGPT", "platform": "chatgpt", "agent_id": "chatgpt-alice", "workspace_ids": [ws_id]},
        headers=h_u1,
    ).json()
    h_chatgpt = {"Authorization": f"Bearer {chatgpt['api_key']}"}

    claude = client.post(
        "/api/agents/my",
        json={"name": "Bob Claude", "platform": "claude", "agent_id": "claude-bob", "workspace_ids": [ws_id]},
        headers=h_u2,
    ).json()
    h_claude = {"Authorization": f"Bearer {claude['api_key']}"}

    antigravity = client.post(
        "/api/agents/my",
        json={"name": "Carol Antigravity", "platform": "antigravity", "agent_id": "antigravity-carol", "workspace_ids": [ws_id]},
        headers=h_u3,
    ).json()
    h_ag = {"Authorization": f"Bearer {antigravity['api_key']}"}

    # TEST 1: User 1 submits an architectural decision through ChatGPT
    t1 = client.post(
        "/api/agent/knowledge",
        json={
            "agent_id": "chatgpt-alice",
            "workspace_id": ws_id,
            "title": "PostgreSQL Primary Store",
            "category": "architecture",
            "content": "Apollo Core uses PostgreSQL with pgvector and Geniffy semantic indexing for billing ledger durability.",
        },
        headers=h_chatgpt,
    )
    assert t1.status_code == 200, t1.text
    assert t1.json()["status"] == "saved"
    assert t1.json()["memory"]["agent_platform"] == "chatgpt"

    # TEST 2: User 2 retrieves ChatGPT's memory through Claude (REST + MCP)
    t2 = client.post(
        "/api/agent/context",
        json={
            "agent_id": "claude-bob",
            "workspace_id": ws_id,
            "task": "What database architecture does Apollo Core billing ledger use?",
        },
        headers=h_claude,
    )
    assert t2.status_code == 200, t2.text
    assert "pgvector" in t2.json()["context"]
    assert any(m["agent_id"] == "chatgpt-alice" for m in t2.json()["memories"])

    # TEST 3: User 3 submits implementation details through Antigravity (via MCP)
    t3 = client.post(
        "/api/mcp",
        json={
            "jsonrpc": "2.0",
            "id": 10,
            "method": "tools/call",
            "params": {
                "name": "teambrain_report_changes",
                "arguments": {
                    "workspace_id": ws_id,
                    "title": "Billing retry worker implementation",
                    "summary": "Implemented idempotent invoice retry worker using exponential backoff on billing ledger deadlocks.",
                    "files": ["backend/app/workers/invoice_retry.py"],
                },
            },
        },
        headers=h_ag,
    )
    assert t3.status_code == 200, t3.text
    assert t3.json()["result"]["structuredContent"]["status"] == "reported"

    # TEST 4: User 1 retrieves knowledge contributed by User 3 (Dashboard Ask TeamBrain + ChatGPT)
    t4_human = client.get(
        "/api/memories/context",
        params={"question": "How were billing ledger deadlocks handled in invoice retry worker?", "workspace_id": ws_id},
        headers=h_u1,
    )
    assert t4_human.status_code == 200
    assert "exponential backoff" in t4_human.json()["context"]
    assert any(m["agent_id"] == "antigravity-carol" for m in t4_human.json()["memories"])

    t4_agent = client.get(
        "/api/agent/search",
        params={"agent_id": "chatgpt-alice", "workspace_id": ws_id, "query": "invoice retry worker deadlocks"},
        headers=h_chatgpt,
    )
    assert any("exponential backoff" in r["text"] for r in t4_agent.json()["results"])

    # TEST 5: Two agents submit nearly identical memories -> duplicate handled cleanly
    t5 = client.post(
        "/api/agent/knowledge",
        json={
            "agent_id": "claude-bob",
            "workspace_id": ws_id,
            "title": "PostgreSQL Primary Store",
            "content": "Apollo Core uses PostgreSQL with pgvector and Geniffy semantic indexing for billing ledger durability.",
        },
        headers=h_claude,
    )
    assert t5.status_code == 200
    assert t5.json()["status"] == "duplicate"
    assert t5.json()["existing_memory"]["agent_id"] == "chatgpt-alice"

    # TEST 6: Unauthorized user (Mallory) & private memories are strictly isolated
    priv = client.post(
        "/api/memories/",
        json={
            "title": "Alice private note",
            "text": "Sensitive payroll calculation formula zeta99",
            "workspace_id": ws_id,
            "visibility": "private",
        },
        headers=h_u1,
    ).json()
    priv_id = priv["db_id"]

    # Unauthorized User 4 cannot list/search/read workspace or private memories
    assert client.get(f"/api/memories/?workspace_id={ws_id}", headers=h_u4).status_code == 403
    assert client.get(f"/api/memories/{priv_id}", headers=h_u4).status_code == 403
    assert all("zeta99" not in m["text"] for m in client.get("/api/memories/", headers=h_u4).json()["memories"])
    assert all("pgvector" not in m["text"] for m in client.get("/api/memories/", headers=h_u4).json()["memories"])
    # Workspace collaborator User 2 also CANNOT read Alice's private memory
    assert client.get(f"/api/memories/{priv_id}", headers=h_u2).status_code == 403
    assert all("zeta99" not in m["text"] for m in client.get(f"/api/memories/?workspace_id={ws_id}", headers=h_u2).json()["memories"])

    # TEST 7: Temporary Geniffy outage does NOT cause memory loss & recovers on retry
    fake_geniffy_universal.fail_save = True
    t7_fail = client.post(
        "/api/agent/knowledge",
        json={
            "agent_id": "claude-bob",
            "workspace_id": ws_id,
            "allow_duplicate": True,
            "title": "Outage Resilience Rule",
            "content": "Circuit breaker opens after five upstream Geniffy timeouts.",
        },
        headers=h_claude,
    )
    assert t7_fail.status_code == 200
    assert t7_fail.json()["status"] == "sync_failed"
    assert t7_fail.json()["sync_status"] == "failed"
    outage_mem_id = t7_fail.json()["db_id"]

    # Still retrievable locally during/after outage
    local_hits = client.get(
        "/api/memories/search",
        params={"query": "Circuit breaker timeouts", "workspace_id": ws_id},
        headers=h_u1,
    ).json()["results"]
    assert any(h["db_id"] == outage_mem_id for h in local_hits)

    # Geniffy recovers -> retry sync succeeds
    fake_geniffy_universal.fail_save = False
    retry_res = client.post(f"/api/memories/{outage_mem_id}/retry-sync", headers=h_u2)
    assert retry_res.status_code == 200
    assert retry_res.json()["sync_status"] == "synced"

    # TEST 8: Multiple agents contribute and retrieve concurrently
    def _worker_write(idx, hdrs, aid):
        c = TestClient(app)
        return c.post(
            "/api/agent/knowledge",
            json={
                "agent_id": aid,
                "workspace_id": ws_id,
                "allow_duplicate": True,
                "title": f"Concurrent fact {idx}",
                "content": f"Concurrent microservice token_{idx} verified across threads.",
            },
            headers=hdrs,
        ).status_code

    def _worker_read(hdrs, aid):
        c = TestClient(app)
        return c.get(
            "/api/agent/search",
            params={"agent_id": aid, "workspace_id": ws_id, "query": "billing ledger"},
            headers=hdrs,
        ).status_code

    with ThreadPoolExecutor(max_workers=6) as pool:
        futs = [
            pool.submit(_worker_write, 1, h_chatgpt, "chatgpt-alice"),
            pool.submit(_worker_write, 2, h_claude, "claude-bob"),
            pool.submit(_worker_write, 3, h_ag, "antigravity-carol"),
            pool.submit(_worker_read, h_chatgpt, "chatgpt-alice"),
            pool.submit(_worker_read, h_claude, "claude-bob"),
            pool.submit(_worker_read, h_ag, "antigravity-carol"),
        ]
        statuses = [f.result() for f in futs]
    assert all(code == 200 for code in statuses), statuses

    # TEST 9: Dashboard memory cards and connected agent telemetry are accurate
    dash_mems = client.get(f"/api/memories/?workspace_id={ws_id}", headers=h_u1).json()["memories"]
    assert any(m["title"] == "Outage Resilience Rule" and m["sync_status"] == "synced" and m["updated_at"] for m in dash_mems)
    assert any(m["visibility"] == "private" and m["human_name"] == "Alice" for m in dash_mems)

    connected = client.get("/api/agents/connected", headers=h_u1).json()["agents"]
    by_id = {a["agent_id"]: a for a in connected}
    assert by_id["chatgpt-alice"]["platform"] == "chatgpt"
    assert by_id["claude-bob"]["platform"] == "claude"
    assert by_id["antigravity-carol"]["platform"] == "antigravity"
    assert by_id["chatgpt-alice"]["memories_contributed"] >= 2
    assert by_id["claude-bob"]["memories_retrieved"] >= 1
    assert by_id["chatgpt-alice"]["last_active_at"] is not None


def test_scenario_10_admin_human_google_and_agent_auth_preserved(db_setup, monkeypatch, fake_geniffy_universal):
    """TEST 10: Admin login, Google/Human login, and Agent API key auth + rotation/revocation."""
    monkeypatch.setenv("TEAMBRAIN_ADMIN_USERNAME", "rootadmin")
    monkeypatch.setenv("TEAMBRAIN_ADMIN_PASSWORD", "AdminPass!999")
    monkeypatch.delenv("TEAMBRAIN_ADMIN_PASSWORD_HASH", raising=False)
    monkeypatch.setenv("TEAMBRAIN_ALLOW_UNAUTHENTICATED_DEV", "0")

    client = TestClient(app)

    # Admin login & diagnostics still work
    adm = client.post("/api/admin/login", json={"username": "rootadmin", "password": "AdminPass!999"})
    assert adm.status_code == 200, adm.text
    adm_hdr = {"Authorization": f"Bearer {adm.json()['access_token']}"}
    assert client.get("/api/admin/me", headers=adm_hdr).json()["admin"]["username"] == "rootadmin"
    assert client.get("/health/deps", headers=adm_hdr).status_code == 200

    # Google login (with mocked Supabase verification) works cleanly
    monkeypatch.setattr(
        human_auth,
        "verify_supabase_token",
        lambda tok: {
            "sub": "sub-google-10",
            "email": "guser10@gmail.com",
            "name": "Google Tester",
            "email_verified": True,
        },
    )
    g_res = client.post("/api/auth/google", json={"access_token": "valid-supabase-jwt"})
    assert g_res.status_code == 200, g_res.text
    human_hdr = {"Authorization": f"Bearer {g_res.json()['access_token']}"}
    assert client.get("/api/auth/me", headers=human_hdr).json()["user"]["email"] == "guser10@gmail.com"

    # Human connects personal agent, authenticates with API key, rotates, revokes
    conn = client.post(
        "/api/agents/my",
        json={"name": "Personal Cursor", "platform": "cursor", "agent_id": "cursor-g10"},
        headers=human_hdr,
    )
    assert conn.status_code == 200, conn.text
    key1 = conn.json()["api_key"]
    assert client.get("/api/agents/cursor-g10", headers={"Authorization": f"Bearer {key1}"}).status_code == 200

    rot = client.post("/api/agents/my/cursor-g10/rotate-api-key", headers=human_hdr)
    assert rot.status_code == 200
    key2 = rot.json()["api_key"]
    assert client.get("/api/agents/cursor-g10", headers={"Authorization": f"Bearer {key1}"}).status_code == 401
    assert client.get("/api/agents/cursor-g10", headers={"Authorization": f"Bearer {key2}"}).status_code == 200

    rev = client.post("/api/agents/my/cursor-g10/revoke-api-key", headers=human_hdr)
    assert rev.status_code == 200
    assert client.get("/api/agents/cursor-g10", headers={"Authorization": f"Bearer {key2}"}).status_code == 401
