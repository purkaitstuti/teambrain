"""Tests for Stage 2 & 3: MCP server tools and workspace/private memory isolation."""

import pytest
import re
from fastapi.testclient import TestClient

from app.main import app
from app.models.agent import Agent
from app.models.human_user import HumanUser
from app.models.workspace import MembershipRole, Workspace, WorkspaceMembership
from app.security import generate_agent_api_key, hash_human_password, hash_token
from app.services import geniffy_service


class IsolatedFakeGeniffy:
    def __init__(self):
        self.store = []
        self._next_id = 3000
        self.fail_save = False
        self.fail_search = False
        self.fail_context = False

    def save_memory(self, text, title=None, labels=None, external_id=None):
        if self.fail_save:
            raise RuntimeError("Geniffy outage (mocked)")
        self._next_id += 1
        source_id = f"iso-{self._next_id}"
        self.store.append(
            {
                "id": self._next_id,
                "external_id": external_id,
                "text": text,
                "about": title,
                "kind": "detail",
                "source": {"id": source_id, "title": title, "labels": dict(labels or {})},
            }
        )
        return {"source_id": source_id, "status": "learned"}

    def _match(self, query, item):
        tokens = set(re.findall(r"[a-z0-9]+", query.lower()))
        hay = f"{item.get('text') or ''} {item.get('about') or ''}".lower()
        return sum(1 for t in tokens if len(t) > 2 and t in hay)

    def search_memories(self, query, limit=5, labels=None):
        if self.fail_search:
            raise RuntimeError("Geniffy search outage")
        ranked = [i for i in self.store if self._match(query, i) > 0]
        ranked.sort(key=lambda i: -self._match(query, i))
        return [dict(i) for i in ranked[:limit]]

    def get_context(self, question, limit=12, agent_labels=None):
        if self.fail_context:
            raise RuntimeError("Geniffy context outage")
        hits = self.search_memories(question, limit=limit)
        return "\n\n".join(i["text"] for i in hits)

    def correct_memory(self, memory_id, text):
        for item in self.store:
            if item["id"] == memory_id:
                item["text"] = text
                return {"id": memory_id, "source_id": item["source"]["id"]}
        raise RuntimeError("404 not found")

    def delete_memory(self, memory_id):
        self.store = [i for i in self.store if i["id"] != memory_id]
        return {"status": "deleted"}

    def get_memory(self, memory_id):
        for item in self.store:
            if item["id"] == memory_id:
                return item
        raise RuntimeError("404 not found")


@pytest.fixture()
def fake_geniffy_iso(monkeypatch):
    fake = IsolatedFakeGeniffy()
    monkeypatch.setattr(geniffy_service, "save_memory", fake.save_memory)
    monkeypatch.setattr(geniffy_service, "correct_memory", fake.correct_memory)
    monkeypatch.setattr(geniffy_service, "delete_memory", fake.delete_memory)
    monkeypatch.setattr(geniffy_service, "search_memories", fake.search_memories)
    monkeypatch.setattr(geniffy_service, "get_context", fake.get_context)
    monkeypatch.setattr(geniffy_service, "get_memory", fake.get_memory)
    return fake


def _setup_users_and_workspaces(db_setup):
    factory = db_setup["factory"]
    s = factory()
    try:
        u1 = HumanUser(
            user_id="iso-u1", email="u1@example.com", name="User One",
            password_hash=hash_human_password("pass123456"), active=True,
        )
        u2 = HumanUser(
            user_id="iso-u2", email="u2@example.com", name="User Two",
            password_hash=hash_human_password("pass123456"), active=True,
        )
        k1 = generate_agent_api_key()
        k2 = generate_agent_api_key()
        a1 = Agent(agent_id="chatgpt-1", name="ChatGPT", type="ai", api_key_hash=hash_token(k1), active=True)
        a2 = Agent(agent_id="claude-2", name="Claude", type="ai", api_key_hash=hash_token(k2), active=True)
        s.add_all([u1, u2, a1, a2])
        s.flush()

        ws_secret = Workspace(workspace_id="wks-secret", name="Secret Project", description="", created_by="iso-u1")
        ws_shared = Workspace(workspace_id="wks-shared", name="Shared Project", description="", created_by="iso-u1")
        s.add_all([ws_secret, ws_shared])
        s.flush()

        s.add_all([
            WorkspaceMembership(workspace_id=ws_secret.id, human_user_id="iso-u1", role=MembershipRole.OWNER),
            WorkspaceMembership(workspace_id=ws_secret.id, agent_id="chatgpt-1", role=MembershipRole.MEMBER),
            WorkspaceMembership(workspace_id=ws_shared.id, human_user_id="iso-u1", role=MembershipRole.OWNER),
            WorkspaceMembership(workspace_id=ws_shared.id, human_user_id="iso-u2", role=MembershipRole.MEMBER),
            WorkspaceMembership(workspace_id=ws_shared.id, agent_id="chatgpt-1", role=MembershipRole.MEMBER),
            WorkspaceMembership(workspace_id=ws_shared.id, agent_id="claude-2", role=MembershipRole.MEMBER),
        ])
        s.commit()
        return {
            "ws_secret_id": ws_secret.id,
            "ws_shared_id": ws_shared.id,
            "k1": k1,
            "k2": k2,
        }
    finally:
        s.close()


def test_detail_checks_authorization_before_provider_read(db_setup, fake_geniffy_iso, monkeypatch):
    info = _setup_users_and_workspaces(db_setup)
    client = TestClient(app)
    u1 = client.post("/api/auth/login", json={"email": "u1@example.com", "password": "pass123456"}).json()["access_token"]
    u2 = client.post("/api/auth/login", json={"email": "u2@example.com", "password": "pass123456"}).json()["access_token"]
    created = client.post("/api/memories/", json={"text": "private info", "workspace_id": info["ws_shared_id"], "visibility": "private"}, headers={"Authorization": f"Bearer {u1}"}).json()
    calls = []
    monkeypatch.setattr(geniffy_service, "get_source_text", lambda source_id: calls.append(source_id) or "private info")
    response = client.get(f"/api/memories/{created['db_id']}", headers={"Authorization": f"Bearer {u2}"})
    assert response.status_code == 403
    assert calls == []


def test_workspace_and_private_isolation_without_workspace_param(db_setup, fake_geniffy_iso):
    info = _setup_users_and_workspaces(db_setup)
    client = TestClient(app)
    u1_tok = client.post("/api/auth/login", json={"email": "u1@example.com", "password": "pass123456"}).json()["access_token"]
    u2_tok = client.post("/api/auth/login", json={"email": "u2@example.com", "password": "pass123456"}).json()["access_token"]
    h_u1 = {"Authorization": f"Bearer {u1_tok}"}
    h_u2 = {"Authorization": f"Bearer {u2_tok}"}
    h_a1 = {"Authorization": f"Bearer {info['k1']}"}
    h_a2 = {"Authorization": f"Bearer {info['k2']}"}

    # 1. Secret workspace memory submitted by User 1 / ChatGPT
    r_sec = client.post(
        "/api/memories/",
        json={"text": "Secret billing key rotation schedule omega", "title": "Secret Omega", "workspace_id": info["ws_secret_id"]},
        headers=h_u1,
    )
    assert r_sec.status_code == 200
    sec_id = r_sec.json()["db_id"]

    # 2. Private memory inside shared workspace submitted by User 1
    r_priv = client.post(
        "/api/memories/",
        json={"text": "Private personal draft omega", "title": "Private Omega", "workspace_id": info["ws_shared_id"], "visibility": "private"},
        headers=h_u1,
    )
    assert r_priv.status_code == 200
    priv_id = r_priv.json()["db_id"]

    # 3. Shared workspace memory submitted by ChatGPT
    r_pub = client.post(
        "/api/agent/knowledge",
        json={"agent_id": "chatgpt-1", "content": "Shared project decision omega", "title": "Shared Omega", "workspace_id": info["ws_shared_id"]},
        headers=h_a1,
    )
    assert r_pub.status_code == 200

    # User 2 lists ALL memories WITHOUT specifying workspace_id:
    # Must see Shared Omega, MUST NOT see Secret Omega or Private Omega
    listed2 = client.get("/api/memories/", headers=h_u2).json()["memories"]
    titles2 = [m["title"] for m in listed2]
    assert "Shared Omega" in titles2
    assert "Secret Omega" not in titles2
    assert "Private Omega" not in titles2

    # User 2 searches WITHOUT workspace_id: must not see Secret Omega or Private Omega
    searched2 = client.get("/api/memories/search?query=omega", headers=h_u2).json()["results"]
    assert all(m.get("title") == "Shared Omega" for m in searched2), searched2

    # Claude (Agent 2, member only of ws_shared) calls POST /api/agent/context without workspace_id:
    ctx2 = client.post(
        "/api/agent/context",
        json={"agent_id": "claude-2", "task": "What decisions exist about omega?"},
        headers=h_a2,
    ).json()
    assert "Shared project decision omega" in ctx2["context"]
    assert "Secret billing key" not in ctx2["context"]
    assert "Private personal draft" not in ctx2["context"]

    def mcp(name, arguments):
        return client.post("/api/mcp", headers=h_a2, json={
            "jsonrpc": "2.0", "id": 1, "method": "tools/call",
            "params": {"name": name, "arguments": arguments},
        }).json()

    bundle = mcp("teambrain_get_context", {"question": "omega"})["result"]["structuredContent"]
    assert bundle["context"] == "Shared project decision omega"
    for hidden_id in (sec_id, priv_id):
        denied = mcp("teambrain_get_history", {"memory_id": hidden_id})
        assert denied["error"]["code"] == -32602 and "result" not in denied

    shared = {"workspace_id": info["ws_shared_id"], "text": "Human approval omega"}
    assert client.post("/api/memories/", json=shared, headers=h_u1).json()["status"] == "saved"
    mixed = mcp("teambrain_get_context", {"question": "omega"})["result"]["structuredContent"]
    assert {m["content"] for m in mixed["memories"]} == {"Human approval omega", "Shared project decision omega"}
    assert any(m["human_user_id"] for m in mixed["memories"])

    fake_geniffy_iso.fail_save = fake_geniffy_iso.fail_search = True
    for visibility in ("shared", "private"):
        draft = {**shared, "text": f"{visibility} draft omega", "visibility": visibility}
        assert client.post("/api/memories/", json=draft, headers=h_u1).json()["status"] == "sync_failed"
    recovery = mcp("teambrain_get_context", {"question": "omega"})["result"]["structuredContent"]
    assert recovery["retrieval_status"] == "degraded"
    assert recovery["context"] == "[Unsynced local recovery] shared draft omega"
    fake_geniffy_iso.fail_save = fake_geniffy_iso.fail_search = False

    # Direct access to secret/private memory returns 403 for User 2
    assert client.get(f"/api/memories/{sec_id}", headers=h_u2).status_code == 403
    assert client.get(f"/api/memories/{priv_id}", headers=h_u2).status_code == 403

    # Authoring human User 1 CAN delete their own memory
    assert client.delete(f"/api/memories/{priv_id}", headers=h_u1).status_code == 200


def test_mcp_server_initialize_list_and_tools(db_setup, fake_geniffy_iso):
    info = _setup_users_and_workspaces(db_setup)
    client = TestClient(app)
    h_a1 = {"Authorization": f"Bearer {info['k1']}"}
    h_a2 = {"Authorization": f"Bearer {info['k2']}"}

    # Initialize & list tools
    init_res = client.post(
        "/api/mcp",
        json={"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}},
        headers=h_a1,
    )
    assert init_res.status_code == 200
    assert init_res.json()["result"]["serverInfo"]["name"] == "teambrain-mcp"

    list_res = client.post(
        "/api/mcp",
        json={"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}},
        headers=h_a1,
    )
    tool_names = [t["name"] for t in list_res.json()["result"]["tools"]]
    for expected in (
        "teambrain_save_knowledge",
        "teambrain_search_memory",
        "teambrain_get_context",
        "teambrain_update_knowledge",
        "teambrain_record_task",
        "teambrain_record_failed_fix",
        "teambrain_report_changes",
        "teambrain_get_history",
    ):
        assert expected in tool_names

    # Agent 1 saves knowledge + records failed fix + reports change in shared workspace
    save_res = client.post(
        "/api/mcp",
        json={
            "jsonrpc": "2.0",
            "id": 3,
            "method": "tools/call",
            "params": {
                "name": "teambrain_save_knowledge",
                "arguments": {
                    "title": "Auth architecture",
                    "content": "Use Supabase JWT verification for all Google login sessions.",
                    "category": "architecture",
                    "workspace_id": info["ws_shared_id"],
                },
            },
        },
        headers=h_a1,
    )
    assert save_res.status_code == 200
    saved_struct = save_res.json()["result"]["structuredContent"]
    assert saved_struct["status"] == "saved"
    mem_id = saved_struct["memory"]["id"]

    fail_res = client.post(
        "/api/mcp",
        json={
            "jsonrpc": "2.0",
            "id": 4,
            "method": "tools/call",
            "params": {
                "name": "teambrain_record_failed_fix",
                "arguments": {
                    "problem": "PostgreSQL SSL handshake error",
                    "failed_approach": "Disabling TLS verification globally",
                    "why_failed": "Breaks staging compliance checks",
                    "successful_alternative": "Mount internal CA bundle",
                    "workspace_id": info["ws_shared_id"],
                },
            },
        },
        headers=h_a1,
    )
    assert fail_res.json()["result"]["structuredContent"]["status"] == "recorded"

    # Agent 2 retrieves context via MCP
    ctx_res = client.post(
        "/api/mcp",
        json={
            "jsonrpc": "2.0",
            "id": 5,
            "method": "tools/call",
            "params": {
                "name": "teambrain_get_context",
                "arguments": {
                    "question": "Supabase Google login architecture",
                    "workspace_id": info["ws_shared_id"],
                },
            },
        },
        headers=h_a2,
    )
    ctx_struct = ctx_res.json()["result"]["structuredContent"]
    assert "Supabase JWT verification" in ctx_struct["context"]
    assert len(ctx_struct["memories"]) >= 1

    # Agent 2 updates & checks history via MCP
    upd_res = client.post(
        "/api/mcp",
        json={
            "jsonrpc": "2.0",
            "id": 6,
            "method": "tools/call",
            "params": {
                "name": "teambrain_update_knowledge",
                "arguments": {
                    "memory_id": mem_id,
                    "content": "Use Supabase JWT + JWKS RS256 verification for all Google login sessions.",
                },
            },
        },
        headers=h_a2,
    )
    assert upd_res.json()["result"]["structuredContent"]["status"] == "updated"

    hist_res = client.post(
        "/api/mcp",
        json={
            "jsonrpc": "2.0",
            "id": 7,
            "method": "tools/call",
            "params": {"name": "teambrain_get_history", "arguments": {"memory_id": mem_id}},
        },
        headers=h_a1,
    )
    assert len(hist_res.json()["result"]["structuredContent"]["memory"]["history"]) == 1


def test_mcp_oauth_discovery_pkce_and_revocation(db_setup, fake_geniffy_iso, monkeypatch):
    import base64
    import hashlib
    from urllib.parse import parse_qs, urlparse

    monkeypatch.setenv("TEAMBRAIN_ALLOW_UNAUTHENTICATED_DEV", "0")
    info = _setup_users_and_workspaces(db_setup)
    client = TestClient(app)

    # 1. Unauthenticated /api/mcp advertises RFC 9728 protected-resource metadata
    unauth = client.post(
        "/api/mcp",
        json={"jsonrpc": "2.0", "id": 1, "method": "initialize"},
        headers={"Host": "84e4631f79bafa.app.lhr.life"},
    )
    assert unauth.status_code == 401
    www_auth = unauth.headers.get("www-authenticate", "")
    assert "https://84e4631f79bafa.app.lhr.life/.well-known/oauth-protected-resource" in www_auth

    # 2. Protected resource & authorization server metadata
    prm = client.get(
        "/.well-known/oauth-protected-resource",
        headers={"Host": "84e4631f79bafa.app.lhr.life"},
    ).json()
    assert prm["resource"] == "https://84e4631f79bafa.app.lhr.life/api/mcp"
    asm = client.get(
        "/.well-known/oauth-authorization-server",
        headers={"Host": "84e4631f79bafa.app.lhr.life"},
    ).json()
    assert asm["authorization_endpoint"] == "https://84e4631f79bafa.app.lhr.life/api/mcp/oauth/authorize"
    assert asm["token_endpoint"] == "https://84e4631f79bafa.app.lhr.life/api/mcp/oauth/token"
    assert asm["registration_endpoint"] == "https://84e4631f79bafa.app.lhr.life/api/mcp/oauth/register"

    # 3. Dynamic Client Registration
    reg = client.post(
        "/api/mcp/oauth/register",
        json={
            "client_name": "ChatGPT MCP",
            "redirect_uris": ["https://chatgpt.com/connector/oauth/cb123"],
            "token_endpoint_auth_method": "none",
        },
    )
    assert reg.status_code == 201
    client_id = reg.json()["client_id"]

    # 4. Consent page renders + PKCE authorization issues code
    verifier = "dBjftJeZ4CVP-mB92K27uhbUJU1p1r_wW1gFWFOEjXk"
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode("ascii")).digest()).rstrip(b"=").decode("ascii")

    form = client.get(
        "/api/mcp/oauth/authorize",
        params={
            "client_id": client_id,
            "redirect_uri": "https://chatgpt.com/connector/oauth/cb123",
            "state": "st-xyz",
            "code_challenge": challenge,
            "code_challenge_method": "S256",
        },
    )
    assert form.status_code == 200
    assert "Authorize MCP Connection" in form.text

    auth_resp = client.post(
        "/api/mcp/oauth/authorize",
        data={
            "api_key": info["k1"],
            "client_id": client_id,
            "redirect_uri": "https://chatgpt.com/connector/oauth/cb123",
            "state": "st-xyz",
            "code_challenge": challenge,
            "code_challenge_method": "S256",
            "scope": "mcp:tools",
        },
        follow_redirects=False,
    )
    assert auth_resp.status_code == 302
    loc = urlparse(auth_resp.headers["location"])
    qs = parse_qs(loc.query)
    assert qs["state"] == ["st-xyz"]
    code = qs["code"][0]

    # 5. Token exchange validates PKCE and returns access_token
    bad_tok = client.post(
        "/api/mcp/oauth/token",
        data={
            "grant_type": "authorization_code",
            "code": code,
            "redirect_uri": "https://chatgpt.com/connector/oauth/cb123",
            "client_id": client_id,
            "code_verifier": "wrong-verifier",
        },
    )
    assert bad_tok.status_code == 400

    tok = client.post(
        "/api/mcp/oauth/token",
        data={
            "grant_type": "authorization_code",
            "code": code,
            "redirect_uri": "https://chatgpt.com/connector/oauth/cb123",
            "client_id": client_id,
            "code_verifier": verifier,
        },
    )
    assert tok.status_code == 200, tok.text
    mcp_access_token = tok.json()["access_token"]

    # 6. Token authenticates MCP tools/call cleanly
    save_res = client.post(
        "/api/mcp",
        json={
            "jsonrpc": "2.0",
            "id": 99,
            "method": "tools/call",
            "params": {
                "name": "teambrain_save_knowledge",
                "arguments": {
                    "title": "OAuth MCP Save",
                    "content": "Saved directly via ChatGPT OAuth MCP connector!",
                    "workspace_id": info["ws_shared_id"],
                },
            },
        },
        headers={"Authorization": f"Bearer {mcp_access_token}"},
    )
    assert save_res.status_code == 200, save_res.text
    assert save_res.json()["result"]["structuredContent"]["status"] == "saved"

