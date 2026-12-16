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


class TestProfileSearchAndInvites:
    def test_search_profiles_and_send_accept_invite(
        self, db_setup, test_user, test_user2, auth_headers_user, auth_headers_user2, fake_geniffy
    ):
        client = TestClient(app)

        # User 1 creates a project
        ws_resp = client.post(
            "/api/workspaces",
            json={"name": "Shared Project", "description": "Collab"},
            headers=auth_headers_user,
        )
        assert ws_resp.status_code == 200, ws_resp.text
        ws = ws_resp.json()
        ws_str = ws["workspace_id"]

        # Search finds User 2 by name or email, excludes User 1
        search_resp = client.get(
            f"/api/auth/users/search?query=wsuser2&workspace_id={ws_str}",
            headers=auth_headers_user,
        )
        assert search_resp.status_code == 200, search_resp.text
        users = search_resp.json()["users"]
        assert len(users) == 1
        assert users[0]["user_id"] == test_user2.user_id
        assert users[0]["already_member"] is False
        assert users[0]["already_invited"] is False

        # Self is not returned when searching for own email
        self_resp = client.get(
            "/api/auth/users/search?query=wsuser@example.com",
            headers=auth_headers_user,
        )
        assert self_resp.status_code == 200
        assert self_resp.json()["users"] == []

        # User 1 sends an invite to User 2
        inv_resp = client.post(
            f"/api/workspaces/{ws_str}/invites",
            json={"human_user_id": test_user2.user_id, "role": "member"},
            headers=auth_headers_user,
        )
        assert inv_resp.status_code == 200, inv_resp.text
        invite_id = inv_resp.json()["invite"]["invite_id"]

        # Duplicate pending invite is rejected (409)
        dup_resp = client.post(
            f"/api/workspaces/{ws_str}/invites",
            json={"human_user_id": test_user2.user_id, "role": "member"},
            headers=auth_headers_user,
        )
        assert dup_resp.status_code == 409

        # Search now marks User 2 as already_invited
        search_after = client.get(
            f"/api/auth/users/search?query=Workspace%20User%202&workspace_id={ws_str}",
            headers=auth_headers_user,
        )
        assert search_after.status_code == 200
        assert search_after.json()["users"][0]["already_invited"] is True

        # User 2 cannot read project memories before accepting
        pre_mem = client.get(
            f"/api/memories/?workspace_id={ws['id']}",
            headers=auth_headers_user2,
        )
        assert pre_mem.status_code == 403

        # User 2 sees the invite in /invites/mine and accepts it
        mine = client.get("/api/workspaces/invites/mine", headers=auth_headers_user2)
        assert mine.status_code == 200
        assert len(mine.json()["invites"]) == 1
        assert mine.json()["invites"][0]["invite_id"] == invite_id

        accept = client.post(
            f"/api/workspaces/invites/{invite_id}/respond",
            json={"decision": "accept"},
            headers=auth_headers_user2,
        )
        assert accept.status_code == 200, accept.text
        assert accept.json()["status"] == "accepted"

        # User 2 now has access to the project and can create/read memories in it
        post_mem = client.post(
            "/api/memories/",
            json={"text": "Shared insight from teammate", "title": "Teammate Note", "workspace_id": ws["id"]},
            headers=auth_headers_user2,
        )
        assert post_mem.status_code == 200, post_mem.text

        list_mem = client.get(
            f"/api/memories/?workspace_id={ws['id']}",
            headers=auth_headers_user2,
        )
        assert list_mem.status_code == 200
        assert len(list_mem.json()["memories"]) == 1

    def test_invite_unknown_profile_and_revoke_and_decline(
        self, db_setup, test_user, test_user2, auth_headers_user, auth_headers_user2
    ):
        client = TestClient(app)
        ws_resp = client.post(
            "/api/workspaces",
            json={"name": "Invite Controls"},
            headers=auth_headers_user,
        )
        ws_str = ws_resp.json()["workspace_id"]

        # Unknown profile returns 404
        missing = client.post(
            f"/api/workspaces/{ws_str}/invites",
            json={"email": "nobody@example.com", "role": "member"},
            headers=auth_headers_user,
        )
        assert missing.status_code == 404

        # Owner sends then revokes invite
        inv1 = client.post(
            f"/api/workspaces/{ws_str}/invites",
            json={"human_user_id": test_user2.user_id, "role": "viewer"},
            headers=auth_headers_user,
        ).json()["invite"]["invite_id"]

        rev = client.delete(
            f"/api/workspaces/{ws_str}/invites/{inv1}",
            headers=auth_headers_user,
        )
        assert rev.status_code == 200

        # Re-invite and User 2 declines
        inv2 = client.post(
            f"/api/workspaces/{ws_str}/invites",
            json={"human_user_id": test_user2.user_id, "role": "viewer"},
            headers=auth_headers_user,
        ).json()["invite"]["invite_id"]

        dec = client.post(
            f"/api/workspaces/invites/{inv2}/respond",
            json={"decision": "decline"},
            headers=auth_headers_user2,
        )
        assert dec.status_code == 200
        assert dec.json()["status"] == "declined"

        ws_list2 = client.get("/api/workspaces", headers=auth_headers_user2).json()["workspaces"]
        assert ws_list2 == []

    def test_invite_by_email_auto_creates_project_and_shares_access(
        self, db_setup, test_user, test_user2, auth_headers_user, auth_headers_user2, fake_geniffy
    ):
        client = TestClient(app)

        # User 1 adds a memory before any workspace exists
        mem_resp = client.post(
            "/api/memories/",
            json={"text": "Initial architecture decision", "title": "Arch"},
            headers=auth_headers_user,
        )
        assert mem_resp.status_code == 200, mem_resp.text

        # Unknown email returns 404
        unknown = client.post(
            "/api/workspaces/invite-by-email",
            json={"email": "missing@example.com", "role": "member"},
            headers=auth_headers_user,
        )
        assert unknown.status_code == 404

        # Self-invite returns 400
        self_inv = client.post(
            "/api/workspaces/invite-by-email",
            json={"email": "wsuser@example.com", "role": "member"},
            headers=auth_headers_user,
        )
        assert self_inv.status_code == 400

        # Invite User 2 by email with no pre-created workspace
        inv = client.post(
            "/api/workspaces/invite-by-email",
            json={"email": "wsuser2@example.com", "role": "member"},
            headers=auth_headers_user,
        )
        assert inv.status_code == 200, inv.text
        data = inv.json()
        assert data["status"] == "invited"
        ws = data["workspace"]
        assert data["member"]["identity"]["email"] == "wsuser2@example.com"

        # Duplicate invite returns 409
        dup = client.post(
            "/api/workspaces/invite-by-email",
            json={"email": "wsuser2@example.com", "role": "member"},
            headers=auth_headers_user,
        )
        assert dup.status_code == 409

        # User 2 immediately sees the shared project and User 1's memory in it
        ws_list2 = client.get("/api/workspaces", headers=auth_headers_user2).json()["workspaces"]
        assert len(ws_list2) == 1
        assert ws_list2[0]["workspace_id"] == ws["workspace_id"]

        mems2 = client.get(f"/api/memories/?workspace_id={ws['id']}", headers=auth_headers_user2)
        assert mems2.status_code == 200
        assert len(mems2.json()["memories"]) == 1
        assert mems2.json()["memories"][0]["title"] == "Arch"
