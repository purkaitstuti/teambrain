"""Tests for AI orchestration (Phase 5 - autonomous AI-to-AI collaboration).

Exercises provider adapters and the orchestration service lifecycle through the
API with mocked provider implementations (no real billable API calls).
"""

import asyncio

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.models.agent import Agent
from app.models.human_user import HumanUser
from app.models.workspace import Workspace, WorkspaceMembership, MembershipRole
from app.security import generate_agent_api_key, hash_token, hash_human_password
from app.services.ai_providers import ProviderRegistry
from app.services.ai_providers.base import AIProvider, AIProviderError, ProviderConfig, ProviderResult


# ---------------------------------------------------------------------------
# Fixtures & helpers
# ---------------------------------------------------------------------------

class FakeProvider(AIProvider):
    """Deterministic provider stub for orchestration tests (no real calls)."""

    def __init__(self, name="openai", text="fake response", usage=None, fail=False, error=None):
        super().__init__(ProviderConfig(provider=name, api_key="test-key", model="fake-model"))
        self._name = name
        self._text = text
        self._usage = usage or {"prompt_tokens": 10, "completion_tokens": 20, "total_tokens": 30}
        self._fail = fail
        self._error = error or AIProviderError("provider failure")
        self.invoke_calls = 0

    @property
    def name(self):
        return self._name

    @property
    def capabilities(self):
        return {"chat"}

    async def invoke(self, messages, *, system_prompt=None, temperature=None, max_output_tokens=None):
        self.invoke_calls += 1
        if self._fail:
            raise self._error
        return ProviderResult(
            provider=self._name,
            model=self.config.model,
            text=self._text,
            finish_reason="stop",
            usage=self._usage,
        )


def _install_fake_provider(monkeypatch, fake):
    """Replace the provider registry seen by the orchestration service."""
    registry = ProviderRegistry()
    registry.register(fake.name, fake)
    # The service imported get_registry at module load; patch that binding.
    monkeypatch.setattr("app.services.orchestration_service.get_registry", lambda: registry)
    return registry


def _install_empty_registry(monkeypatch):
    """Registry with no providers configured."""
    monkeypatch.setattr("app.services.orchestration_service.get_registry", lambda: ProviderRegistry())


@pytest.fixture
def test_user(db_setup):
    factory = db_setup["factory"]
    session = factory()
    try:
        user = HumanUser(
            user_id="test-user-orch",
            email="orchuser@example.com",
            name="Orchestration User",
            password_hash=hash_human_password("securepassword123"),
            active=True,
        )
        session.add(user)
        session.commit()
        session.refresh(user)
        return user
    finally:
        session.close()


@pytest.fixture
def test_agent(db_setup):
    api_key = generate_agent_api_key()
    factory = db_setup["factory"]
    session = factory()
    try:
        agent = Agent(
            agent_id="test-agent-orch",
            name="Orch Agent",
            type="ai",
            api_key_hash=hash_token(api_key),
            active=True,
        )
        session.add(agent)
        session.commit()
        session.refresh(agent)
        return agent, api_key
    finally:
        session.close()


@pytest.fixture
def auth_headers_user(test_user):
    client = TestClient(app)
    response = client.post(
        "/api/auth/login",
        json={"email": "orchuser@example.com", "password": "securepassword123"},
    )
    token = response.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def auth_headers_agent(test_agent):
    _, api_key = test_agent
    return {"Authorization": f"Bearer {api_key}"}


def _create_workspace(db_setup, user_id, name="Orch Workspace", description=""):
    factory = db_setup["factory"]
    session = factory()
    try:
        ws = Workspace(
            workspace_id=f"ws_orch_{name}",
            name=name,
            description=description,
            created_by=user_id,
        )
        session.add(ws)
        session.flush()
        session.add(WorkspaceMembership(workspace_id=ws.id, human_user_id=user_id, role=MembershipRole.OWNER))
        session.commit()
        session.refresh(ws)
        return ws
    finally:
        session.close()


def _add_agent_member(db_setup, workspace_id, agent_id, role=MembershipRole.ADMIN):
    factory = db_setup["factory"]
    session = factory()
    try:
        session.add(WorkspaceMembership(workspace_id=workspace_id, agent_id=agent_id, role=role))
        session.commit()
    finally:
        session.close()


def _create_agent(db_setup, agent_id, name):
    """Create an agent directly in the DB (no API key needed for orchestration)."""
    factory = db_setup["factory"]
    session = factory()
    try:
        agent = Agent(agent_id=agent_id, name=name, type="ai", active=True)
        session.add(agent)
        session.commit()
        session.refresh(agent)
        return agent
    finally:
        session.close()


def _human_client():
    return TestClient(app)


@pytest.fixture(autouse=True)
def _enable_orchestration(monkeypatch):
    """Orchestration is optional and default-off; these tests opt in explicitly."""
    monkeypatch.setenv("AI_ORCHESTRATION_ENABLED", "true")


# ---------------------------------------------------------------------------
# Provider adapter tests (mocked httpx)
# ---------------------------------------------------------------------------

def test_openai_provider_builds_request(monkeypatch):
    """OpenAI adapter sends correct URL, auth header, and parses usage."""
    captured = {}

    async def fake_post(self, url, **kwargs):
        captured["url"] = url
        captured["headers"] = kwargs.get("headers")
        captured["json"] = kwargs.get("json")

        class _Resp:
            status_code = 200

            def json(self):
                return {
                    "choices": [{"message": {"content": "hello"}, "finish_reason": "stop"}],
                    "usage": {"prompt_tokens": 5, "completion_tokens": 7, "total_tokens": 12},
                }

            def raise_for_status(self):
                return None

        return _Resp()

    from app.services.ai_providers import openai_provider as mod

    async def fake_post_wrapper(self, url, **kwargs):
        return await fake_post(self, url, **kwargs)

    monkeypatch.setattr(mod.httpx.AsyncClient, "post", fake_post_wrapper)

    provider = mod.OpenAIProvider(ProviderConfig(provider="openai", api_key="sk-test", model="gpt-4o-mini"))
    result = asyncio.run(provider.invoke([{"role": "user", "content": "hi"}]))
    assert result.text == "hello"
    assert result.finish_reason == "stop"
    assert result.usage["total_tokens"] == 12
    assert captured["headers"]["Authorization"] == "Bearer sk-test"
    assert captured["url"].endswith("/chat/completions")


def test_anthropic_provider_builds_request(monkeypatch):
    """Anthropic adapter sends correct URL, auth headers, and parses text blocks."""
    captured = {}

    async def fake_post(self, url, **kwargs):
        captured["url"] = url
        captured["headers"] = kwargs.get("headers")
        captured["json"] = kwargs.get("json")

        class _Resp:
            status_code = 200

            def json(self):
                return {
                    "content": [{"type": "text", "text": "anthropic response"}],
                    "stop_reason": "end_turn",
                    "usage": {"input_tokens": 3, "output_tokens": 4},
                }

            def raise_for_status(self):
                return None

        return _Resp()

    from app.services.ai_providers import anthropic_provider as mod

    async def fake_post_wrapper(self, url, **kwargs):
        return await fake_post(self, url, **kwargs)

    monkeypatch.setattr(mod.httpx.AsyncClient, "post", fake_post_wrapper)

    provider = mod.AnthropicProvider(ProviderConfig(provider="anthropic", api_key="ant-test", model="claude-test"))
    result = asyncio.run(provider.invoke([{"role": "user", "content": "hi"}]))
    assert result.text == "anthropic response"
    assert result.finish_reason == "end_turn"
    assert result.usage["prompt_tokens"] == 3
    assert result.usage["completion_tokens"] == 4
    assert result.usage["total_tokens"] == 7
    assert captured["headers"]["x-api-key"] == "ant-test"
    assert captured["url"].endswith("/messages")
    assert captured["json"]["max_tokens"] == 1024


def test_openai_provider_missing_api_key_raises():
    provider = mod_openai_with_empty_key()
    with pytest.raises(AIProviderError):
        asyncio.run(provider.invoke([{"role": "user", "content": "hi"}]))


def mod_openai_with_empty_key():
    from app.services.ai_providers.openai_provider import OpenAIProvider
    return OpenAIProvider(ProviderConfig(provider="openai", api_key="", model="x"))


# ---------------------------------------------------------------------------
# Orchestration lifecycle tests (via API, mocked providers)
# ---------------------------------------------------------------------------

class TestOrchestrationDefaultOff:
    def test_orchestration_disabled_by_default(self, db_setup, client, auth_headers_user, test_user, monkeypatch):
        """Optional orchestration must be OFF unless explicitly enabled."""
        monkeypatch.delenv("AI_ORCHESTRATION_ENABLED", raising=False)
        ws = _create_workspace(db_setup, test_user.user_id)
        resp = client.post(
            "/api/orchestration/runs",
            json={"workspace_id": ws.id, "title": "Should Be Disabled"},
            headers=auth_headers_user,
        )
        assert resp.status_code == 503
        assert "AI_ORCHESTRATION_ENABLED" in resp.json()["detail"]

    def test_mcp_collaboration_needs_no_provider_keys(
        self, db_setup, client, test_user, monkeypatch, fake_geniffy
    ):
        """Normal MCP collaboration must work with no OpenAI/Anthropic keys."""
        monkeypatch.delenv("AI_ORCHESTRATION_ENABLED", raising=False)
        monkeypatch.delenv("OPENAI_API_KEY", raising=False)
        monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)

        from app.models.workspace import Workspace, WorkspaceMembership, MembershipRole
        from app.security import generate_agent_api_key, hash_token

        factory = db_setup["factory"]
        session = factory()
        try:
            ws = Workspace(
                workspace_id="ws_mcp_nokey",
                name="MCP No Key",
                description="",
                created_by=test_user.user_id,
            )
            session.add(ws)
            session.flush()
            session.add(
                WorkspaceMembership(
                    workspace_id=ws.id, human_user_id=test_user.user_id, role=MembershipRole.OWNER
                )
            )
            api_key = generate_agent_api_key()
            session.add(
                Agent(
                    agent_id="agent-mcp-nokey",
                    name="MCP No Key Agent",
                    type="ai",
                    api_key_hash=hash_token(api_key),
                    active=True,
                )
            )
            session.add(
                WorkspaceMembership(
                    workspace_id=ws.id, agent_id="agent-mcp-nokey", role=MembershipRole.ADMIN
                )
            )
            session.commit()
            ws_id = ws.id
        finally:
            session.close()

        # MCP tool call using only the agent API key — no provider credentials.
        # MCP initialize handshake, then a tool call using only the agent API key.
        init = client.post(
            "/api/mcp",
            json={"jsonrpc": "2.0", "id": 0, "method": "initialize", "params": {}},
            headers={"Authorization": f"Bearer {api_key}"},
        )
        assert init.status_code == 200, init.text

        r = client.post(
            "/api/mcp",
            json={
                "jsonrpc": "2.0",
                "id": 1,
                "method": "tools/call",
                "params": {
                    "name": "teambrain_save_knowledge",
                    "arguments": {
                        "title": "No Provider Key Needed",
                        "content": "MCP collaboration works without provider API keys.",
                        "workspace_id": ws_id,
                    },
                },
            },
            headers={"Authorization": f"Bearer {api_key}"},
        )
        assert r.status_code == 200, r.text
        assert "result" in r.json(), r.text
        assert r.json()["result"]["structuredContent"]["status"] == "saved"
    def test_start_run_and_get(self, db_setup, client, auth_headers_user, test_user):
        ws = _create_workspace(db_setup, test_user.user_id)

        response = client.post(
            "/api/orchestration/runs",
            json={"workspace_id": ws.id, "title": "Test Run", "description": "desc"},
            headers=auth_headers_user,
        )
        assert response.status_code == 201, response.text
        run = response.json()
        assert run["title"] == "Test Run"
        assert run["stage"] == "planning"
        assert run["status"] == "pending"

        get_resp = client.get(f"/api/orchestration/runs/{run['run_id']}", headers=auth_headers_user)
        assert get_resp.status_code == 200
        assert get_resp.json()["run_id"] == run["run_id"]

    def test_start_run_requires_membership(self, db_setup, auth_headers_agent, test_agent, test_user):
        agent, _ = test_agent
        ws = _create_workspace(db_setup, test_user.user_id)  # agent NOT a member
        c = TestClient(app, headers=auth_headers_agent)
        resp = c.post(
            "/api/orchestration/runs",
            json={"workspace_id": ws.id, "title": "Denied Run"},
        )
        assert resp.status_code in (403, 404)

    def test_assign_and_invoke_task(self, db_setup, client, auth_headers_user, test_user, monkeypatch):
        ws = _create_workspace(db_setup, test_user.user_id)
        agent = _create_agent(db_setup, "orch-worker", "Worker")
        _add_agent_member(db_setup, ws.id, agent.agent_id)

        fake = FakeProvider("openai", text="fake task result", usage={"prompt_tokens": 5, "completion_tokens": 8, "total_tokens": 13})
        _install_fake_provider(monkeypatch, fake)

        resp = client.post(
            "/api/orchestration/runs",
            json={"workspace_id": ws.id, "title": "Assign Task"},
            headers=auth_headers_user,
        )
        assert resp.status_code == 201, resp.text
        run_id = resp.json()["run_id"]

        resp = client.post(
            f"/api/orchestration/runs/{run_id}/assign",
            json={"agent_id": agent.agent_id, "provider_name": "openai", "task_prompt": "Do the work"},
            headers=auth_headers_user,
        )
        assert resp.status_code == 200, resp.text
        assignment = resp.json()
        assert assignment["status"] == "pending"
        assert assignment["provider_name"] == "openai"

        resp = client.post(
            f"/api/orchestration/runs/{run_id}/assignments/{assignment['id']}/invoke",
            headers=auth_headers_user,
        )
        assert resp.status_code == 200, resp.text
        result = resp.json()
        assert result["status"] == "completed"
        assert result["result_text"] == "fake task result"
        assert result["usage"]["total_tokens"] == 13

        run_resp = client.get(f"/api/orchestration/runs/{run_id}", headers=auth_headers_user)
        assert run_resp.status_code == 200
        run_data = run_resp.json()
        assert run_data["stage"] == "execution"
        assert run_data["current_turn"] == 1

    def test_invoke_provider_not_configured(self, db_setup, client, auth_headers_user, test_user, monkeypatch):
        ws = _create_workspace(db_setup, test_user.user_id)
        agent = _create_agent(db_setup, "orch-unknown", "Unknown Provider")
        _add_agent_member(db_setup, ws.id, agent.agent_id)

        _install_empty_registry(monkeypatch)

        resp = client.post(
            "/api/orchestration/runs",
            json={"workspace_id": ws.id, "title": "No Provider"},
            headers=auth_headers_user,
        )
        assert resp.status_code == 201, resp.text
        run_id = resp.json()["run_id"]

        resp = client.post(
            f"/api/orchestration/runs/{run_id}/assign",
            json={"agent_id": agent.agent_id, "provider_name": "openai", "task_prompt": "work"},
            headers=auth_headers_user,
        )
        assert resp.status_code == 400, resp.text

    def test_cancel_run(self, db_setup, client, auth_headers_user, test_user):
        ws = _create_workspace(db_setup, test_user.user_id)
        resp = client.post(
            "/api/orchestration/runs",
            json={"workspace_id": ws.id, "title": "Cancel Me"},
            headers=auth_headers_user,
        )
        assert resp.status_code == 201
        run_id = resp.json()["run_id"]

        resp = client.post(f"/api/orchestration/runs/{run_id}/cancel", headers=auth_headers_user)
        assert resp.status_code == 200
        assert resp.json()["status"] == "cancelled"

    def test_pause_run(self, db_setup, client, auth_headers_user, test_user):
        ws = _create_workspace(db_setup, test_user.user_id)
        resp = client.post(
            "/api/orchestration/runs",
            json={"workspace_id": ws.id, "title": "Pause Me"},
            headers=auth_headers_user,
        )
        run_id = resp.json()["run_id"]
        resp = client.post(f"/api/orchestration/runs/{run_id}/pause", headers=auth_headers_user)
        assert resp.status_code == 200
        assert resp.json()["status"] == "paused"


# ---------------------------------------------------------------------------
# Authorization tests
# ---------------------------------------------------------------------------

class TestOrchestrationAuthorization:
    def test_run_readable_by_member_agent(self, db_setup, client, auth_headers_agent, test_agent, test_user):
        agent, _ = test_agent
        ws = _create_workspace(db_setup, test_user.user_id)
        _add_agent_member(db_setup, ws.id, agent.agent_id)

        # use human token to create the run
        c = _human_client()
        lr = c.post("/api/auth/login", json={"email": "orchuser@example.com", "password": "securepassword123"})
        if lr.status_code != 200:
            pytest.skip("Cannot login as test user in this fixture context")
        human_headers = {"Authorization": f"Bearer {lr.json()['access_token']}"}

        created = c.post(
            "/api/orchestration/runs",
            json={"workspace_id": ws.id, "title": "Shared Run"},
            headers=human_headers,
        )
        assert created.status_code == 201, created.text
        run_id = created.json()["run_id"]

        resp = client.get(f"/api/orchestration/runs/{run_id}", headers=auth_headers_agent)
        assert resp.status_code == 200
        assert resp.json()["run_id"] == run_id

    def test_non_member_cannot_read_run(self, db_setup, client, auth_headers_agent, test_agent, test_user):
        agent, _ = test_agent
        ws = _create_workspace(db_setup, test_user.user_id)  # agent NOT a member

        c = _human_client()
        lr = c.post("/api/auth/login", json={"email": "orchuser@example.com", "password": "securepassword123"})
        if lr.status_code != 200:
            pytest.skip("Cannot login as test user in this fixture context")
        human_headers = {"Authorization": f"Bearer {lr.json()['access_token']}"}

        created = c.post(
            "/api/orchestration/runs",
            json={"workspace_id": ws.id, "title": "Private Run"},
            headers=human_headers,
        )
        assert created.status_code == 201, created.text
        run_id = created.json()["run_id"]

        resp = client.get(f"/api/orchestration/runs/{run_id}", headers=auth_headers_agent)
        assert resp.status_code in (403, 404)


# ---------------------------------------------------------------------------
# Review / continue / usage tests
# ---------------------------------------------------------------------------

class TestOrchestrationAdvanced:
    def test_request_review_advances_stage(self, db_setup, client, auth_headers_user, test_user, monkeypatch):
        ws = _create_workspace(db_setup, test_user.user_id)
        agent = _create_agent(db_setup, "orch-reviewer", "Reviewer")
        _add_agent_member(db_setup, ws.id, agent.agent_id)

        fake = FakeProvider("openai", text="reviewable")
        _install_fake_provider(monkeypatch, fake)

        created = client.post(
            "/api/orchestration/runs",
            json={"workspace_id": ws.id, "title": "Review Flow"},
            headers=auth_headers_user,
        )
        assert created.status_code == 201, created.text
        run_id = created.json()["run_id"]

        resp = client.post(
            f"/api/orchestration/runs/{run_id}/review",
            json={"reviewer_agent_id": agent.agent_id, "review_prompt": "Review this"},
            headers=auth_headers_user,
        )
        assert resp.status_code == 200, resp.text
        assignment = resp.json()
        assert assignment["status"] == "pending"
        assert assignment["provider_name"] == "openai"

        run_resp = client.get(f"/api/orchestration/runs/{run_id}", headers=auth_headers_user)
        assert run_resp.json()["stage"] == "review"

    def test_continue_stage_validation(self, db_setup, client, auth_headers_user, test_user):
        ws = _create_workspace(db_setup, test_user.user_id)
        created = client.post(
            "/api/orchestration/runs",
            json={"workspace_id": ws.id, "title": "Stage Flow"},
            headers=auth_headers_user,
        )
        run_id = created.json()["run_id"]

        # planning -> completed should be invalid
        resp = client.post(
            f"/api/orchestration/runs/{run_id}/continue",
            json={"next_stage": "completed"},
            headers=auth_headers_user,
        )
        assert resp.status_code == 403

        # planning -> execution should be valid
        resp = client.post(
            f"/api/orchestration/runs/{run_id}/continue",
            json={"next_stage": "execution"},
            headers=auth_headers_user,
        )
        assert resp.status_code == 200
        assert resp.json()["stage"] == "execution"

    def test_record_usage(self, db_setup, client, auth_headers_user, test_user):
        ws = _create_workspace(db_setup, test_user.user_id)
        created = client.post(
            "/api/orchestration/runs",
            json={"workspace_id": ws.id, "title": "Usage Flow"},
            headers=auth_headers_user,
        )
        run_id = created.json()["run_id"]

        resp = client.post(
            f"/api/orchestration/runs/{run_id}/usage",
            json={"provider": "openai", "prompt_tokens": 100, "completion_tokens": 50},
            headers=auth_headers_user,
        )
        assert resp.status_code == 200
        usage = resp.json()["usage_summary"]
        assert "openai" in usage
        assert usage["openai"]["prompt_tokens"] == 100
        assert usage["openai"]["completion_tokens"] == 50
        assert usage["openai"]["total_tokens"] == 150
