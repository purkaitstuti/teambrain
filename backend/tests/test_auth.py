"""Authentication/authorization tests (MOCKED Geniffy via conftest).

Covers: generic 401s (missing/invalid/revoked/rotated/inactive), admin
login/logout/session expiry, login rate limiting, agent-key issuance
(one-time plaintext, hashed storage, never serialized), admin-only agent
administration, identity binding on standardized + legacy writes,
author-or-admin delete/retry, correction actor rules, cross-agent
retrieval still working for authenticated agents, and the exact
TEAMBRAIN_ALLOW_UNAUTHENTICATED_DEV=1 escape hatch.
"""

from datetime import timedelta

from fastapi.testclient import TestClient

from app.main import app
from app.models.admin_session import AdminSession
from app.models.agent import Agent, utcnow
from app.security import GENERIC_AUTH_ERROR, hash_token
from tests.conftest import TEST_ADMIN_PASSWORD, TEST_ADMIN_USERNAME


def _register(client, agent_id="agent-a", name="Agent A"):
    response = client.post(
        "/api/agents/",
        json={"agent_id": agent_id, "name": name, "type": "ai", "description": ""},
    )
    assert response.status_code == 200, response.text
    return response.json()


def _bearer_client(token):
    return TestClient(app, headers={"Authorization": f"Bearer {token}"})


# -- unauthenticated / invalid credentials ---------------------------------


def test_missing_token_401_generic(raw_client):
    for path in ("/api/agents/", "/api/memories/", "/api/agent/search?query=x&agent_id=a"):
        response = raw_client.get(path)
        assert response.status_code == 401, path
        assert response.json()["detail"] == GENERIC_AUTH_ERROR


def test_invalid_and_malformed_tokens_401_generic(raw_client):
    for header in ("Bearer nope", "Token abc", "Bearer", "bearer wrong-key"):
        response = raw_client.get("/api/agents/", headers={"Authorization": header})
        assert response.status_code == 401, header
        assert response.json()["detail"] == GENERIC_AUTH_ERROR


def test_invalid_token_still_rejected_in_dev_mode(raw_client, monkeypatch):
    monkeypatch.setenv("TEAMBRAIN_ALLOW_UNAUTHENTICATED_DEV", "1")
    response = raw_client.get("/api/agents/", headers={"Authorization": "Bearer invalid"})
    assert response.status_code == 401


def test_health_is_public_and_reports_auth_mode(raw_client):
    response = raw_client.get("/health")
    assert response.status_code == 200
    body = response.json()
    assert body["auth_mode"] == "required"
    assert body["admin_configured"] is True


# -- admin login / logout / sessions ----------------------------------------


def test_admin_login_success_me_and_logout(raw_client):
    bad = raw_client.post(
        "/api/admin/login", json={"username": TEST_ADMIN_USERNAME, "password": "wrong"}
    )
    assert bad.status_code == 401
    assert bad.json()["detail"] == GENERIC_AUTH_ERROR

    ok = raw_client.post(
        "/api/admin/login",
        json={"username": TEST_ADMIN_USERNAME, "password": TEST_ADMIN_PASSWORD},
    )
    assert ok.status_code == 200, ok.text
    token = ok.json()["access_token"]
    assert token and token != TEST_ADMIN_PASSWORD

    authed = _bearer_client(token)
    me = authed.get("/api/admin/me")
    assert me.status_code == 200
    assert me.json()["admin"]["username"] == TEST_ADMIN_USERNAME

    assert authed.post("/api/admin/logout").status_code == 200
    # Revoked session no longer authenticates.
    assert authed.get("/api/admin/me").status_code == 401


def test_admin_login_rate_limited_after_five_failures(raw_client):
    for _ in range(5):
        response = raw_client.post(
            "/api/admin/login", json={"username": TEST_ADMIN_USERNAME, "password": "nope"}
        )
        assert response.status_code == 401
    blocked = raw_client.post(
        "/api/admin/login",
        json={"username": TEST_ADMIN_USERNAME, "password": TEST_ADMIN_PASSWORD},
    )
    assert blocked.status_code == 429


def test_expired_admin_session_rejected(client, db_setup):
    session = db_setup["factory"]()
    try:
        row = session.query(AdminSession).filter_by(username=TEST_ADMIN_USERNAME).one()
        row.expires_at = utcnow() - timedelta(seconds=1)
        session.commit()
    finally:
        session.close()
    assert client.get("/api/admin/me").status_code == 401


# -- agent key issuance ------------------------------------------------------


def test_agent_key_issued_once_hashed_and_never_serialized(client, db_setup):
    body = _register(client)
    api_key = body["api_key"]
    assert api_key.startswith("tb_agent_")
    assert body["agent"]["has_api_key"] is True
    assert "api_key_hash" not in body["agent"]
    assert api_key not in str(body["agent"])

    session = db_setup["factory"]()
    try:
        agent = session.query(Agent).filter_by(agent_id="agent-a").one()
        assert agent.api_key_hash == hash_token(api_key)
        assert agent.api_key_hash != api_key
        assert agent.api_key_created_at is not None
        assert agent.api_key_revoked_at is None
    finally:
        session.close()

    # Listing/profile expose status only, never key material.
    listed = client.get("/api/agents/").json()
    assert listed["agents"][0]["has_api_key"] is True
    assert "api_key" not in listed["agents"][0]
    assert api_key not in str(listed)


def test_agent_administration_admin_only(client, agent_client, make_agent_with_key):
    _, key_a = make_agent_with_key("agent-a", "Agent A")
    _, key_b = make_agent_with_key("agent-b", "Agent B")
    a_client = agent_client(key_a)

    # Agents can view only their own profile/labels.
    assert a_client.get("/api/agents/agent-a").status_code == 200
    assert a_client.get("/api/agents/agent-a/labels").status_code == 200
    assert a_client.get("/api/agents/agent-b").status_code == 403
    # Administration is administrator-only.
    assert a_client.get("/api/agents/").status_code == 403
    assert a_client.post(
        "/api/agents/",
        json={"agent_id": "agent-c", "name": "C", "type": "ai"},
    ).status_code == 403
    assert a_client.patch("/api/agents/agent-a", json={"name": "Hacked"}).status_code == 403
    assert a_client.delete("/api/agents/agent-a").status_code == 403
    assert a_client.post("/api/agents/agent-a/rotate-api-key").status_code == 403
    assert a_client.post("/api/agents/agent-a/revoke-api-key").status_code == 403


def test_rotate_and_revoke_api_key(client, agent_client, make_agent_with_key):
    _, old_key = make_agent_with_key("agent-a", "Agent A")

    rotated = client.post("/api/agents/agent-a/rotate-api-key")
    assert rotated.status_code == 200, rotated.text
    new_key = rotated.json()["api_key"]
    assert new_key.startswith("tb_agent_") and new_key != old_key
    assert rotated.json()["agent"]["has_api_key"] is True

    # Old key dies immediately; new key works.
    assert agent_client(old_key).get("/api/agents/agent-a").status_code == 401
    assert agent_client(new_key).get("/api/agents/agent-a").status_code == 200

    revoked = client.post("/api/agents/agent-a/revoke-api-key")
    assert revoked.status_code == 200
    assert revoked.json()["agent"]["has_api_key"] is False
    assert revoked.json()["agent"]["api_key_revoked_at"] is not None
    assert agent_client(new_key).get("/api/agents/agent-a").status_code == 401


def test_deactivated_agent_key_rejected(client, agent_client, make_agent_with_key):
    _, key = make_agent_with_key("agent-a", "Agent A")
    assert agent_client(key).get("/api/agents/agent-a").status_code == 200
    assert client.delete("/api/agents/agent-a").status_code == 200
    assert agent_client(key).get("/api/agents/agent-a").status_code == 401


# -- identity binding ---------------------------------------------------------


def test_standardized_endpoints_bind_identity(
    client, agent_client, fake_geniffy, make_agent_with_key
):
    _, key_a = make_agent_with_key("agent-a", "Agent A")
    _, key_b = make_agent_with_key("agent-b", "Agent B")
    a_client = agent_client(key_a)

    # Matching body identity works and is attributed to A.
    saved = a_client.post(
        "/api/agent/knowledge",
        json={"agent_id": "agent-a", "content": "A finding about quokka retries."},
    )
    assert saved.status_code == 200, saved.text
    assert saved.json()["memory"]["agent_id"] == "agent-a"

    # Mismatched body identity is forbidden everywhere.
    assert a_client.post(
        "/api/agent/knowledge",
        json={"agent_id": "agent-b", "content": "Forged finding."},
    ).status_code == 403
    assert a_client.post(
        "/api/agent/context", json={"agent_id": "agent-b", "task": "quokka retries"}
    ).status_code == 403
    assert a_client.get(
        "/api/agent/search?agent_id=agent-b&query=quokka"
    ).status_code == 403

    # Cross-agent retrieval still works: B retrieves A's knowledge.
    b_client = agent_client(key_b)
    results = b_client.get("/api/agent/search?agent_id=agent-b&query=quokka").json()["results"]
    # FakeGeniffy search is canned; attribution path is covered by Task 1/3
    # suites with the semantic fake. Here assert B can search at all.
    assert b_client.post(
        "/api/agent/context", json={"agent_id": "agent-b", "task": "quokka retries"}
    ).status_code == 200
    assert results is not None


def test_admin_supplied_identity_still_validated(client, fake_geniffy):
    _register(client, "agent-a", "Agent A")
    unknown = client.post(
        "/api/agent/knowledge",
        json={"agent_id": "ghost", "content": "who dis"},
    )
    assert unknown.status_code == 400
    ok = client.post(
        "/api/agent/knowledge",
        json={"agent_id": "agent-a", "content": "Admin-mediated finding."},
    )
    assert ok.status_code == 200, ok.text
    assert ok.json()["memory"]["agent_id"] == "agent-a"


def test_legacy_create_binds_agent_identity(client, agent_client, fake_geniffy, make_agent_with_key):
    _, key_a = make_agent_with_key("agent-a", "Agent A")
    a_client = agent_client(key_a)
    # No body agent_id: credential identity supplies attribution.
    created = a_client.post("/api/memories/", json={"text": "legacy via key"})
    assert created.status_code == 200, created.text
    assert created.json()["memory"]["agent_id"] == "agent-a"
    # Mismatched body identity rejected.
    forged = a_client.post(
        "/api/memories/", json={"text": "forged", "agent_id": "someone-else"}
    )
    assert forged.status_code == 403


# -- correction / delete / retry authorization --------------------------------


def test_correction_actor_rules(
    client, agent_client, fake_geniffy, make_agent_with_key, db_setup
):
    _, key_a = make_agent_with_key("agent-a", "Agent A")
    _, key_b = make_agent_with_key("agent-b", "Agent B")
    created = client.post(
        "/api/memories/", json={"text": "original finding", "agent_id": "agent-a"}
    ).json()
    memory_id = created["db_id"]

    # B corrects with its own credential and no body actor: recorded as B,
    # original author A preserved.
    edited = agent_client(key_b).patch(
        f"/api/memories/{memory_id}", json={"text": "corrected by b"}
    )
    assert edited.status_code == 200, edited.text
    body = edited.json()
    assert body["agent_id"] == "agent-a"
    assert body["history"][0]["agent_id"] == "agent-b"

    # B cannot claim A's identity in the body.
    forged = agent_client(key_b).patch(
        f"/api/memories/{memory_id}", json={"text": "forged", "agent_id": "agent-a"}
    )
    assert forged.status_code == 403

    # Unauthenticated correction rejected.
    assert TestClient(app).patch(
        f"/api/memories/{memory_id}", json={"text": "anon edit"}
    ).status_code == 401


def test_delete_and_retry_only_author_or_admin(
    client, agent_client, fake_geniffy, make_agent_with_key
):
    _, key_a = make_agent_with_key("agent-a", "Agent A")
    _, key_b = make_agent_with_key("agent-b", "Agent B")
    fake_geniffy.fail_save = True
    created = client.post(
        "/api/memories/", json={"text": "a-owned memory", "agent_id": "agent-a"}
    ).json()
    memory_id = created["db_id"]
    assert created["sync_status"] == "failed"

    b_client = agent_client(key_b)
    assert b_client.post(f"/api/memories/{memory_id}/retry-sync").status_code == 403
    assert b_client.delete(f"/api/memories/{memory_id}").status_code == 403

    fake_geniffy.fail_save = False
    a_client = agent_client(key_a)
    retried = a_client.post(f"/api/memories/{memory_id}/retry-sync")
    assert retried.status_code == 200, retried.text
    assert retried.json()["sync_status"] == "synced"

    assert a_client.delete(f"/api/memories/{memory_id}").status_code == 200


def test_agent_can_read_all_shared_memories(
    client, agent_client, fake_geniffy, make_agent_with_key
):
    _, key_a = make_agent_with_key("agent-a", "Agent A")
    _, key_b = make_agent_with_key("agent-b", "Agent B")
    client.post("/api/memories/", json={"text": "a memory", "agent_id": "agent-a"})
    b_client = agent_client(key_b)
    listing = b_client.get("/api/memories/")
    assert listing.status_code == 200
    assert listing.json()["total"] == 1
    assert listing.json()["memories"][0]["agent_id"] == "agent-a"
    assert b_client.get("/api/memories/search?query=memory").status_code == 200
    assert b_client.get("/api/memories/context?question=memory").status_code == 200


# -- dev unauthenticated escape hatch ------------------------------------------


def test_dev_unauthenticated_mode_allows_legacy_flow(raw_client, fake_geniffy, monkeypatch):
    monkeypatch.setenv("TEAMBRAIN_ALLOW_UNAUTHENTICATED_DEV", "1")
    created = raw_client.post(
        "/api/agents/",
        json={"agent_id": "dev-agent", "name": "Dev Agent", "type": "ai"},
    )
    assert created.status_code == 200, created.text
    saved = raw_client.post(
        "/api/agent/knowledge",
        json={"agent_id": "dev-agent", "content": "dev mode finding"},
    )
    assert saved.status_code == 200, saved.text
    health = raw_client.get("/health").json()
    assert health["auth_mode"] == "dev_unauthenticated"


def test_dev_flag_requires_exact_one(raw_client, monkeypatch):
    for value in ("true", "True", "yes", "1 ", " 1", "01"):
        monkeypatch.setenv("TEAMBRAIN_ALLOW_UNAUTHENTICATED_DEV", value)
        assert raw_client.get("/api/agents/").status_code == 401, value
