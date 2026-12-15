"""Tests for discussions and notifications (Task 7)."""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import event

from app.main import app
from app.db.database import get_db
from app.db.base import Base
from app.models.human_user import HumanUser
from app.models.workspace import Workspace, WorkspaceMembership, MembershipRole
from app.models.discussion import DiscussionMessage
from app.models.notification import Notification, NotificationType
from app.models.memory import Memory
from app.services import memory_service
from app.security import hash_human_password


@pytest.fixture
def test_user(db_setup):
    user = HumanUser(
        user_id="disc-user-1",
        email="discuser1@example.com",
        name="Discussion User 1",
        password_hash=hash_human_password("securepassword123"),
        active=True,
    )
    factory = db_setup["factory"]
    session = factory()
    try:
        session.add(user)
        session.commit()
        session.refresh(user)
        return user
    finally:
        session.close()


@pytest.fixture
def test_user2(db_setup):
    user = HumanUser(
        user_id="disc-user-2",
        email="discuser2@example.com",
        name="Discussion User 2",
        password_hash=hash_human_password("securepassword123"),
        active=True,
    )
    factory = db_setup["factory"]
    session = factory()
    try:
        session.add(user)
        session.commit()
        session.refresh(user)
        return user
    finally:
        session.close()


@pytest.fixture
def workspace(db_setup, test_user, test_user2):
    factory = db_setup["factory"]
    session = factory()
    try:
        ws = Workspace(workspace_id="ws_disc", name="Discussion Workspace", description="", created_by="disc-user-1")
        session.add(ws)
        session.flush()
        m1 = WorkspaceMembership(workspace_id=ws.id, human_user_id="disc-user-1", role=MembershipRole.OWNER)
        m2 = WorkspaceMembership(workspace_id=ws.id, human_user_id="disc-user-2", role=MembershipRole.MEMBER)
        session.add_all([ws, m1, m2])
        session.commit()
        session.refresh(ws)
        return ws
    finally:
        session.close()


@pytest.fixture
def auth_headers_user(test_user):
    client = TestClient(app)
    response = client.post("/api/auth/login", json={
        "email": "discuser1@example.com",
        "password": "securepassword123"
    })
    token = response.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def auth_headers_user2(test_user2):
    client = TestClient(app)
    response = client.post("/api/auth/login", json={
        "email": "discuser2@example.com",
        "password": "securepassword123"
    })
    token = response.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


class TestDiscussions:
    def test_post_discussion(self, db_setup, auth_headers_user, workspace):
        """Test posting a discussion message."""
        client = TestClient(app)
        response = client.post("/api/workspaces/ws_disc/discussions", json={
            "content": "Hello, this is a discussion post!",
        }, headers=auth_headers_user)
        assert response.status_code == 200
        data = response.json()
        assert data["content"] == "Hello, this is a discussion post!"
        assert data["author"]["kind"] == "human"
        assert data["author"]["name"] == "Discussion User 1"

    def test_reply_to_discussion(self, db_setup, auth_headers_user, auth_headers_user2, workspace):
        """Test replying to a discussion."""
        client = TestClient(app)
        # User1 posts
        response = client.post("/api/workspaces/ws_disc/discussions", json={
            "content": "Original post"
        }, headers=auth_headers_user)
        parent_id = response.json()["id"]

        # User2 replies
        response = client.post("/api/workspaces/ws_disc/discussions", json={
            "content": "This is a reply",
            "thread_id": parent_id
        }, headers=auth_headers_user2)
        assert response.status_code == 200
        data = response.json()
        assert data["content"] == "This is a reply"
        assert data["thread_id"] == parent_id

    def test_list_discussions(self, db_setup, auth_headers_user, workspace):
        """Test listing discussions."""
        client = TestClient(app)
        factory = db_setup["factory"]
        session = factory()
        try:
            msg1 = DiscussionMessage(
                workspace_id=workspace.id,
                author_kind="human",
                author_human_user_id="disc-user-1",
                content="Message 1",
            )
            msg2 = DiscussionMessage(
                workspace_id=workspace.id,
                author_kind="human",
                author_human_user_id="disc-user-2",
                content="Message 2",
            )
            session.add_all([msg1, msg2])
            session.commit()
        finally:
            session.close()

        client = TestClient(app)
        response = client.get("/api/workspaces/ws_disc/discussions", headers=auth_headers_user)
        assert response.status_code == 200
        data = response.json()
        assert len(data["messages"]) >= 2

    def test_list_discussions_with_thread(self, db_setup, auth_headers_user, workspace):
        """Test listing replies to a thread."""
        client = TestClient(app)
        factory = db_setup["factory"]
        session = factory()
        try:
            msg1 = DiscussionMessage(
                workspace_id=workspace.id,
                author_kind="human",
                author_human_user_id="disc-user-1",
                content="Parent message",
            )
            session.add(msg1)
            session.flush()
            
            msg2 = DiscussionMessage(
                workspace_id=workspace.id,
                thread_id=msg1.id,
                author_kind="human",
                author_human_user_id="disc-user-2",
                content="Reply to parent",
            )
            session.add(msg2)
            session.commit()
        finally:
            session.close()

        client = TestClient(app)
        # List top-level messages
        response = client.get("/api/workspaces/ws_disc/discussions", headers=auth_headers_user)
        assert response.status_code == 200
        data = response.json()
        assert any(m["id"] == msg1.id for m in data["messages"])

        # List replies
        response = client.get(f"/api/workspaces/ws_disc/discussions?thread_id={msg1.id}", headers=auth_headers_user)
        assert response.status_code == 200
        data = response.json()
        assert len(data["messages"]) >= 1
        assert data["messages"][0]["thread_id"] == msg1.id

    def test_update_discussion(self, db_setup, auth_headers_user, workspace):
        """Test updating own discussion message."""
        client = TestClient(app)
        factory = db_setup["factory"]
        session = factory()
        try:
            msg = DiscussionMessage(
                workspace_id=workspace.id,
                author_kind="human",
                author_human_user_id="disc-user-1",
                content="Original content",
            )
            session.add(msg)
            session.commit()
            session.refresh(msg)
            msg_id = msg.id
        finally:
            session.close()

        client = TestClient(app)
        response = client.patch(f"/api/workspaces/ws_disc/discussions/{msg_id}", json={
            "content": "Updated content"
        }, headers=auth_headers_user)
        assert response.status_code == 200
        data = response.json()
        assert data["content"] == "Updated content"
        assert data["edited_at"] is not None

    def test_update_discussion_unauthorized(self, db_setup, auth_headers_user2, workspace):
        """Test updating another user's message fails."""
        client = TestClient(app)
        factory = db_setup["factory"]
        session = factory()
        try:
            msg = DiscussionMessage(
                workspace_id=workspace.id,
                author_kind="human",
                author_human_user_id="disc-user-1",
                content="Original content",
            )
            session.add(msg)
            session.commit()
            session.refresh(msg)
            msg_id = msg.id
        finally:
            session.close()

        client = TestClient(app)
        response = client.patch(f"/api/workspaces/ws_disc/discussions/{msg_id}", json={
            "content": "Hacked content"
        }, headers=auth_headers_user2)
        assert response.status_code == 403

    def test_delete_discussion(self, db_setup, auth_headers_user, workspace):
        """Test deleting own discussion message."""
        client = TestClient(app)
        factory = db_setup["factory"]
        session = factory()
        try:
            msg = DiscussionMessage(
                workspace_id=workspace.id,
                author_kind="human",
                author_human_user_id="disc-user-1",
                content="To be deleted",
            )
            session.add(msg)
            session.commit()
            session.refresh(msg)
            msg_id = msg.id
        finally:
            session.close()

        client = TestClient(app)
        response = client.delete(f"/api/workspaces/ws_disc/discussions/{msg_id}", headers=auth_headers_user)
        assert response.status_code == 200
        assert response.json()["status"] == "deleted"

        # Message should be soft-deleted
        factory = db_setup["factory"]
        session = factory()
        try:
            from app.models.discussion import DiscussionMessage as DM
            msg = session.query(DM).filter(DM.id == msg_id).first()
            assert msg.deleted_at is not None
        finally:
            session.close()

    def test_discussion_with_memory_reference(self, db_setup, auth_headers_user, workspace):
        """Test posting discussion with memory reference."""
        client = TestClient(app)
        factory = db_setup["factory"]
        session = factory()
        try:
            mem = memory_service.create_memory(
                session, "Referenced memory content", "Referenced Memory", None,
                workspace_id=workspace.id, human_user_id="disc-user-1"
            )
            session.commit()
            mem_id = mem["id"]
        finally:
            session.close()

        client = TestClient(app)
        response = client.post("/api/workspaces/ws_disc/discussions", json={
            "content": "Discussion about the memory",
            "referenced_memory_id": mem_id
        }, headers=auth_headers_user)
        assert response.status_code == 200
        data = response.json()
        assert data["referenced_memory_id"] == mem_id

    def test_discussion_cross_workspace_memory_fails(self, db_setup, auth_headers_user, workspace):
        """Test referencing memory from another workspace fails."""
        from app.models.workspace import Workspace as WS, WorkspaceMembership as WM, MembershipRole as MR
        
        client = TestClient(app)
        factory = db_setup["factory"]
        session = factory()
        try:
            # Create another workspace
            ws2 = WS(workspace_id="ws_disc_2", name="Other Workspace", description="", created_by="disc-user-1")
            session.add(ws2)
            session.flush()
            m = WM(workspace_id=ws2.id, human_user_id="disc-user-1", role=MR.OWNER)
            session.add_all([ws2, m])
            session.commit()
            
            # Create memory in ws2
            mem = memory_service.create_memory(
                session, "Other workspace memory", "Other Memory", None,
                workspace_id=ws2.id, human_user_id="disc-user-1"
            )
            session.commit()
            mem_id = mem["id"]
        finally:
            session.close()

        client = TestClient(app)
        # Try to reference it in ws1 discussion - should fail
        response = client.post("/api/workspaces/ws_disc/discussions", json={
            "content": "Discussion about other workspace memory",
            "referenced_memory_id": mem_id
        }, headers=auth_headers_user)
        assert response.status_code == 403


class TestNotifications:
    def test_list_notifications(self, db_setup, auth_headers_user, workspace):
        """Test listing notifications."""
        client = TestClient(app)
        factory = db_setup["factory"]
        session = factory()
        try:
            notif = Notification(
                workspace_id=workspace.id,
                human_user_id="disc-user-1",
                type=NotificationType.MEMORY_CREATED,
                title="New Memory",
                message="A new memory was created",
                dedupe_key="test_dedupe_1",
            )
            session.add(notif)
            session.commit()
        finally:
            session.close()

        client = TestClient(app)
        response = client.get("/api/workspaces/ws_disc/notifications", headers=auth_headers_user)
        assert response.status_code == 200
        data = response.json()
        assert len(data["notifications"]) >= 1
        assert data["notifications"][0]["type"] == "memory_created"

    def test_mark_notifications_read(self, db_setup, auth_headers_user, workspace):
        """Test marking notifications as read."""
        client = TestClient(app)
        factory = db_setup["factory"]
        session = factory()
        try:
            notif1 = Notification(
                workspace_id=workspace.id,
                human_user_id="disc-user-1",
                type=NotificationType.MEMORY_CREATED,
                title="Memory 1",
                message="Message 1",
                dedupe_key="test_read_1",
            )
            notif2 = Notification(
                workspace_id=workspace.id,
                human_user_id="disc-user-1",
                type=NotificationType.MESSAGE_POSTED,
                title="Message 1",
                message="Message 2",
                dedupe_key="test_read_2",
            )
            session.add_all([notif1, notif2])
            session.commit()
            session.refresh(notif1)
            session.refresh(notif2)
            notif1_id, notif2_id = notif1.id, notif2.id
        finally:
            session.close()

        client = TestClient(app)
        response = client.post("/api/workspaces/ws_disc/notifications/read", json={
            "notification_ids": [notif1_id, notif2_id]
        }, headers=auth_headers_user)
        assert response.status_code == 200
        assert response.json()["marked_read"] == 2

        # Verify they're marked read
        factory = db_setup["factory"]
        session = factory()
        try:
            from app.models.notification import Notification as NotifModel
            n1 = session.query(NotifModel).filter(NotifModel.id == notif1_id).first()
            n2 = session.query(NotifModel).filter(NotifModel.id == notif2_id).first()
            assert n1.read_at is not None
            assert n2.read_at is not None
        finally:
            session.close()

    def test_unread_count(self, db_setup, auth_headers_user, workspace):
        """Test unread notification count."""
        from datetime import datetime, timezone
        
        client = TestClient(app)
        factory = db_setup["factory"]
        session = factory()
        try:
            notif1 = Notification(
                workspace_id=workspace.id,
                human_user_id="disc-user-1",
                type=NotificationType.MEMORY_CREATED,
                title="Memory 1",
                message="Message 1",
                dedupe_key="unread_1",
            )
            notif2 = Notification(
                workspace_id=workspace.id,
                human_user_id="disc-user-1",
                type=NotificationType.MESSAGE_POSTED,
                title="Message 1",
                message="Message 2",
                dedupe_key="unread_2",
            )
            notif3 = Notification(
                workspace_id=workspace.id,
                human_user_id="disc-user-1",
                type=NotificationType.TASK_CREATED,
                title="Task 1",
                message="Task created",
                dedupe_key="read_1",
            )
            # Mark one as read
            notif3.read_at = datetime.now(timezone.utc)
            session.add_all([notif1, notif2, notif3])
            session.commit()
        finally:
            session.close()

        client = TestClient(app)
        response = client.get("/api/workspaces/ws_disc/notifications", headers=auth_headers_user)
        assert response.status_code == 200
        data = response.json()
        assert data["unread_count"] == 2

    def test_notifications_deduplication(self, db_setup, auth_headers_user, workspace):
        """Test notification deduplication."""
        from app.services.notification_service import create_notification
        
        client = TestClient(app)
        factory = db_setup["factory"]
        session = factory()
        try:
            # Create same notification twice
            notif1 = create_notification(
                session, workspace.id, recipient_human_user_id="disc-user-1",
                event_type=NotificationType.MEMORY_CREATED,
                title="Test Title", message="Test Message",
            )
            notif2 = create_notification(
                session, workspace.id, recipient_human_user_id="disc-user-1",
                event_type=NotificationType.MEMORY_CREATED,
                title="Test Title", message="Test Message",
            )
            assert notif1 is not None
            assert notif2 is None
            session.commit()
        finally:
            session.close()

        # Should only have one notification
        factory = db_setup["factory"]
        session = factory()
        try:
            from app.models.notification import Notification as NotifModel
            count = session.query(NotifModel).filter(NotifModel.human_user_id == "disc-user-1").count()
            assert count == 1
        finally:
            session.close()


class TestActivityFeed:
    def test_list_activity(self, db_setup, auth_headers_user, workspace):
        """Test listing workspace activity."""
        client = TestClient(app)
        factory = db_setup["factory"]
        session = factory()
        try:
            from app.models.notification import ActivityEvent
            event = ActivityEvent(
                workspace_id=workspace.id,
                type="memory_created",
                actor_kind="human",
                actor_human_user_id="disc-user-1",
                title="New Memory",
                description="A memory was created",
            )
            session.add(event)
            session.commit()
        finally:
            session.close()

        client = TestClient(app)
        response = client.get("/api/workspaces/ws_disc/activity", headers=auth_headers_user)
        assert response.status_code == 200
        data = response.json()
        assert len(data["activity"]) >= 1
        assert data["activity"][0]["type"] == "memory_created"


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
