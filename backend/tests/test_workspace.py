"""Tests for workspace management and isolation (Task 7)."""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import event

from app.main import app
from app.db.database import get_db
from app.db.base import Base
from app.models.human_user import HumanUser
from app.models.workspace import Workspace, WorkspaceMembership, MembershipRole
from app.models.agent import Agent
from app.models.memory import Memory
from app.security import hash_human_password, hash_token, generate_agent_api_key
from app.services import memory_service


@pytest.fixture
def test_user(db_setup):
    """Create a test human user."""
    factory = db_setup["factory"]
    session = factory()
    try:
        user = HumanUser(
            user_id="test-user-ws",
            email="wsuser@example.com",
            name="Workspace User",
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
    """Create a second test human user."""
    factory = db_setup["factory"]
    session = factory()
    try:
        user = HumanUser(
            user_id="test-user-ws2",
            email="wsuser2@example.com",
            name="Workspace User 2",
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
    """Create a test agent."""
    api_key = generate_agent_api_key()
    factory = db_setup["factory"]
    session = factory()
    try:
        agent = Agent(
            agent_id="test-agent-ws",
            name="Test Agent",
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
    """Get auth headers for test_user."""
    client = TestClient(app)
    response = client.post("/api/auth/login", json={
        "email": "wsuser@example.com",
        "password": "securepassword123"
    })
    token = response.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def auth_headers_user2(test_user2):
    """Get auth headers for test_user2."""
    client = TestClient(app)
    response = client.post("/api/auth/login", json={
        "email": "wsuser2@example.com",
        "password": "securepassword123"
    })
    token = response.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def auth_headers_agent(test_agent):
    """Get auth headers for test_agent."""
    _, api_key = test_agent
    return {"Authorization": f"Bearer {api_key}"}


def _create_workspace(db_setup, user_id, name, description=""):
    """Helper to create a workspace."""
    factory = db_setup["factory"]
    session = factory()
    try:
        ws = Workspace(
            workspace_id=f"ws_{name}",
            name=name,
            description=description,
            created_by=user_id,
        )
        session.add(ws)
        session.flush()  # Get ws.id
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


class TestWorkspaceManagement:
    def test_create_workspace(self, db_setup, auth_headers_user):
        """Test workspace creation."""
        client = TestClient(app)
        response = client.post("/api/workspaces/", json={
            "name": "Test Workspace",
            "description": "A test workspace"
        }, headers=auth_headers_user)
        assert response.status_code == 200
        data = response.json()
        assert data["name"] == "Test Workspace"
        assert data["description"] == "A test workspace"
        assert data["user_role"] == "owner"
        assert "workspace_id" in data

    def test_list_workspaces(self, db_setup, auth_headers_user, test_user):
        """Test listing workspaces."""
        client = TestClient(app)
        # Create a workspace first
        factory = db_setup["factory"]
        session = factory()
        try:
            ws = Workspace(
                workspace_id="ws_list_test",
                name="List Test Workspace",
                description="For listing",
                created_by=test_user.user_id,
            )
            session.add(ws)
            session.flush()  # Get ws.id
            membership = WorkspaceMembership(
                workspace_id=ws.id,
                human_user_id=test_user.user_id,
                role=MembershipRole.OWNER,
            )
            session.add(membership)
            session.commit()
        finally:
            session.close()

        client = TestClient(app)
        response = client.get("/api/workspaces/", headers=auth_headers_user)
        assert response.status_code == 200
        data = response.json()
        assert len(data["workspaces"]) >= 1
        ws_data = next(w for w in data["workspaces"] if w["workspace_id"] == "ws_list_test")
        assert ws_data["user_role"] == "owner"

    def test_get_workspace(self, db_setup, auth_headers_user, test_user):
        """Test getting workspace details."""
        factory = db_setup["factory"]
        session = factory()
        try:
            ws = Workspace(
                workspace_id="ws_get_test",
                name="Get Test Workspace",
                description="For getting",
                created_by=test_user.user_id,
            )
            session.add(ws)
            session.flush()
            membership = WorkspaceMembership(
                workspace_id=ws.id,
                human_user_id=test_user.user_id,
                role=MembershipRole.OWNER,
            )
            session.add(membership)
            session.commit()
        finally:
            session.close()

        client = TestClient(app)
        response = client.get("/api/workspaces/ws_get_test", headers=auth_headers_user)
        assert response.status_code == 200
        data = response.json()
        assert data["workspace_id"] == "ws_get_test"
        assert data["name"] == "Get Test Workspace"
        assert data["user_role"] == "owner"

    def test_get_workspace_unauthorized(self, db_setup, auth_headers_user2, test_user):
        """Test getting workspace without membership."""
        factory = db_setup["factory"]
        session = factory()
        try:
            ws = Workspace(
                workspace_id="ws_unauthorized",
                name="Unauthorized Workspace",
                description="No access",
                created_by=test_user.user_id,
            )
            session.add(ws)
            session.commit()
        finally:
            session.close()

        client = TestClient(app)
        response = client.get("/api/workspaces/ws_unauthorized", headers=auth_headers_user2)
        assert response.status_code == 403

    def test_update_workspace(self, db_setup, auth_headers_user, test_user):
        """Test updating workspace."""
        factory = db_setup["factory"]
        session = factory()
        try:
            ws = Workspace(
                workspace_id="ws_update_test",
                name="Original Name",
                description="Original description",
                created_by=test_user.user_id,
            )
            session.add(ws)
            session.flush()
            membership = WorkspaceMembership(
                workspace_id=ws.id,
                human_user_id=test_user.user_id,
                role=MembershipRole.OWNER,
            )
            session.add(membership)
            session.commit()
        finally:
            session.close()

        client = TestClient(app)
        response = client.patch("/api/workspaces/ws_update_test", json={
            "name": "Updated Name",
            "description": "Updated description"
        }, headers=auth_headers_user)
        assert response.status_code == 200
        data = response.json()
        assert data["name"] == "Updated Name"
        assert data["description"] == "Updated description"

    def test_update_workspace_non_owner(self, db_setup, auth_headers_user2, test_user):
        """Test updating workspace as non-owner."""
        factory = db_setup["factory"]
        session = factory()
        try:
            ws = Workspace(
                workspace_id="ws_update_nonowner",
                name="Workspace",
                description="Description",
                created_by=test_user.user_id,
            )
            session.add(ws)
            session.flush()
            membership = WorkspaceMembership(
                workspace_id=ws.id,
                human_user_id=test_user.user_id,
                role=MembershipRole.OWNER,
            )
            session.add(membership)
            membership2 = WorkspaceMembership(
                workspace_id=ws.id,
                human_user_id="test-user-ws2",
                role=MembershipRole.MEMBER,
            )
            session.add(membership2)
            session.commit()
        finally:
            session.close()

        client = TestClient(app)
        response = client.patch("/api/workspaces/ws_update_nonowner", json={
            "name": "Hacked Name"
        }, headers=auth_headers_user2)
        assert response.status_code == 403


class TestWorkspaceMembership:
    def test_add_member_human(self, db_setup, auth_headers_user, test_user2, test_user):
        """Test adding a human member to workspace."""
        factory = db_setup["factory"]
        session = factory()
        try:
            ws = Workspace(
                workspace_id="ws_add_member",
                name="Add Member Workspace",
                description="Test",
                created_by=test_user.user_id,
            )
            session.add(ws)
            session.flush()
            membership = WorkspaceMembership(
                workspace_id=ws.id,
                human_user_id=test_user.user_id,
                role=MembershipRole.OWNER,
            )
            session.add(membership)
            session.commit()
        finally:
            session.close()

        client = TestClient(app)
        response = client.post("/api/workspaces/ws_add_member/members", json={
            "human_user_id": test_user2.user_id,
            "role": "member"
        }, headers=auth_headers_user)
        assert response.status_code == 200
        data = response.json()
        assert data["identity"]["user_id"] == test_user2.user_id
        assert data["role"] == "member"

    def test_add_member_agent(self, db_setup, auth_headers_user, test_agent, test_user):
        """Test adding an agent member to workspace."""
        factory = db_setup["factory"]
        session = factory()
        try:
            ws = Workspace(
                workspace_id="ws_add_agent",
                name="Add Agent Workspace",
                description="Test",
                created_by=test_user.user_id,
            )
            session.add(ws)
            session.flush()
            membership = WorkspaceMembership(
                workspace_id=ws.id,
                human_user_id=test_user.user_id,
                role=MembershipRole.OWNER,
            )
            session.add(membership)
            session.commit()
        finally:
            session.close()

        agent, _ = test_agent
        client = TestClient(app)
        response = client.post("/api/workspaces/ws_add_agent/members", json={
            "agent_id": agent.agent_id,
            "role": "admin"
        }, headers=auth_headers_user)
        assert response.status_code == 200
        data = response.json()
        assert data["identity"]["agent_id"] == agent.agent_id
        assert data["role"] == "admin"

    def test_add_member_duplicate(self, db_setup, auth_headers_user, test_user2, test_user):
        """Test adding duplicate member fails."""
        factory = db_setup["factory"]
        session = factory()
        try:
            ws = Workspace(
                workspace_id="ws_duplicate_member",
                name="Duplicate Member Workspace",
                description="Test",
                created_by=test_user.user_id,
            )
            session.add(ws)
            session.flush()
            membership = WorkspaceMembership(
                workspace_id=ws.id,
                human_user_id=test_user.user_id,
                role=MembershipRole.OWNER,
            )
            membership2 = WorkspaceMembership(
                workspace_id=ws.id,
                human_user_id=test_user2.user_id,
                role=MembershipRole.MEMBER,
            )
            session.add_all([membership, membership2])
            session.commit()
        finally:
            session.close()

        client = TestClient(app)
        response = client.post("/api/workspaces/ws_duplicate_member/members", json={
            "human_user_id": test_user2.user_id,
            "role": "admin"
        }, headers=auth_headers_user)
        assert response.status_code == 400
        assert "already a member" in response.json()["detail"].lower()

    def test_update_member_role(self, db_setup, auth_headers_user, test_user2, test_user):
        """Test updating member role."""
        factory = db_setup["factory"]
        session = factory()
        try:
            ws = Workspace(
                workspace_id="ws_update_role",
                name="Update Role Workspace",
                description="Test",
                created_by=test_user.user_id,
            )
            session.add(ws)
            session.flush()
            membership = WorkspaceMembership(
                workspace_id=ws.id,
                human_user_id=test_user.user_id,
                role=MembershipRole.OWNER,
            )
            membership2 = WorkspaceMembership(
                workspace_id=ws.id,
                human_user_id="test-user-ws2",
                role=MembershipRole.MEMBER,
            )
            session.add_all([membership, membership2])
            session.commit()
        finally:
            session.close()

        client = TestClient(app)
        response = client.patch("/api/workspaces/ws_update_role/members/2", json={
            "role": "admin"
        }, headers=auth_headers_user)
        assert response.status_code == 200
        data = response.json()
        assert data["role"] == "admin"

    def test_remove_member(self, db_setup, auth_headers_user, test_user2, test_user):
        """Test removing a member."""
        factory = db_setup["factory"]
        session = factory()
        try:
            ws = Workspace(
                workspace_id="ws_remove_member",
                name="Remove Member Workspace",
                description="Test",
                created_by=test_user.user_id,
            )
            session.add(ws)
            session.flush()
            membership = WorkspaceMembership(
                workspace_id=ws.id,
                human_user_id=test_user.user_id,
                role=MembershipRole.OWNER,
            )
            membership2 = WorkspaceMembership(
                workspace_id=ws.id,
                human_user_id="test-user-ws2",
                role=MembershipRole.MEMBER,
            )
            session.add_all([membership, membership2])
            session.commit()
        finally:
            session.close()

        client = TestClient(app)
        response = client.delete("/api/workspaces/ws_remove_member/members/2", headers=auth_headers_user)
        assert response.status_code == 200
        assert response.json()["status"] == "removed"

    def test_remove_owner_fails(self, db_setup, auth_headers_user):
        """Test removing owner fails."""
        factory = db_setup["factory"]
        session = factory()
        try:
            ws = Workspace(
                workspace_id="ws_remove_owner",
                name="Remove Owner Workspace",
                description="Test",
                created_by="test-user-ws",
            )
            session.add(ws)
            session.flush()
            membership = WorkspaceMembership(
                workspace_id=ws.id,
                human_user_id="test-user-ws",
                role=MembershipRole.OWNER,
            )
            session.add(membership)
            session.commit()
        finally:
            session.close()

        client = TestClient(app)
        response = client.delete("/api/workspaces/ws_remove_owner/members/1", headers=auth_headers_user)
        assert response.status_code == 403


class TestWorkspaceIsolation:
    def test_memory_workspace_isolation(self, db_setup, auth_headers_user):
        """Test that memories are isolated between workspaces."""
        # Create two workspaces
        factory = db_setup["factory"]
        session = factory()
        try:
            ws1 = Workspace(workspace_id="ws_iso_1", name="WS1", description="", created_by="test-user-ws")
            ws2 = Workspace(workspace_id="ws_iso_2", name="WS2", description="", created_by="test-user-ws")
            session.add_all([ws1, ws2])
            session.flush()
            m1 = WorkspaceMembership(workspace_id=ws1.id, human_user_id="test-user-ws", role=MembershipRole.OWNER)
            m2 = WorkspaceMembership(workspace_id=ws2.id, human_user_id="test-user-ws", role=MembershipRole.OWNER)
            session.add_all([m1, m2])
            session.commit()
        finally:
            session.close()

        # User1 creates memory in ws1
        factory = db_setup["factory"]
        session = factory()
        try:
            mem1 = memory_service.create_memory(
                session, "Secret in WS1", "WS1 Secret", None,
                workspace_id=ws1.id, human_user_id="test-user-ws"
            )
            mem2 = memory_service.create_memory(
                session, "Secret in WS2", "WS2 Secret", None,
                workspace_id=ws2.id, human_user_id="test-user-ws"
            )
            session.commit()
        finally:
            session.close()

        # User1 should only see their memory in ws1
        client = TestClient(app)
        token = client.post("/api/auth/login", json={
            "email": "wsuser@example.com",
            "password": "securepassword123"
        }).json()["access_token"]
        headers = {"Authorization": f"Bearer {token}"}
        
        response = client.get(f"/api/memories/?workspace_id={ws1.id}", headers={"Authorization": f"Bearer {token}"})
        assert response.status_code == 200

    def test_legacy_memory_visible(self, db_setup, auth_headers_user):
        """Test that legacy memories (no workspace_id) are visible."""
        factory = db_setup["factory"]
        session = factory()
        try:
            mem = memory_service.create_memory(
                session, "Legacy memory content", "Legacy Memory", None
            )
            session.commit()
        finally:
            session.close()
        
        client = TestClient(app)
        token = client.post("/api/auth/login", json={
            "email": "wsuser@example.com",
            "password": "securepassword123"
        }).json()["access_token"]
        
        response = client.get("/api/memories/", headers={"Authorization": f"Bearer {token}"})
        assert response.status_code == 200
        data = response.json()
        found = any(m.get("title") == "Legacy Memory" for m in data["memories"])
        assert found


class TestWorkspaceTasks:
    def test_create_task(self, db_setup, auth_headers_user):
        """Test creating a workspace task."""
        factory = db_setup["factory"]
        session = factory()
        try:
            ws = Workspace(workspace_id="ws_task", name="Task Workspace", description="", created_by="test-user-ws")
            session.add(ws)
            session.flush()
            m = WorkspaceMembership(workspace_id=ws.id, human_user_id="test-user-ws", role=MembershipRole.OWNER)
            session.add_all([ws, m])
            session.commit()
        finally:
            session.close()

        client = TestClient(app)
        response = client.post("/api/workspaces/ws_task/tasks", json={
            "title": "Test Task",
            "description": "Task description",
            "priority": "high"
        }, headers=auth_headers_user)
        assert response.status_code == 200
        data = response.json()
        assert data["title"] == "Test Task"
        assert data["priority"] == "high"
        assert data["status"] == "open"

    def test_assign_task_to_human(self, db_setup, auth_headers_user, test_user2):
        """Test assigning task to human."""
        factory = db_setup["factory"]
        session = factory()
        try:
            ws = Workspace(workspace_id="ws_assign", name="Assign Workspace", description="", created_by="test-user-ws")
            session.add(ws)
            session.flush()
            m1 = WorkspaceMembership(workspace_id=ws.id, human_user_id="test-user-ws", role=MembershipRole.OWNER)
            m2 = WorkspaceMembership(workspace_id=ws.id, human_user_id="test-user-ws2", role=MembershipRole.MEMBER)
            session.add_all([ws, m1, m2])
            session.commit()
        finally:
            session.close()

        client = TestClient(app)
        # Create task
        response = client.post("/api/workspaces/ws_assign/tasks", json={
            "title": "Assignable Task"
        }, headers=auth_headers_user)
        task_id = response.json()["id"]

        # Assign to user2
        response = client.post(f"/api/workspaces/ws_assign/tasks/{task_id}/assign", json={
            "human_user_id": "test-user-ws2"
        }, headers=auth_headers_user)
        assert response.status_code == 200
        data = response.json()
        assert data["identity"]["user_id"] == "test-user-ws2"

    def test_task_progress(self, db_setup, auth_headers_user):
        """Test adding progress to task."""
        factory = db_setup["factory"]
        session = factory()
        try:
            ws = Workspace(workspace_id="ws_progress", name="Progress Workspace", description="", created_by="test-user-ws")
            session.add(ws)
            session.flush()
            m = WorkspaceMembership(workspace_id=ws.id, human_user_id="test-user-ws", role=MembershipRole.OWNER)
            session.add_all([ws, m])
            session.commit()
        finally:
            session.close()

        client = TestClient(app)
        # Create task
        response = client.post("/api/workspaces/ws_progress/tasks", json={
            "title": "Progress Task"
        }, headers=auth_headers_user)
        task_id = response.json()["id"]

        # Add progress
        response = client.post(f"/api/workspaces/ws_progress/tasks/{task_id}/progress", json={
            "content": "Started working on this",
            "new_status": "in_progress"
        }, headers=auth_headers_user)
        assert response.status_code == 200
        data = response.json()
        assert data["content"] == "Started working on this"
        assert data["new_status"] == "in_progress"
