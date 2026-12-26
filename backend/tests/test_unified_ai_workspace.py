"""End-to-end tests for the Unified AI Workspace feature (Section 13 scenarios)."""

from __future__ import annotations

import json
import threading
from datetime import timedelta

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.main import app
from app.models.agent import Agent, utcnow
from app.models.human_user import HumanUser
from app.models.mcp_oauth import McpOAuthToken
from app.models.memory import Memory
from app.models.workspace import MembershipRole, Workspace, WorkspaceMembership
from app.models.workspace_task import WorkspaceTask, WorkspaceTaskStatus
from app.security import create_human_session, hash_token
from tests.conftest import TEST_ADMIN_PASSWORD, TEST_ADMIN_TOKEN, TEST_ADMIN_USERNAME
from test_cross_agent_workflow import semantic_geniffy


def _create_human(factory, user_id: str, email: str, name: str) -> str:
    db = factory()
    try:
        user = HumanUser(
            user_id=user_id,
            email=email,
            name=name,
            active=True,
        )
        db.add(user)
        db.commit()
        db.refresh(user)
        return create_human_session(db, user)
    finally:
        db.close()


def _mcp_call(client: TestClient, bearer: str, tool_name: str, arguments: dict, req_id: int = 1) -> dict:
    resp = client.post(
        "/api/mcp",
        headers={"Authorization": f"Bearer {bearer}"},
        json={
            "jsonrpc": "2.0",
            "id": req_id,
            "method": "tools/call",
            "params": {"name": tool_name, "arguments": arguments},
        },
    )
    assert resp.status_code == 200, resp.text
    return resp.json()


def _setup_project_and_agents(db_setup, fake_geniffy):
    factory = db_setup["factory"]
    owner_token = _create_human(factory, "usr-owner", "owner@teambrain.test", "Alice Owner")
    outsider_token = _create_human(factory, "usr-outsider", "outsider@teambrain.test", "Bob Outsider")
    admin_client = TestClient(app, headers={"Authorization": f"Bearer {TEST_ADMIN_TOKEN}"})
    owner_client = TestClient(app, headers={"Authorization": f"Bearer {owner_token}"})
    outsider_client = TestClient(app, headers={"Authorization": f"Bearer {outsider_token}"})

    # Create Project A
    ws_resp = owner_client.post(
        "/api/workspaces",
        json={"name": "TeamBrain Project", "description": "Unified cross-platform AI memory workspace."},
    )
    assert ws_resp.status_code == 200, ws_resp.text
    ws = ws_resp.json()
    ws_id = ws["id"]
    ws_str = ws["workspace_id"]

    # Add a pending task for context handoff
    task_resp = owner_client.post(
        f"/api/workspaces/{ws_str}/tasks",
        json={"title": "Verify MCP OAuth consent copy", "description": "Keep setup steps clear.", "priority": "high"},
    )
    assert task_resp.status_code == 200, task_resp.text

    # Connect ChatGPT, Claude, Antigravity (via /api/agents/my)
    gpt_resp = owner_client.post(
        "/api/agents/my",
        json={"agent_id": "tb-gpt", "name": "TeamBrain GPT", "platform": "chatgpt", "workspace_ids": [ws_id]},
    )
    assert gpt_resp.status_code == 200, gpt_resp.text
    gpt_key = gpt_resp.json()["api_key"]

    claude_resp = owner_client.post(
        "/api/agents/my",
        json={"agent_id": "tb-claude", "name": "TeamBrain Claude", "platform": "claude", "workspace_ids": [ws_id]},
    )
    assert claude_resp.status_code == 200, claude_resp.text
    claude_key = claude_resp.json()["api_key"]

    ag_resp = owner_client.post(
        "/api/agents/my",
        json={"agent_id": "tb-antigravity", "name": "TeamBrain Antigravity", "platform": "antigravity", "workspace_ids": [ws_id]},
    )
    assert ag_resp.status_code == 200, ag_resp.text
    ag_key = ag_resp.json()["api_key"]

    return {
        "factory": factory,
        "ws": ws,
        "ws_id": ws_id,
        "ws_str": ws_str,
        "admin_client": admin_client,
        "owner_client": owner_client,
        "outsider_client": outsider_client,
        "owner_token": owner_token,
        "outsider_token": outsider_token,
        "gpt_key": gpt_key,
        "claude_key": claude_key,
        "ag_key": ag_key,
    }


def test_mcp_verification_requires_discovery_and_authorized_read(db_setup, fake_geniffy):
    env = _setup_project_and_agents(db_setup, fake_geniffy)
    owner = env["owner_client"]
    agent = TestClient(app, headers={"Authorization": "Bearer " + env["claude_key"]})

    def evidence():
        agents = owner.get("/api/agents/connected").json()["agents"]
        return next(a for a in agents if a["agent_id"] == "tb-claude")["mcp_verified_projects"]

    def rpc(method, **params):
        return agent.post("/api/mcp", json={"jsonrpc": "2.0", "method": method, "id": 1, "params": params})

    read = dict(name="teambrain_get_project_overview", arguments={"workspace_id": env["ws_id"]})
    assert not evidence()
    assert rpc("initialize", protocolVersion="2025-06-18").json()["result"]["protocolVersion"] == "2025-06-18"
    note = agent.post("/api/mcp", json={"jsonrpc": "2.0", "method": "notifications/initialized"})
    assert note.status_code == 202 and not note.content
    assert "result" in rpc("tools/call", **read).json() and list(evidence()) == [str(env["ws_id"])]
    assert rpc("tools/list").json()["result"]["tools"] and list(evidence()) == [str(env["ws_id"])]
    assert "error" in rpc("tools/call", name=read["name"], arguments={"workspace_id": 999999}).json()
    assert list(evidence()) == [str(env["ws_id"])]
    assert "result" in rpc("tools/call", **read).json()
    assert list(evidence()) == [str(env["ws_id"])]
    assert owner.post("/api/agents/my/tb-claude/rotate-api-key").status_code == 200
    assert rpc("tools/list").status_code == 401 and not evidence()


def test_mcp_chatgpt_cached_discovery_and_reinitialize_preserve_verification(db_setup, fake_geniffy):
    env = _setup_project_and_agents(db_setup, fake_geniffy)
    owner = env["owner_client"]
    # Exercise the ChatGPT OAuth bearer path and verify the current agent's persisted card.
    # A bearer token represents the already-authenticated MCP credential. OAuth
    # binding is independently covered by the PKCE and revocation regression.
    agent = TestClient(app, headers={"Authorization": "Bearer " + env["gpt_key"]})
    def rpc(method, **params):
        return agent.post("/api/mcp", json={"jsonrpc":"2.0","method":method,"id":1,"params":params})
    def card():
        return next(a for a in owner.get("/api/agents/connected").json()["agents"]
                    if a["agent_id"] == "tb-gpt")
    assert rpc("initialize", protocolVersion="2025-06-18").status_code == 200
    assert rpc("tools/list").status_code == 200
    assert rpc("tools/call", name="teambrain_get_project_overview",
               arguments={"workspace_id":env["ws_id"]}).json()["result"]["isError"] is False
    assert str(env["ws_id"]) in card()["mcp_verified_projects"]
    # Cached discovery may omit tools/list. A successful authorized read is sufficient.
    assert rpc("initialize", protocolVersion="2025-06-18").status_code == 200
    assert rpc("tools/call", name="teambrain_get_project_overview",
               arguments={"workspace_id":env["ws_id"]}).json()["result"]["isError"] is False
    assert str(env["ws_id"]) in card()["mcp_verified_projects"]
    assert "error" in rpc("tools/call", name="teambrain_get_project_overview",
                          arguments={"workspace_id":999999}).json()
    assert str(env["ws_id"]) in card()["mcp_verified_projects"]


def test_mcp_public_metadata_and_transport_headers(db_setup, fake_geniffy, monkeypatch):
    monkeypatch.setenv("VERCEL", "1")
    env = _setup_project_and_agents(db_setup, fake_geniffy)
    agent = TestClient(app, headers={"Authorization": "Bearer " + env["gpt_key"]})
    metadata = agent.get("/.well-known/oauth-authorization-server", headers={"x-forwarded-host": "untrusted.example"})
    assert metadata.json()["issuer"] == "https://teambrain-phi.vercel.app"
    assert agent.get("/api/mcp", headers={"Accept": "text/event-stream"}).status_code == 405
    assert agent.post("/api/mcp", json={"method": "ping", "id": 1},
                      headers={"MCP-Protocol-Version": "invalid"}).status_code == 400


def test_01_connect_agents_integration_levels_and_launch(db_setup, fake_geniffy):
    env = _setup_project_and_agents(db_setup, fake_geniffy)
    owner = env["owner_client"]
    factory = env["factory"]

    # Initially agents have API keys but no MCP OAuth token => "connected"
    agents_before = {a["agent_id"]: a for a in owner.get("/api/agents/connected").json()["agents"]}
    assert agents_before["tb-gpt"]["integration_level"] == "connected"
    assert agents_before["tb-gpt"]["integration_label"] == "Connected"
    assert agents_before["tb-gpt"]["platform_info"]["supports_auto_context_injection"] is False
    assert agents_before["tb-gpt"]["platform_info"]["launch_url"] == "https://chatgpt.com/"
    assert agents_before["tb-claude"]["platform_info"]["launch_url"] == "https://claude.ai/new"
    assert agents_before["tb-antigravity"]["platform_info"]["launch_url"] is None

    # Simulate an active MCP OAuth token for ChatGPT bound to its current key hash
    db = factory()
    try:
        gpt = db.scalar(select(Agent).where(Agent.agent_id == "tb-gpt"))
        db.add(
            McpOAuthToken(
                token_hash=hash_token("tb_mcp_fake_token_gpt"),
                agent_id="tb-gpt",
                agent_key_hash=gpt.api_key_hash,
                client_id="chatgpt-client",
                scope="mcp:tools",
                expires_at=utcnow() + timedelta(hours=1),
            )
        )
        db.commit()
    finally:
        db.close()

    agents_after = {a["agent_id"]: a for a in owner.get("/api/agents/connected").json()["agents"]}
    assert agents_after["tb-gpt"]["integration_level"] == "mcp_connected"
    assert agents_after["tb-gpt"]["integration_label"] == "MCP connected"
    assert agents_after["tb-gpt"]["has_mcp_connection"] is True
    assert agents_after["tb-claude"]["integration_level"] == "connected"

    # Launching Project A in ChatGPT prepares concise context and records activity honestly
    launch = owner.post(
        f"/api/collaboration/workspaces/{env['ws_str']}/launch",
        json={"agent_id": "tb-gpt", "focus": "MCP OAuth"},
    )
    assert launch.status_code == 200, launch.text
    payload = launch.json()
    assert payload["launch"]["launch_mode"] == "mcp_connected_with_handoff"
    assert payload["launch"]["supports_auto_context_injection"] is False
    assert "TeamBrain Project" in payload["handoff"]["handoff_prompt"]
    assert "Verify MCP OAuth consent copy" in payload["handoff"]["handoff_prompt"]


def test_02_to_08_cross_agent_chatgpt_claude_antigravity_mcp(db_setup, semantic_geniffy):
    env = _setup_project_and_agents(db_setup, semantic_geniffy)
    anon = TestClient(app)
    ws_id = env["ws_id"]

    # Confirm all standardized MCP tool names are advertised
    info = anon.get("/api/mcp", headers={"Authorization": f"Bearer {env['gpt_key']}"})
    assert info.status_code == 200
    tool_names = {t["name"] for t in info.json()["tools"]}
    for expected in (
        "teambrain_save_memory",
        "teambrain_update_memory",
        "teambrain_search_memory",
        "teambrain_retrieve_context",
        "teambrain_record_progress",
        "teambrain_record_failed_fix",
        "teambrain_get_project_overview",
    ):
        assert expected in tool_names

    # TEST 2: Save an architectural decision through ChatGPT
    saved_gpt = _mcp_call(
        anon,
        env["gpt_key"],
        "teambrain_save_memory",
        {
            "project_id": ws_id,
            "title": "Authentication Strategy",
            "content": "We decided to use Supabase Google OAuth for humans and SHA-256 hashed API keys for AI agents.",
            "category": "architecture",
            "tags": ["auth", "security"],
            "importance": "high",
        },
        req_id=2,
    )
    assert saved_gpt["result"]["isError"] is False
    gpt_mem = saved_gpt["result"]["structuredContent"]["memory"]
    assert gpt_mem["source_attribution"] == "ChatGPT · TeamBrain GPT"
    assert gpt_mem["metadata"]["tags"] == ["auth", "security"]
    assert gpt_mem["metadata"]["importance"] == "high"

    # TEST 3 & 4: Search through Claude and verify content + ChatGPT source attribution
    search_claude = _mcp_call(
        anon,
        env["claude_key"],
        "teambrain_search_memory",
        {"workspace_id": ws_id, "query": "authentication OAuth strategy"},
        req_id=3,
    )
    results = search_claude["result"]["structuredContent"]["results"]
    assert len(results) >= 1
    assert any(
        "Supabase Google OAuth" in (r.get("content") or "")
        and r.get("source_attribution") == "ChatGPT · TeamBrain GPT"
        for r in results
    )

    # Also verify teambrain_retrieve_context returns attributed context
    ctx_claude = _mcp_call(
        anon,
        env["claude_key"],
        "teambrain_retrieve_context",
        {"project_id": ws_id, "question": "authentication decisions"},
        req_id=4,
    )
    assert "Supabase Google OAuth" in ctx_claude["result"]["structuredContent"]["context"]

    # TEST 5: Save additional info through Claude
    saved_claude = _mcp_call(
        anon,
        env["claude_key"],
        "teambrain_save_memory",
        {
            "workspace_id": ws_id,
            "title": "MCP Token Binding",
            "content": "MCP OAuth tokens must store agent_key_hash so rotating an agent key immediately invalidates tokens.",
            "category": "decision",
        },
        req_id=5,
    )
    claude_mem_id = saved_claude["result"]["structuredContent"]["memory"]["id"]

    # TEST 6: Retrieve Claude's memory through ChatGPT
    search_gpt = _mcp_call(
        anon,
        env["gpt_key"],
        "teambrain_search_memory",
        {"workspace_id": ws_id, "query": "agent_key_hash rotating"},
        req_id=6,
    )
    gpt_results = search_gpt["result"]["structuredContent"]["results"]
    assert any(
        "agent_key_hash" in (r.get("content") or "")
        and r.get("source_attribution") == "Claude · TeamBrain Claude"
        for r in gpt_results
    )

    # Update Claude's memory via teambrain_update_memory and verify history is preserved
    updated = _mcp_call(
        anon,
        env["claude_key"],
        "teambrain_update_memory",
        {
            "memory_id": claude_mem_id,
            "content": "MCP OAuth tokens store agent_key_hash and expire after 1 hour; rotating or revoking invalidates them immediately.",
        },
        req_id=61,
    )
    assert updated["result"]["structuredContent"]["status"] == "updated"
    assert len(updated["result"]["structuredContent"]["memory"]["history"]) == 1

    # TEST 7: Record development progress through Antigravity
    prog = _mcp_call(
        anon,
        env["ag_key"],
        "teambrain_record_progress",
        {
            "project_id": ws_id,
            "title": "Unified AI Workspace UI",
            "summary": "Added Open Project launcher modal and Continue Working With AI section.",
            "completed": ["Integration level badges", "Handoff context API"],
            "pending": ["End-to-end browser verification"],
            "status": "in_progress",
        },
        req_id=7,
    )
    assert prog["result"]["structuredContent"]["status"] == "recorded"
    assert prog["result"]["structuredContent"]["memory"]["source_attribution"] == "Antigravity · TeamBrain Antigravity"

    # TEST 8: ChatGPT retrieves Antigravity's progress via project overview
    overview = _mcp_call(
        anon,
        env["gpt_key"],
        "teambrain_get_project_overview",
        {"project_id": ws_id},
        req_id=8,
    )
    ov = overview["result"]["structuredContent"]
    assert "Unified AI Workspace UI" in ov["handoff_prompt"]
    assert any(
        m.get("source_attribution") == "Antigravity · TeamBrain Antigravity"
        for m in ov["progress_updates"]
    )


def test_09_unauthorized_isolation_and_private_memory(db_setup, fake_geniffy):
    env = _setup_project_and_agents(db_setup, fake_geniffy)
    anon = TestClient(app)
    ws_id = env["ws_id"]
    ws_str = env["ws_str"]

    # Outsider human cannot read handoff context or launch agents
    assert env["outsider_client"].get(f"/api/collaboration/workspaces/{ws_str}/handoff-context").status_code == 403
    assert env["outsider_client"].post(
        f"/api/collaboration/workspaces/{ws_str}/launch", json={"agent_id": "tb-gpt"}
    ).status_code == 403

    # Register an outsider agent not attached to Project A
    env["outsider_client"].post(
        "/api/agents/my",
        json={"agent_id": "outsider-bot", "name": "Outsider Bot", "platform": "custom", "workspace_ids": []},
    )
    out_key = env["outsider_client"].post("/api/agents/my/outsider-bot/rotate-api-key").json()["api_key"]
    mcp_res = _mcp_call(anon, out_key, "teambrain_get_project_overview", {"workspace_id": ws_id})
    assert "error" in mcp_res and mcp_res["error"]["code"] in (-32003, -32602)
    assert "not a member" in mcp_res["error"]["message"].lower()

    # Private memory saved by ChatGPT is excluded from Claude's handoff context
    _mcp_call(
        anon,
        env["gpt_key"],
        "teambrain_save_memory",
        {
            "workspace_id": ws_id,
            "title": "Owner Private Draft",
            "content": "TOP_SECRET_PRIVATE_NOTE_XYZ",
            "visibility": "private",
        },
    )
    claude_ov = _mcp_call(anon, env["claude_key"], "teambrain_get_project_overview", {"workspace_id": ws_id})
    assert "TOP_SECRET_PRIVATE_NOTE_XYZ" not in claude_ov["result"]["structuredContent"]["handoff_prompt"]


def test_10_duplicate_idempotency_and_concurrent_submissions(db_setup, semantic_geniffy):
    env = _setup_project_and_agents(db_setup, semantic_geniffy)
    anon = TestClient(app)
    ws_id = env["ws_id"]

    # Idempotency key returns identical result without duplicating
    first = _mcp_call(
        anon,
        env["gpt_key"],
        "teambrain_save_memory",
        {
            "workspace_id": ws_id,
            "title": "Retry Policy",
            "content": "HTTP client retries use exponential backoff with jitter capped at 30 seconds.",
            "idempotency_key": "idem-retry-001",
        },
    )
    second = _mcp_call(
        anon,
        env["gpt_key"],
        "teambrain_save_memory",
        {
            "workspace_id": ws_id,
            "title": "Retry Policy",
            "content": "HTTP client retries use exponential backoff with jitter capped at 30 seconds.",
            "idempotency_key": "idem-retry-001",
        },
    )
    assert first["result"]["structuredContent"]["memory"]["id"] == second["result"]["structuredContent"]["memory"]["id"]

    # Same key with different payload errors clearly
    conflict = _mcp_call(
        anon,
        env["gpt_key"],
        "teambrain_save_memory",
        {
            "workspace_id": ws_id,
            "title": "Different Policy",
            "content": "Completely different content with same idempotency key.",
            "idempotency_key": "idem-retry-001",
        },
    )
    assert "error" in conflict

    # Duplicate detection catches identical memory without allow_duplicate
    dup = _mcp_call(
        anon,
        env["claude_key"],
        "teambrain_save_memory",
        {
            "workspace_id": ws_id,
            "title": "Retry Policy",
            "content": "HTTP client retries use exponential backoff with jitter capped at 30 seconds.",
        },
    )
    assert dup["result"]["structuredContent"]["status"] == "duplicate"

    # Concurrent distinct submissions from ChatGPT and Claude both succeed
    outcomes: list[dict] = []
    lock = threading.Lock()

    def submit(key: str, title: str, content: str):
        local_client = TestClient(app)
        res = _mcp_call(
            local_client,
            key,
            "teambrain_save_memory",
            {"workspace_id": ws_id, "title": title, "content": content, "allow_duplicate": True},
        )
        with lock:
            outcomes.append(res)

    t1 = threading.Thread(target=submit, args=(env["gpt_key"], "Cache Layer", "Redis caches hot session lookups."))
    t2 = threading.Thread(target=submit, args=(env["claude_key"], "Rate Limiter", "Login failures rate-limited to 5/5m."))
    t1.start()
    t2.start()
    t1.join()
    t2.join()
    assert len(outcomes) == 2
    assert all(not o["result"]["isError"] for o in outcomes)


def test_11_geniffy_outage_recovery_and_sync_error_level(db_setup, fake_geniffy):
    env = _setup_project_and_agents(db_setup, fake_geniffy)
    anon = TestClient(app)
    ws_id = env["ws_id"]

    # Simulate Geniffy outage
    fake_geniffy.fail_save = True
    failed = _mcp_call(
        anon,
        env["gpt_key"],
        "teambrain_save_memory",
        {
            "workspace_id": ws_id,
            "title": "Outage Memory",
            "content": "Saved locally while Geniffy API is temporarily unreachable.",
        },
    )
    assert failed["result"]["structuredContent"]["status"] == "sync_failed"
    mem_id = failed["result"]["structuredContent"]["memory"]["id"]

    # Agent card honestly surfaces "Sync error"
    agents = {a["agent_id"]: a for a in env["owner_client"].get("/api/agents/connected").json()["agents"]}
    assert agents["tb-gpt"]["integration_level"] == "sync_error"
    assert agents["tb-gpt"]["sync_error_count"] >= 1

    # Recover Geniffy and retry sync
    fake_geniffy.fail_save = False
    retried = env["owner_client"].post(f"/api/memories/{mem_id}/retry-sync")
    assert retried.status_code == 200, retried.text
    assert retried.json()["sync_status"] == "synced"

    agents_recovered = {a["agent_id"]: a for a in env["owner_client"].get("/api/agents/connected").json()["agents"]}
    assert agents_recovered["tb-gpt"]["sync_error_count"] == 0
    assert agents_recovered["tb-gpt"]["integration_level"] == "connected"


def test_12_agent_auth_and_admin_login_preserved(db_setup, fake_geniffy):
    env = _setup_project_and_agents(db_setup, fake_geniffy)
    anon = TestClient(app)

    # Admin login works
    login = anon.post(
        "/api/admin/login",
        json={"username": TEST_ADMIN_USERNAME, "password": TEST_ADMIN_PASSWORD},
    )
    assert login.status_code == 200, login.text
    admin_tok = login.json()["access_token"]
    assert anon.get("/api/admin/me", headers={"Authorization": f"Bearer {admin_tok}"}).status_code == 200

    # Agent cannot spoof another agent_id
    spoof = anon.post(
        "/api/agent/context",
        headers={"Authorization": f"Bearer {env['gpt_key']}"},
        json={"agent_id": "tb-claude", "task": "try spoofing"},
    )
    assert spoof.status_code == 403

    # Revoking an agent key immediately returns 401 and switches card to "launch_only"
    assert env["owner_client"].post("/api/agents/my/tb-claude/revoke-api-key").status_code == 200
    assert anon.get("/api/agents/tb-claude", headers={"Authorization": f"Bearer {env['claude_key']}"}).status_code == 401
    agents = {a["agent_id"]: a for a in env["owner_client"].get("/api/agents/connected").json()["agents"]}
    assert agents["tb-claude"]["integration_level"] == "launch_only"
    assert agents["tb-claude"]["integration_label"] == "Launch only"
