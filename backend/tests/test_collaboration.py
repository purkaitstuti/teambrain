"""Tests for AI collaboration features (messages, handoffs, memories, decisions)."""

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.db.database import get_db
from app.models.human_user import HumanUser
from app.models.workspace import Workspace, WorkspaceMembership, MembershipRole
from app.models.agent import Agent
from app.models.memory import Memory
from app.models.discussion import DiscussionMessage, MessageType, DeliveryStatus, DiscussionAuthorKind
from app.models.collaboration import AiHandoff, HandoffStatus
from app.security import hash_human_password, hash_token, generate_agent_api_key


@pytest.fixture
def test_user(db_setup):
    factory = db_setup["factory"]
    session = factory()
    try:
        user = HumanUser(
            user_id="test-user-collab",
            email="collabuser@example.com",
            name="Collab User",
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
def test_user2(db_setup):
    factory = db_setup["factory"]
    session = factory()
    try:
        user = HumanUser(
            user_id="test-user-collab2",
            email="collabuser2@example.com",
            name="Collab User 2",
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
            agent_id="test-agent-collab",
            name="Collab Agent",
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
def test_agent2(db_setup):
    api_key = generate_agent_api_key()
    factory = db_setup["factory"]
    session = factory()
    try:
        agent = Agent(
            agent_id="test-agent-collab2",
            name="Collab Agent 2",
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
    response = client.post("/api/auth/login", json={
        "email": "collabuser@example.com",
        "password": "securepassword123"
    })
    token = response.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def auth_headers_agent(test_agent):
    _, api_key = test_agent
    return {"Authorization": f"Bearer {api_key}"}


@pytest.fixture
def auth_headers_agent2(test_agent2):
    _, api_key = test_agent2
    return {"Authorization": f"Bearer {api_key}"}


def _create_workspace(db_setup, user_id, name, description=""):
    factory = db_setup["factory"]
    session = factory()
    try:
        ws = Workspace(
            workspace_id=f"ws_collab_{name}",
            name=name,
            description=description,
            created_by=user_id,
        )
        session.add(ws)
        session.flush()
        membership = WorkspaceMembership(
            workspace_id=ws.id,
            human_user_id=user_id,
            role=MembershipRole.OWNER,
        )
        session.add(membership)
        session.commit()
        session.refresh(ws)
        return ws
    finally:
        session.close()


def _add_agent_member(db_setup, workspace_id, agent_id, role=MembershipRole.ADMIN):
    factory = db_setup["factory"]
    session = factory()
    try:
        membership = WorkspaceMembership(
            workspace_id=workspace_id,
            agent_id=agent_id,
            role=role,
        )
        session.add(membership)
        session.commit()
    finally:
        session.close()


def _make_memory(db_setup, workspace_id, agent_id=None, human_user_id=None, content="test memory"):
    factory = db_setup["factory"]
    session = factory()
    try:
        memory = Memory(
            workspace_id=workspace_id,
            agent_id=agent_id,
            human_user_id=human_user_id,
            text=content,
            title="Test Memory",
            kind="note",
            visibility="shared",
            metadata={},
        )
        session.add(memory)
        session.commit()
        session.refresh(memory)
        return memory.id
    finally:
        session.close()


class TestListAccessibleProjects:
    def test_list_projects_as_agent(self, db_setup, auth_headers_agent, test_agent, test_user):
        """Test an agent can list accessible workspaces."""
        agent, _ = test_agent
        ws = _create_workspace(db_setup, test_user.user_id, "Agent Workspace")
        _add_agent_member(db_setup, ws.id, agent.agent_id)

        client = TestClient(app)
        response = client.get("/api/collaboration/projects", headers=auth_headers_agent)
        assert response.status_code == 200
        data = response.json()
        assert len(data) >= 1
        assert any(p["workspace_id"] == ws.workspace_id for p in data)

    def test_list_projects_as_human(self, db_setup, auth_headers_user, test_user):
        """Test a human can list accessible workspaces."""
        ws = _create_workspace(db_setup, test_user.user_id, "Human Workspace")

        client = TestClient(app)
        response = client.get("/api/collaboration/projects", headers=auth_headers_user)
        assert response.status_code == 200
        data = response.json()
        assert len(data) >= 1
        assert any(p["workspace_id"] == ws.workspace_id for p in data)

    def test_list_projects_unauthenticated(self, db_setup, test_user):
        """Test unauthenticated access returns 401."""
        client = TestClient(app)
        response = client.get("/api/collaboration/projects")
        assert response.status_code == 401


class TestProjectContext:
    def test_get_project_context(self, db_setup, auth_headers_agent, test_agent, test_user):
        """Test getting project context."""
        agent, _ = test_agent
        ws = _create_workspace(db_setup, test_user.user_id, "Context Workspace")
        _add_agent_member(db_setup, ws.id, agent.agent_id)

        client = TestClient(app)
        response = client.get(
            f"/api/collaboration/workspaces/{ws.workspace_id}/context",
            headers=auth_headers_agent,
        )
        assert response.status_code == 200
        data = response.json()
        assert data["workspace"]["workspace_id"] == ws.workspace_id
        assert data["user_role"] == "admin"
        assert "members" in data
        assert "recent_messages" in data
        assert "open_handoffs" in data

    def test_get_project_context_not_member(self, db_setup, auth_headers_agent, test_agent, test_user):
        """Test getting context for workspace where agent is not a member."""
        agent, _ = test_agent
        ws = _create_workspace(db_setup, test_user.user_id, "NonMember Workspace")

        client = TestClient(app)
        response = client.get(
            f"/api/collaboration/workspaces/{ws.workspace_id}/context",
            headers=auth_headers_agent,
        )
        assert response.status_code == 403

    def test_get_project_context_not_found(self, db_setup, auth_headers_agent):
        """Test getting context for nonexistent workspace."""
        client = TestClient(app)
        response = client.get(
            "/api/collaboration/workspaces/ws_nonexistent/context",
            headers=auth_headers_agent,
        )
        assert response.status_code == 404


class TestProjectMessages:
    def test_send_and_read_message(self, db_setup, auth_headers_agent, test_agent, test_user):
        """Test sending and reading a collaboration message."""
        agent, _ = test_agent
        ws = _create_workspace(db_setup, test_user.user_id, "Message Workspace")
        _add_agent_member(db_setup, ws.id, agent.agent_id)

        client = TestClient(app)
        response = client.post(
            f"/api/collaboration/workspaces/{ws.workspace_id}/messages",
            json={"content": "Hello from agent", "message_type": "message"},
            headers=auth_headers_agent,
        )
        assert response.status_code == 200
        data = response.json()
        assert data["content"] == "Hello from agent"
        assert data["author"]["kind"] == "agent"
        assert data["message_type"] == "message"
        assert data["delivery_status"] == "delivered"

        # Read messages
        response = client.get(
            f"/api/collaboration/workspaces/{ws.workspace_id}/messages",
            headers=auth_headers_agent,
        )
        assert response.status_code == 200
        data = response.json()
        assert data["total"] >= 1

    def test_send_message_to_recipient(self, db_setup, auth_headers_agent, test_agent, test_agent2, test_user):
        """Test sending a direct message to another agent."""
        agent1, _ = test_agent
        agent2, _ = test_agent2
        ws = _create_workspace(db_setup, test_user.user_id, "DM Workspace")
        _add_agent_member(db_setup, ws.id, agent1.agent_id)
        _add_agent_member(db_setup, ws.id, agent2.agent_id)

        client = TestClient(app)
        response = client.post(
            f"/api/collaboration/workspaces/{ws.workspace_id}/messages",
            json={
                "content": "Direct message",
                "message_type": "message",
                "recipient_agent_id": agent2.agent_id,
            },
            headers=auth_headers_agent,
        )
        assert response.status_code == 200
        data = response.json()
        assert data["recipient"]["agent_id"] == agent2.agent_id
        assert data["delivery_status"] == "sent"

    def test_send_message_to_self_fails(self, db_setup, auth_headers_agent, test_agent, test_user):
        """Test sending a message to oneself fails."""
        agent, _ = test_agent
        ws = _create_workspace(db_setup, test_user.user_id, "Self Workspace")
        _add_agent_member(db_setup, ws.id, agent.agent_id)

        client = TestClient(app)
        response = client.post(
            f"/api/collaboration/workspaces/{ws.workspace_id}/messages",
            json={
                "content": "To myself",
                "recipient_agent_id": agent.agent_id,
            },
            headers=auth_headers_agent,
        )
        assert response.status_code == 403

    def test_send_message_invalid_type_fails(self, db_setup, auth_headers_agent, test_agent, test_user):
        """Test sending a message with invalid message_type fails."""
        agent, _ = test_agent
        ws = _create_workspace(db_setup, test_user.user_id, "Invalid Type Workspace")
        _add_agent_member(db_setup, ws.id, agent.agent_id)

        client = TestClient(app)
        response = client.post(
            f"/api/collaboration/workspaces/{ws.workspace_id}/messages",
            json={"content": "Bad type", "message_type": "invalid_type"},
            headers=auth_headers_agent,
        )
        assert response.status_code == 403

    def test_mark_message_read(self, db_setup, auth_headers_agent, test_agent, test_agent2, test_user):
        """Test marking a direct message as read."""
        agent1, _ = test_agent
        agent2, api_key2 = test_agent2
        ws = _create_workspace(db_setup, test_user.user_id, "Read Workspace")
        _add_agent_member(db_setup, ws.id, agent1.agent_id)
        _add_agent_member(db_setup, ws.id, agent2.agent_id)

        client = TestClient(app)
        send_resp = client.post(
            f"/api/collaboration/workspaces/{ws.workspace_id}/messages",
            json={
                "content": "Read me",
                "recipient_agent_id": agent2.agent_id,
            },
            headers=auth_headers_agent,
        )
        assert send_resp.status_code == 200
        message_id = send_resp.json()["id"]

        # The recipient marks it as read using agent2's auth
        client2 = TestClient(app, headers={"Authorization": f"Bearer {api_key2}"})
        response = client2.post(
            f"/api/collaboration/messages/{message_id}/read",
            params={"workspace_id": ws.id},
        )
        assert response.status_code == 200
        data = response.json()
        assert data["delivery_status"] == "read"
        assert data["read_at"] is not None

    def test_mark_message_read_non_recipient_fails(self, db_setup, auth_headers_agent, test_agent, test_agent2, test_user):
        """Test marking a message as read by non-recipient fails."""
        agent1, _ = test_agent
        agent2, _ = test_agent2
        ws = _create_workspace(db_setup, test_user.user_id, "NonRecipient Read Workspace")
        _add_agent_member(db_setup, ws.id, agent1.agent_id)
        _add_agent_member(db_setup, ws.id, agent2.agent_id)

        client = TestClient(app)
        send_resp = client.post(
            f"/api/collaboration/workspaces/{ws.workspace_id}/messages",
            json={
                "content": "Read me",
                "recipient_agent_id": agent2.agent_id,
            },
            headers=auth_headers_agent,
        )
        message_id = send_resp.json()["id"]

        # Sender (agent) tries to mark as read - should fail since not recipient
        response = client.post(
            f"/api/collaboration/messages/{message_id}/read",
            params={"workspace_id": ws.id},
            headers=auth_headers_agent,
        )
        assert response.status_code == 403


class TestAITaskHandoffs:
    def test_create_and_complete_handoff(self, db_setup, auth_headers_agent, test_agent, test_agent2, test_user):
        """Test creating and completing an AI task handoff."""
        agent1, _ = test_agent
        agent2, api_key2 = test_agent2
        ws = _create_workspace(db_setup, test_user.user_id, "Handoff Workspace")
        _add_agent_member(db_setup, ws.id, agent1.agent_id)
        _add_agent_member(db_setup, ws.id, agent2.agent_id)

        client = TestClient(app)

        # Create handoff as agent1 (sender)
        response = client.post(
            f"/api/collaboration/workspaces/{ws.workspace_id}/handoffs",
            json={
                "to_agent_id": agent2.agent_id,
                "title": "Review code",
                "description": "Please review the latest changes",
            },
            headers=auth_headers_agent,
        )
        assert response.status_code == 200
        data = response.json()
        assert data["title"] == "Review code"
        assert data["status"] == "pending"
        assert data["from_agent_id"] == agent1.agent_id
        assert data["to_agent_id"] == agent2.agent_id
        handoff_id = data["id"]

        # List pending handoffs for agent2
        client2 = TestClient(app, headers={"Authorization": f"Bearer {api_key2}"})
        response = client2.get("/api/collaboration/handoffs")
        assert response.status_code == 200
        handoffs = response.json()
        assert any(h["id"] == handoff_id for h in handoffs)

        # Accept handoff as agent2
        response = client2.patch(
            f"/api/collaboration/handoffs/{handoff_id}",
            json={"status": "accepted"},
        )
        assert response.status_code == 200
        assert response.json()["status"] == "accepted"

        # Start handoff as agent2
        response = client2.patch(
            f"/api/collaboration/handoffs/{handoff_id}",
            json={"status": "in_progress"},
        )
        assert response.status_code == 200
        assert response.json()["status"] == "in_progress"

        # Complete handoff as agent2
        response = client2.patch(
            f"/api/collaboration/handoffs/{handoff_id}",
            json={"status": "completed", "notes": "Done"},
        )
        assert response.status_code == 200
        assert response.json()["status"] == "completed"
        assert response.json()["notes"] == "Done"

    def test_create_handoff_to_self_fails(self, db_setup, auth_headers_agent, test_agent, test_user):
        """Test creating a handoff to oneself fails."""
        agent, _ = test_agent
        ws = _create_workspace(db_setup, test_user.user_id, "Self Handoff Workspace")
        _add_agent_member(db_setup, ws.id, agent.agent_id)

        client = TestClient(app)
        response = client.post(
            f"/api/collaboration/workspaces/{ws.workspace_id}/handoffs",
            json={
                "to_agent_id": agent.agent_id,
                "title": "Self handoff",
            },
            headers=auth_headers_agent,
        )
        assert response.status_code == 403

    def test_create_handoff_to_non_member_fails(self, db_setup, auth_headers_agent, test_agent, test_user):
        """Test creating a handoff to an agent not in workspace fails."""
        agent, _ = test_agent
        ws = _create_workspace(db_setup, test_user.user_id, "Non Member Handoff Workspace")
        _add_agent_member(db_setup, ws.id, agent.agent_id)
        # test_agent2 is NOT added to workspace

        client = TestClient(app)
        response = client.post(
            f"/api/collaboration/workspaces/{ws.workspace_id}/handoffs",
            json={
                "to_agent_id": "nonexistent-agent",
                "title": "Non member handoff",
            },
            headers=auth_headers_agent,
        )
        assert response.status_code == 403

    def test_complete_handoff_sender_cannot_accept(self, db_setup, auth_headers_agent, test_agent, test_agent2, test_user):
        """Test that sender cannot accept a handoff they created."""
        agent1, _ = test_agent
        agent2, _ = test_agent2
        ws = _create_workspace(db_setup, test_user.user_id, "Sender Accept Workspace")
        _add_agent_member(db_setup, ws.id, agent1.agent_id)
        _add_agent_member(db_setup, ws.id, agent2.agent_id)

        client = TestClient(app)
        response = client.post(
            f"/api/collaboration/workspaces/{ws.workspace_id}/handoffs",
            json={
                "to_agent_id": agent2.agent_id,
                "title": "Sender accepts",
            },
            headers=auth_headers_agent,
        )
        handoff_id = response.json()["id"]

        # Sender tries to accept - should fail
        response = client.patch(
            f"/api/collaboration/handoffs/{handoff_id}",
            json={"status": "accepted"},
            headers=auth_headers_agent,
        )
        assert response.status_code == 403

    def test_complete_handoff_terminal_fails(self, db_setup, auth_headers_agent, test_agent, test_agent2, test_user):
        """Test that a terminal handoff cannot be transitioned again."""
        agent1, _ = test_agent
        agent2, api_key2 = test_agent2
        ws = _create_workspace(db_setup, test_user.user_id, "TerminalHandoff")
        _add_agent_member(db_setup, ws.id, agent1.agent_id)
        _add_agent_member(db_setup, ws.id, agent2.agent_id)

        client = TestClient(app)
        client2 = TestClient(app, headers={"Authorization": f"Bearer {api_key2}"})

        response = client.post(
            f"/api/collaboration/workspaces/{ws.workspace_id}/handoffs",
            json={"to_agent_id": agent2.agent_id, "title": "Terminal"},
            headers=auth_headers_agent,
        )
        assert response.status_code == 200, response.text
        handoff_id = response.json()["id"]

        client2.patch(f"/api/collaboration/handoffs/{handoff_id}", json={"status": "accepted"})
        client2.patch(f"/api/collaboration/handoffs/{handoff_id}", json={"status": "completed"})

        # Try to transition again - should fail
        response = client2.patch(
            f"/api/collaboration/handoffs/{handoff_id}",
            json={"status": "blocked"},
        )
        assert response.status_code == 403

    def test_create_handoff_non_agent_fails(self, db_setup, auth_headers_user, test_user):
        """Test that humans cannot create handoffs."""
        ws = _create_workspace(db_setup, test_user.user_id, "Human Handoff Workspace")

        client = TestClient(app)
        response = client.post(
            f"/api/collaboration/workspaces/{ws.workspace_id}/handoffs",
            json={"to_agent_id": "some-agent", "title": "Human handoff"},
            headers=auth_headers_user,
        )
        assert response.status_code == 403


class TestSaveProjectMemory:
    def test_save_memory_as_agent(self, db_setup, fake_geniffy, auth_headers_agent, test_agent, test_user):
        """Test saving a project memory as an agent."""
        agent, _ = test_agent
        ws = _create_workspace(db_setup, test_user.user_id, "Memory Workspace")
        _add_agent_member(db_setup, ws.id, agent.agent_id)

        client = TestClient(app)
        response = client.post(
            f"/api/collaboration/workspaces/{ws.workspace_id}/memories",
            json={
                "content": "Important knowledge",
                "title": "Knowledge",
                "category": "note",
                "visibility": "shared",
            },
            headers=auth_headers_agent,
        )
        assert response.status_code == 200
        data = response.json()
        assert data.get("id") is not None or data.get("memory_id") is not None

    def test_save_memory_invalid_visibility_fails(self, db_setup, auth_headers_agent, test_agent, test_user):
        """Test saving memory with invalid visibility fails."""
        agent, _ = test_agent
        ws = _create_workspace(db_setup, test_user.user_id, "Bad Visibility Workspace")
        _add_agent_member(db_setup, ws.id, agent.agent_id)

        client = TestClient(app)
        response = client.post(
            f"/api/collaboration/workspaces/{ws.workspace_id}/memories",
            json={
                "content": "Bad visibility",
                "visibility": "invalid",
            },
            headers=auth_headers_agent,
        )
        assert response.status_code == 403


class TestRecordProjectDecision:
    def test_record_decision_as_human(self, db_setup, fake_geniffy, auth_headers_user, test_user, test_agent):
        """Test recording a human-approved decision."""
        agent, _ = test_agent
        ws = _create_workspace(db_setup, test_user.user_id, "Decision Workspace")
        _add_agent_member(db_setup, ws.id, agent.agent_id)

        client = TestClient(app)
        response = client.post(
            f"/api/collaboration/workspaces/{ws.workspace_id}/decisions",
            json={
                "title": "Use PostgreSQL",
                "content": "We decided to use PostgreSQL for the database",
                "proposing_agent_id": agent.agent_id,
            },
            headers=auth_headers_user,
        )
        assert response.status_code == 200
        data = response.json()
        assert data["title"] == "Use PostgreSQL"
        assert data["approved_by"] == test_user.user_id
        assert data["proposing_agent_id"] == agent.agent_id
        assert data.get("memory_id") is not None or data.get("id") is not None

    def test_record_decision_as_agent_fails(self, db_setup, auth_headers_agent, test_agent, test_user):
        """Test that agents cannot record decisions."""
        ws = _create_workspace(db_setup, test_user.user_id, "Agent Decision Workspace")

        client = TestClient(app)
        response = client.post(
            f"/api/collaboration/workspaces/{ws.workspace_id}/decisions",
            json={"title": "Agent decision", "content": "Agent tries to decide"},
            headers=auth_headers_agent,
        )
        assert response.status_code == 403


class TestMessageModelFields:
    def test_message_has_new_fields(self, db_setup, auth_headers_agent, test_agent, test_user):
        """Test that discussion messages have the new collaboration fields."""
        agent, _ = test_agent
        ws = _create_workspace(db_setup, test_user.user_id, "Fields Workspace")
        _add_agent_member(db_setup, ws.id, agent.agent_id)

        factory = db_setup["factory"]
        session = factory()
        try:
            message = DiscussionMessage(
                workspace_id=ws.id,
                author_kind=DiscussionAuthorKind.AGENT,
                author_agent_id=agent.agent_id,
                content="Test message",
                message_type=MessageType.MESSAGE,
                delivery_status=DeliveryStatus.SENT,
            )
            session.add(message)
            session.commit()
            session.refresh(message)

            assert message.recipient_agent_id is None
            assert message.message_type == MessageType.MESSAGE
            assert message.delivery_status == DeliveryStatus.SENT
            assert message.read_at is None
        finally:
            session.close()


class TestHandoffModel:
    def test_handoff_status_transitions(self, db_setup):
        """Test handoff status transition rules."""
        handoff = AiHandoff(
            workspace_id=1,
            from_agent_id="agent-1",
            to_agent_id="agent-2",
            title="Test",
            description="Test",
            status=HandoffStatus.PENDING,
        )
        assert handoff.can_transition_to("accepted")
        assert handoff.can_transition_to("failed")
        assert not handoff.can_transition_to("completed")
        assert not handoff.can_transition_to("blocked")

        handoff.status = HandoffStatus.ACCEPTED
        assert handoff.can_transition_to("in_progress")
        assert not handoff.can_transition_to("completed")
        assert not handoff.can_transition_to("pending")

        handoff.status = HandoffStatus.IN_PROGRESS
        assert handoff.can_transition_to("completed")
        assert handoff.can_transition_to("blocked")

        handoff.status = HandoffStatus.COMPLETED
        assert not handoff.can_transition_to("accepted")
        assert not handoff.can_transition_to("in_progress")

    def test_terminal_statuses(self):
        """Test that terminal statuses cannot transition."""
        from app.models.collaboration import TERMINAL_HANDOFF_STATUSES
        assert HandoffStatus.COMPLETED in TERMINAL_HANDOFF_STATUSES
        assert HandoffStatus.FAILED in TERMINAL_HANDOFF_STATUSES
        assert HandoffStatus.BLOCKED not in TERMINAL_HANDOFF_STATUSES


class TestWorkspaceRolePermissions:
    """Explicitly verify the Phase 1 permission matrix for all four roles."""

    def test_viewer_collaboration_read_only(self, db_setup, test_user, test_agent):
        """VIEWER must have collaboration.read but NOT write/handoff permissions."""
        from app.models.workspace import has_permission, MembershipRole

        assert has_permission(MembershipRole.VIEWER, "collaboration.read") is True
        assert has_permission(MembershipRole.VIEWER, "collaboration.write") is False
        assert has_permission(MembershipRole.VIEWER, "handoff.create") is False
        assert has_permission(MembershipRole.VIEWER, "handoff.complete") is False

    def test_member_collaboration_full(self, db_setup, test_user, test_agent):
        """MEMBER must have collaboration.read/write and handoff.create/complete."""
        from app.models.workspace import has_permission, MembershipRole

        assert has_permission(MembershipRole.MEMBER, "collaboration.read") is True
        assert has_permission(MembershipRole.MEMBER, "collaboration.write") is True
        assert has_permission(MembershipRole.MEMBER, "handoff.create") is True
        assert has_permission(MembershipRole.MEMBER, "handoff.complete") is True

    def test_admin_collaboration_full(self, db_setup, test_user, test_agent):
        """ADMIN must have all collaboration permissions."""
        from app.models.workspace import has_permission, MembershipRole

        assert has_permission(MembershipRole.ADMIN, "collaboration.read") is True
        assert has_permission(MembershipRole.ADMIN, "collaboration.write") is True
        assert has_permission(MembershipRole.ADMIN, "handoff.create") is True
        assert has_permission(MembershipRole.ADMIN, "handoff.complete") is True

    def test_owner_collaboration_full(self, db_setup, test_user, test_agent):
        """OWNER must have all collaboration permissions."""
        from app.models.workspace import has_permission, MembershipRole

        assert has_permission(MembershipRole.OWNER, "collaboration.read") is True
        assert has_permission(MembershipRole.OWNER, "collaboration.write") is True
        assert has_permission(MembershipRole.OWNER, "handoff.create") is True
        assert has_permission(MembershipRole.OWNER, "handoff.complete") is True

    def test_viewer_cannot_send_message(self, db_setup, auth_headers_agent, test_agent, test_user):
        """VIEWER role agent cannot send collaboration messages."""
        agent, _ = test_agent
        ws = _create_workspace(db_setup, test_user.user_id, "ViewerPerm")
        _add_agent_member(db_setup, ws.id, agent.agent_id, role=MembershipRole.VIEWER)

        client = TestClient(app)
        response = client.post(
            f"/api/collaboration/workspaces/{ws.workspace_id}/messages",
            json={"content": "Viewer trying to write"},
            headers=auth_headers_agent,
        )
        assert response.status_code == 403

    def test_viewer_cannot_create_handoff(self, db_setup, auth_headers_agent, test_agent, test_agent2, test_user):
        """VIEWER role agent cannot create handoffs."""
        agent1, _ = test_agent
        agent2, _ = test_agent2
        ws = _create_workspace(db_setup, test_user.user_id, "ViewerHandoffPerm")
        _add_agent_member(db_setup, ws.id, agent1.agent_id, role=MembershipRole.VIEWER)
        _add_agent_member(db_setup, ws.id, agent2.agent_id, role=MembershipRole.MEMBER)

        client = TestClient(app)
        response = client.post(
            f"/api/collaboration/workspaces/{ws.workspace_id}/handoffs",
            json={"to_agent_id": agent2.agent_id, "title": "Viewer handoff"},
            headers=auth_headers_agent,
        )
        assert response.status_code == 403

    def test_member_can_send_and_handoff(self, db_setup, auth_headers_agent, test_agent, test_agent2, test_user):
        """MEMBER role agent can send messages and create handoffs."""
        agent1, _ = test_agent
        agent2, _ = test_agent2
        ws = _create_workspace(db_setup, test_user.user_id, "MemberPerm")
        _add_agent_member(db_setup, ws.id, agent1.agent_id, role=MembershipRole.MEMBER)
        _add_agent_member(db_setup, ws.id, agent2.agent_id, role=MembershipRole.MEMBER)

        client = TestClient(app)
        response = client.post(
            f"/api/collaboration/workspaces/{ws.workspace_id}/messages",
            json={"content": "Member can write"},
            headers=auth_headers_agent,
        )
        assert response.status_code == 200

        response = client.post(
            f"/api/collaboration/workspaces/{ws.workspace_id}/handoffs",
            json={"to_agent_id": agent2.agent_id, "title": "Member handoff"},
            headers=auth_headers_agent,
        )
        assert response.status_code == 200
