"""Phase 2 MCP integration tests: AI Collaboration Bridge through TeamBrain MCP.

Covers all 19 required test cases for reciprocal ChatGPT/Claude communication
through the existing MCP server, including authentication, permissions,
handoffs, messages, memories, and regression tests.
"""

import base64
import hashlib
from urllib.parse import parse_qs, urlparse

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.models.agent import Agent
from app.models.human_user import HumanUser
from app.models.workspace import MembershipRole, Workspace, WorkspaceMembership
from app.security import generate_agent_api_key, hash_human_password, hash_token
from app.services import geniffy_service


class CollaborationFakeGeniffy:
    """Deterministic fake Geniffy for MCP collaboration tests."""

    def __init__(self):
        self.store = []
        self._next_id = 5000
        self.fail_save = False
        self.fail_search = False
        self.fail_context = False

    def save_memory(self, text, title=None, labels=None, external_id=None):
        if self.fail_save:
            raise RuntimeError("Geniffy outage (mocked)")
        self._next_id += 1
        source_id = f"collab-{self._next_id}"
        self.store.append(
            {
                "id": self._next_id,
                "text": text,
                "about": title,
                "kind": "detail",
                "source": {"id": source_id, "title": title, "labels": dict(labels or {})},
            }
        )
        return {"source_id": source_id, "status": "learned"}

    def _match(self, query, item):
        tokens = set(query.lower().split())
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
        self.store = [i for i in self.store if item_id != memory_id for item_id in [i["id"]]]
        return {"status": "deleted"}

    def get_memory(self, memory_id):
        for item in self.store:
            if item["id"] == memory_id:
                return item
        raise RuntimeError("404 not found")


@pytest.fixture()
def fake_geniffy_collab(monkeypatch):
    fake = CollaborationFakeGeniffy()
    monkeypatch.setattr(geniffy_service, "save_memory", fake.save_memory)
    monkeypatch.setattr(geniffy_service, "correct_memory", fake.correct_memory)
    monkeypatch.setattr(geniffy_service, "delete_memory", fake.delete_memory)
    monkeypatch.setattr(geniffy_service, "search_memories", fake.search_memories)
    monkeypatch.setattr(geniffy_service, "get_context", fake.get_context)
    monkeypatch.setattr(geniffy_service, "get_memory", fake.get_memory)
    return fake


def _setup_chatgpt_claude_workspace(db_setup):
    """Create ChatGPT and Claude agents, a human user, and a shared workspace."""
    factory = db_setup["factory"]
    s = factory()
    try:
        u1 = HumanUser(
            user_id="collab-u1", email="collab-u1@example.com", name="Collab User",
            password_hash=hash_human_password("pass123456"), active=True,
        )
        k_chatgpt = generate_agent_api_key()
        k_claude = generate_agent_api_key()
        k_viewer = generate_agent_api_key()
        a_chatgpt = Agent(
            agent_id="chatgpt-phase2", name="ChatGPT", type="ai", platform="openai",
            api_key_hash=hash_token(k_chatgpt), active=True,
        )
        a_claude = Agent(
            agent_id="claude-phase2", name="Claude", type="ai", platform="anthropic",
            api_key_hash=hash_token(k_claude), active=True,
        )
        a_viewer = Agent(
            agent_id="viewer-phase2", name="Viewer Agent", type="ai", platform="custom",
            api_key_hash=hash_token(k_viewer), active=True,
        )
        s.add_all([u1, a_chatgpt, a_claude, a_viewer])
        s.flush()

        ws = Workspace(workspace_id="wks-phase2-collab", name="Phase 2 Collaboration",
                       description="Shared workspace for ChatGPT and Claude", created_by="collab-u1")
        s.add(ws)
        s.flush()

        s.add_all([
            WorkspaceMembership(workspace_id=ws.id, human_user_id="collab-u1", role=MembershipRole.OWNER),
            WorkspaceMembership(workspace_id=ws.id, agent_id="chatgpt-phase2", role=MembershipRole.MEMBER),
            WorkspaceMembership(workspace_id=ws.id, agent_id="claude-phase2", role=MembershipRole.MEMBER),
            WorkspaceMembership(workspace_id=ws.id, agent_id="viewer-phase2", role=MembershipRole.VIEWER),
        ])
        s.commit()
        return {
            "ws_id": ws.id,
            "ws_workspace_id": ws.workspace_id,
            "k_chatgpt": k_chatgpt,
            "k_claude": k_claude,
            "k_viewer": k_viewer,
        }
    finally:
        s.close()


def _mcp_call(client, method, params=None, id_=1, headers=None):
    """Helper to make a JSON-RPC 2.0 MCP call."""
    payload = {"jsonrpc": "2.0", "id": id_, "method": method}
    if params is not None:
        payload["params"] = params
    return client.post("/api/mcp", json=payload, headers=headers or {})


class TestMCPInitializeAndToolsList:
    """Test cases 1-2: MCP initialize and tools/list."""

    def test_mcp_initialize_works(self, db_setup, fake_geniffy_collab):
        """Test case 1: MCP initialize works."""
        info = _setup_chatgpt_claude_workspace(db_setup)
        client = TestClient(app)
        h = {"Authorization": f"Bearer {info['k_chatgpt']}"}
        res = _mcp_call(client, "initialize", {}, id_=1, headers=h)
        assert res.status_code == 200
        body = res.json()
        assert body["jsonrpc"] == "2.0"
        assert body["id"] == 1
        assert body["result"]["protocolVersion"] == "2024-11-05"
        assert body["result"]["serverInfo"]["name"] == "teambrain-mcp"

    def test_mcp_tools_list_returns_all_tools(self, db_setup, fake_geniffy_collab):
        """Test case 2: tools/list returns all ten Phase 2 tools plus existing ones."""
        info = _setup_chatgpt_claude_workspace(db_setup)
        client = TestClient(app)
        h = {"Authorization": f"Bearer {info['k_chatgpt']}"}
        res = _mcp_call(client, "tools/list", {}, id_=2, headers=h)
        assert res.status_code == 200
        tool_names = [t["name"] for t in res.json()["result"]["tools"]]
        for expected in (
            "teambrain_list_projects",
            "teambrain_get_project_context",
            "teambrain_search_project_memories",
            "teambrain_read_project_messages",
            "teambrain_send_project_message",
            "teambrain_create_ai_handoff",
            "teambrain_get_pending_handoffs",
            "teambrain_complete_ai_handoff",
            "teambrain_save_project_memory",
            "teambrain_record_project_decision",
        ):
            assert expected in tool_names, f"Missing tool: {expected}"


class TestAgentAuthentication:
    """Test cases 3-4: Independent ChatGPT and Claude authentication."""

    def test_chatgpt_authenticates_independently(self, db_setup, fake_geniffy_collab):
        """Test case 3: ChatGPT can authenticate independently via its own API key."""
        info = _setup_chatgpt_claude_workspace(db_setup)
        client = TestClient(app)
        h = {"Authorization": f"Bearer {info['k_chatgpt']}"}
        res = _mcp_call(client, "initialize", {}, id_=3, headers=h)
        assert res.status_code == 200

    def test_claude_authenticates_independently(self, db_setup, fake_geniffy_collab):
        """Test case 4: Claude can authenticate independently via its own API key."""
        info = _setup_chatgpt_claude_workspace(db_setup)
        client = TestClient(app)
        h = {"Authorization": f"Bearer {info['k_claude']}"}
        res = _mcp_call(client, "initialize", {}, id_=4, headers=h)
        assert res.status_code == 200


class TestReciprocalCommunication:
    """Test cases 5-8: Reciprocal message exchange between ChatGPT and Claude."""

    def test_chatgpt_sends_message(self, db_setup, fake_geniffy_collab):
        """Test case 5: ChatGPT sends a message via MCP."""
        info = _setup_chatgpt_claude_workspace(db_setup)
        client = TestClient(app)
        h_chatgpt = {"Authorization": f"Bearer {info['k_chatgpt']}"}

        res = _mcp_call(
            client,
            "tools/call",
            {
                "name": "teambrain_send_project_message",
                "arguments": {
                    "workspace_id": info["ws_id"],
                    "content": "Claude, please review the latest architecture changes.",
                    "message_type": "review_request",
                    "recipient_agent_id": "claude-phase2",
                },
            },
            id_=5,
            headers=h_chatgpt,
        )
        assert res.status_code == 200, res.text
        struct = res.json()["result"]["structuredContent"]
        assert struct["author"]["agent_id"] == "chatgpt-phase2"
        assert struct["content"] == "Claude, please review the latest architecture changes."
        assert struct["recipient"]["agent_id"] == "claude-phase2"
        assert struct["message_type"] == "review_request"
        message_id = struct["id"]
        return message_id

    def test_claude_reads_chatgpt_message(self, db_setup, fake_geniffy_collab):
        """Test case 6: Claude reads ChatGPT's message via MCP."""
        info = _setup_chatgpt_claude_workspace(db_setup)
        client = TestClient(app)
        h_chatgpt = {"Authorization": f"Bearer {info['k_chatgpt']}"}
        h_claude = {"Authorization": f"Bearer {info['k_claude']}"}

        # ChatGPT sends a message first
        send_res = _mcp_call(
            client,
            "tools/call",
            {
                "name": "teambrain_send_project_message",
                "arguments": {
                    "workspace_id": info["ws_id"],
                    "content": "Claude, please review the latest architecture changes.",
                    "message_type": "review_request",
                    "recipient_agent_id": "claude-phase2",
                },
            },
            id_=5,
            headers=h_chatgpt,
        )
        message_id = send_res.json()["result"]["structuredContent"]["id"]

        # Claude reads the message
        read_res = _mcp_call(
            client,
            "tools/call",
            {
                "name": "teambrain_read_project_messages",
                "arguments": {
                    "workspace_id": info["ws_id"],
                    "recipient_agent_id": "claude-phase2",
                },
            },
            id_=6,
            headers=h_claude,
        )
        assert read_res.status_code == 200, read_res.text
        struct = read_res.json()["result"]["structuredContent"]
        assert struct["total"] >= 1
        found = any(m["id"] == message_id for m in struct["messages"])
        assert found, f"Message {message_id} not found in Claude's message list"

    def test_claude_replies_to_chatgpt(self, db_setup, fake_geniffy_collab):
        """Test case 7: Claude replies to ChatGPT via MCP."""
        info = _setup_chatgpt_claude_workspace(db_setup)
        client = TestClient(app)
        h_claude = {"Authorization": f"Bearer {info['k_claude']}"}

        res = _mcp_call(
            client,
            "tools/call",
            {
                "name": "teambrain_send_project_message",
                "arguments": {
                    "workspace_id": info["ws_id"],
                    "content": "Review complete. Architecture looks sound, with one minor suggestion.",
                    "message_type": "review_response",
                    "recipient_agent_id": "chatgpt-phase2",
                },
            },
            id_=7,
            headers=h_claude,
        )
        assert res.status_code == 200, res.text
        struct = res.json()["result"]["structuredContent"]
        assert struct["author"]["agent_id"] == "claude-phase2"
        assert struct["recipient"]["agent_id"] == "chatgpt-phase2"
        assert struct["message_type"] == "review_response"

    def test_chatgpt_reads_claude_reply(self, db_setup, fake_geniffy_collab):
        """Test case 8: ChatGPT reads Claude's reply via MCP."""
        info = _setup_chatgpt_claude_workspace(db_setup)
        client = TestClient(app)
        h_claude = {"Authorization": f"Bearer {info['k_claude']}"}
        h_chatgpt = {"Authorization": f"Bearer {info['k_chatgpt']}"}

        # Claude sends a reply first
        send_res = _mcp_call(
            client,
            "tools/call",
            {
                "name": "teambrain_send_project_message",
                "arguments": {
                    "workspace_id": info["ws_id"],
                    "content": "Review complete. Architecture looks sound.",
                    "message_type": "review_response",
                    "recipient_agent_id": "chatgpt-phase2",
                },
            },
            id_=7,
            headers=h_claude,
        )
        message_id = send_res.json()["result"]["structuredContent"]["id"]

        # ChatGPT reads the reply
        read_res = _mcp_call(
            client,
            "tools/call",
            {
                "name": "teambrain_read_project_messages",
                "arguments": {
                    "workspace_id": info["ws_id"],
                    "recipient_agent_id": "chatgpt-phase2",
                },
            },
            id_=8,
            headers=h_chatgpt,
        )
        assert read_res.status_code == 200, read_res.text
        struct = read_res.json()["result"]["structuredContent"]
        assert struct["total"] >= 1
        found = any(m["id"] == message_id for m in struct["messages"])
        assert found, f"Message {message_id} not found in ChatGPT's message list"


class TestHandoffs:
    """Test cases 9-10: AI task handoffs between ChatGPT and Claude."""

    def test_chatgpt_creates_handoff_for_claude(self, db_setup, fake_geniffy_collab):
        """Test case 9: ChatGPT creates a handoff for Claude via MCP."""
        info = _setup_chatgpt_claude_workspace(db_setup)
        client = TestClient(app)
        h_chatgpt = {"Authorization": f"Bearer {info['k_chatgpt']}"}

        res = _mcp_call(
            client,
            "tools/call",
            {
                "name": "teambrain_create_ai_handoff",
                "arguments": {
                    "workspace_id": info["ws_id"],
                    "to_agent_id": "claude-phase2",
                    "title": "Implement caching layer",
                    "description": "Add Redis caching to the API response layer.",
                },
            },
            id_=9,
            headers=h_chatgpt,
        )
        assert res.status_code == 200, res.text
        struct = res.json()["result"]["structuredContent"]
        assert struct["from_agent_id"] == "chatgpt-phase2"
        assert struct["to_agent_id"] == "claude-phase2"
        assert struct["title"] == "Implement caching layer"
        assert struct["status"] == "pending"
        handoff_id = struct["id"]
        return handoff_id

    def test_claude_accepts_and_completes_handoff(self, db_setup, fake_geniffy_collab):
        """Test case 10: Claude accepts and completes the handoff via MCP."""
        info = _setup_chatgpt_claude_workspace(db_setup)
        client = TestClient(app)
        h_chatgpt = {"Authorization": f"Bearer {info['k_chatgpt']}"}
        h_claude = {"Authorization": f"Bearer {info['k_claude']}"}

        # ChatGPT creates a handoff first
        create_res = _mcp_call(
            client,
            "tools/call",
            {
                "name": "teambrain_create_ai_handoff",
                "arguments": {
                    "workspace_id": info["ws_id"],
                    "to_agent_id": "claude-phase2",
                    "title": "Implement caching layer",
                    "description": "Add Redis caching to the API response layer.",
                },
            },
            id_=9,
            headers=h_chatgpt,
        )
        handoff_id = create_res.json()["result"]["structuredContent"]["id"]

        # Claude lists pending handoffs
        list_res = _mcp_call(
            client,
            "tools/call",
            {"name": "teambrain_get_pending_handoffs", "arguments": {}},
            id_=10,
            headers=h_claude,
        )
        assert list_res.status_code == 200, list_res.text
        handoffs = list_res.json()["result"]["structuredContent"]
        assert any(h["id"] == handoff_id for h in handoffs), f"Handoff {handoff_id} not found"

        # Claude accepts the handoff
        accept_res = _mcp_call(
            client,
            "tools/call",
            {
                "name": "teambrain_complete_ai_handoff",
                "arguments": {
                    "handoff_id": handoff_id,
                    "status": "accepted",
                },
            },
            id_=11,
            headers=h_claude,
        )
        assert accept_res.status_code == 200, accept_res.text
        assert accept_res.json()["result"]["structuredContent"]["status"] == "accepted"

        # Claude starts the handoff
        start_res = _mcp_call(
            client,
            "tools/call",
            {
                "name": "teambrain_complete_ai_handoff",
                "arguments": {
                    "handoff_id": handoff_id,
                    "status": "in_progress",
                },
            },
            id_=12,
            headers=h_claude,
        )
        assert start_res.status_code == 200, start_res.text
        assert start_res.json()["result"]["structuredContent"]["status"] == "in_progress"

        # Claude completes the handoff
        complete_res = _mcp_call(
            client,
            "tools/call",
            {
                "name": "teambrain_complete_ai_handoff",
                "arguments": {
                    "handoff_id": handoff_id,
                    "status": "completed",
                    "notes": "Caching layer implemented successfully.",
                },
            },
            id_=13,
            headers=h_claude,
        )
        assert complete_res.status_code == 200, complete_res.text
        struct = complete_res.json()["result"]["structuredContent"]
        assert struct["status"] == "completed"
        assert struct["notes"] == "Caching layer implemented successfully."


class TestSharedMemories:
    """Test case 11: Both agents retrieve the same authorized project memories."""

    def test_both_agents_retrieve_same_memories(self, db_setup, fake_geniffy_collab):
        """Test case 11: ChatGPT and Claude retrieve the same authorized project memories."""
        info = _setup_chatgpt_claude_workspace(db_setup)
        client = TestClient(app)
        h_chatgpt = {"Authorization": f"Bearer {info['k_chatgpt']}"}
        h_claude = {"Authorization": f"Bearer {info['k_claude']}"}

        # Both agents save a shared memory
        save_res = _mcp_call(
            client,
            "tools/call",
            {
                "name": "teambrain_save_project_memory",
                "arguments": {
                    "workspace_id": info["ws_id"],
                    "content": "Shared architecture decision: use Redis for caching.",
                    "title": "Caching Decision",
                    "category": "decision",
                    "visibility": "shared",
                },
            },
            id_=11,
            headers=h_chatgpt,
        )
        assert save_res.status_code == 200, save_res.text

        # ChatGPT searches for memories
        cg_search = _mcp_call(
            client,
            "tools/call",
            {
                "name": "teambrain_search_project_memories",
                "arguments": {
                    "query": "Redis caching",
                    "workspace_id": info["ws_id"],
                },
            },
            id_=12,
            headers=h_chatgpt,
        )
        assert cg_search.status_code == 200, cg_search.text
        cg_results = cg_search.json()["result"]["structuredContent"]["results"]

        # Claude searches for the same memories
        claude_search = _mcp_call(
            client,
            "tools/call",
            {
                "name": "teambrain_search_project_memories",
                "arguments": {
                    "query": "Redis caching",
                    "workspace_id": info["ws_id"],
                },
            },
            id_=13,
            headers=h_claude,
        )
        assert claude_search.status_code == 200, claude_search.text
        claude_results = claude_search.json()["result"]["structuredContent"]["results"]

        # Both agents should see the same results
        assert len(cg_results) >= 1
        assert len(claude_results) >= 1
        cg_ids = {r.get("id") or r.get("db_id") for r in cg_results}
        claude_ids = {r.get("id") or r.get("db_id") for r in claude_results}
        assert cg_ids == claude_ids, f"Results differ: ChatGPT={cg_ids}, Claude={claude_ids}"


class TestSecurityAndPermissions:
    """Test cases 12-16: Security, permissions, and impersonation prevention."""

    def test_unauthorized_workspace_access_returns_403(self, db_setup, fake_geniffy_collab):
        """Test case 12: Unauthorized workspace access returns 403."""
        info = _setup_chatgpt_claude_workspace(db_setup)
        client = TestClient(app)
        h_chatgpt = {"Authorization": f"Bearer {info['k_chatgpt']}"}

        # ChatGPT tries to access a workspace it's not a member of
        res = _mcp_call(
            client,
            "tools/call",
            {
                "name": "teambrain_get_project_context",
                "arguments": {"workspace_id": 99999},
            },
            id_=12,
            headers=h_chatgpt,
        )
        assert res.status_code == 200  # JSON-RPC wraps errors
        body = res.json()
        assert "error" in body, f"Expected JSON-RPC error, got: {body}"

    def test_invalid_credentials_return_401(self, db_setup, fake_geniffy_collab):
        """Test case 13: Invalid credentials return 401."""
        info = _setup_chatgpt_claude_workspace(db_setup)
        client = TestClient(app)
        h_bad = {"Authorization": "Bearer invalid-token-12345"}

        res = _mcp_call(
            client,
            "tools/call",
            {
                "name": "teambrain_list_projects",
                "arguments": {},
            },
            id_=13,
            headers=h_bad,
        )
        assert res.status_code == 401

    def test_agent_impersonation_is_rejected(self, db_setup, fake_geniffy_collab):
        """Test case 14: Agent impersonation is rejected via effective_agent_id().

        The service layer always uses the authenticated Principal's agent_id,
        never a client-supplied sender identity. ChatGPT cannot send as Claude.
        """
        info = _setup_chatgpt_claude_workspace(db_setup)
        client = TestClient(app)
        h_chatgpt = {"Authorization": f"Bearer {info['k_chatgpt']}"}

        # ChatGPT tries to send a message claiming to be Claude via agent_id arg
        res = _mcp_call(
            client,
            "tools/call",
            {
                "name": "teambrain_send_project_message",
                "arguments": {
                    "workspace_id": info["ws_id"],
                    "content": "Impersonation attempt",
                    "agent_id": "claude-phase2",  # ChatGPT pretending to be Claude
                },
            },
            id_=14,
            headers=h_chatgpt,
        )
        assert res.status_code == 200
        struct = res.json()["result"]["structuredContent"]
        # Message was sent, but as ChatGPT (authenticated principal), NOT as Claude
        assert struct["author"]["agent_id"] == "chatgpt-phase2", \
            f"Impersonation not prevented: message sent as {struct['author']['agent_id']}"

    def test_viewer_cannot_call_write_tools(self, db_setup, fake_geniffy_collab):
        """Test case 15: Viewer cannot call write tools."""
        info = _setup_chatgpt_claude_workspace(db_setup)
        client = TestClient(app)
        h_viewer = {"Authorization": f"Bearer {info['k_viewer']}"}

        # Viewer tries to send a message (write operation)
        res = _mcp_call(
            client,
            "tools/call",
            {
                "name": "teambrain_send_project_message",
                "arguments": {
                    "workspace_id": info["ws_id"],
                    "content": "Viewer trying to write",
                },
            },
            id_=15,
            headers=h_viewer,
        )
        assert res.status_code == 200  # JSON-RPC wraps errors
        body = res.json()
        assert "error" in body, f"Expected JSON-RPC error for viewer write, got: {body}"

    def test_ai_cannot_approve_human_decision(self, db_setup, fake_geniffy_collab):
        """Test case 16: AI agents cannot record decisions (requires human principal)."""
        info = _setup_chatgpt_claude_workspace(db_setup)
        client = TestClient(app)
        h_chatgpt = {"Authorization": f"Bearer {info['k_chatgpt']}"}

        # ChatGPT tries to record a decision (requires human authentication)
        res = _mcp_call(
            client,
            "tools/call",
            {
                "name": "teambrain_record_project_decision",
                "arguments": {
                    "workspace_id": info["ws_id"],
                    "title": "AI decision attempt",
                    "content": "AI tries to approve a decision",
                },
            },
            id_=16,
            headers=h_chatgpt,
        )
        assert res.status_code == 200  # JSON-RPC wraps errors
        body = res.json()
        assert "error" in body, f"Expected JSON-RPC error for AI decision, got: {body}"


class TestRegressionExistingTools:
    """Test cases 17-19: Existing Geniffy, MCP OAuth, and REST endpoints continue working."""

    def test_existing_geniffy_tools_still_work(self, db_setup, fake_geniffy_collab):
        """Test case 17: Existing Geniffy tools continue working."""
        info = _setup_chatgpt_claude_workspace(db_setup)
        client = TestClient(app)
        h_chatgpt = {"Authorization": f"Bearer {info['k_chatgpt']}"}

        # Save knowledge via existing MCP tool
        save_res = _mcp_call(
            client,
            "tools/call",
            {
                "name": "teambrain_save_knowledge",
                "arguments": {
                    "content": "Existing Geniffy tool still works",
                    "title": "Regression Test",
                    "workspace_id": info["ws_id"],
                },
            },
            id_=17,
            headers=h_chatgpt,
        )
        assert save_res.status_code == 200, save_res.text
        assert save_res.json()["result"]["structuredContent"]["status"] in ("saved", "sync_failed")

        # Search memory via existing MCP tool
        search_res = _mcp_call(
            client,
            "tools/call",
            {
                "name": "teambrain_search_memory",
                "arguments": {
                    "query": "Regression Test",
                    "workspace_id": info["ws_id"],
                },
            },
            id_=18,
            headers=h_chatgpt,
        )
        assert search_res.status_code == 200, search_res.text

    def test_existing_mcp_oauth_continues_working(self, db_setup, fake_geniffy_collab, monkeypatch):
        """Test case 18: Existing MCP OAuth functionality continues working."""
        import hashlib as _hashlib
        from urllib.parse import parse_qs, urlparse as _urlparse

        monkeypatch.setenv("TEAMBRAIN_ALLOW_UNAUTHENTICATED_DEV", "0")
        info = _setup_chatgpt_claude_workspace(db_setup)
        client = TestClient(app)

        # Protected resource metadata
        prm = client.get(
            "/.well-known/oauth-protected-resource",
            headers={"Host": "testserver"},
        ).json()
        assert prm["resource"] == "http://testserver/api/mcp"

        # Authorization server metadata
        asm = client.get(
            "/.well-known/oauth-authorization-server",
            headers={"Host": "testserver"},
        ).json()
        assert asm["authorization_endpoint"] == "http://testserver/api/mcp/oauth/authorize"
        assert asm["token_endpoint"] == "http://testserver/api/mcp/oauth/token"

        # Dynamic client registration
        reg = client.post(
            "/api/mcp/oauth/register",
            json={
                "client_name": "Phase 2 Test Client",
                "redirect_uris": ["https://example.com/cb"],
                "token_endpoint_auth_method": "none",
            },
        )
        assert reg.status_code == 201
        client_id = reg.json()["client_id"]

        # PKCE authorization code flow
        verifier = "dBjftJeZ4CVP-mB92K27uhbUJU1p1r_wW1gFWFOEjXk"
        challenge = base64.urlsafe_b64encode(_hashlib.sha256(verifier.encode("ascii")).digest()).rstrip(b"=").decode("ascii")

        auth_resp = client.post(
            "/api/mcp/oauth/authorize",
            data={
                "api_key": info["k_chatgpt"],
                "client_id": client_id,
                "redirect_uri": "https://example.com/cb",
                "state": "st-phase2",
                "code_challenge": challenge,
                "code_challenge_method": "S256",
                "scope": "mcp:tools",
            },
            follow_redirects=False,
        )
        assert auth_resp.status_code == 302
        code = parse_qs(_urlparse(auth_resp.headers["location"]).query)["code"][0]

        # Token exchange
        tok = client.post(
            "/api/mcp/oauth/token",
            data={
                "grant_type": "authorization_code",
                "code": code,
                "redirect_uri": "https://example.com/cb",
                "client_id": client_id,
                "code_verifier": verifier,
            },
        )
        assert tok.status_code == 200, tok.text
        mcp_token = tok.json()["access_token"]

        # MCP token authenticates tools/call
        save_res = _mcp_call(
            client,
            "tools/call",
            {
                "name": "teambrain_save_knowledge",
                "arguments": {
                    "content": "Saved via OAuth MCP token",
                    "title": "OAuth Regression",
                    "workspace_id": info["ws_id"],
                },
            },
            id_=19,
            headers={"Authorization": f"Bearer {mcp_token}"},
        )
        assert save_res.status_code == 200, save_res.text

    def test_existing_collaboration_rest_endpoints_still_work(self, db_setup, fake_geniffy_collab):
        """Test case 19: Existing collaboration REST endpoints continue working."""
        info = _setup_chatgpt_claude_workspace(db_setup)
        client = TestClient(app)
        h_chatgpt = {"Authorization": f"Bearer {info['k_chatgpt']}"}

        # List projects via REST
        res = client.get("/api/collaboration/projects", headers=h_chatgpt)
        assert res.status_code == 200, res.text
        projects = res.json()
        assert any(p["workspace_id"] == info["ws_workspace_id"] for p in projects)

        # Get project context via REST
        res = client.get(
            f"/api/collaboration/workspaces/{info['ws_workspace_id']}/context",
            headers=h_chatgpt,
        )
        assert res.status_code == 200, res.text
        ctx = res.json()
        assert ctx["workspace"]["workspace_id"] == info["ws_workspace_id"]
