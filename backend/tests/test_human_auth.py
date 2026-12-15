"""Tests for human authentication (Task 7)."""

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.db.database import get_db
from app.models.human_user import HumanUser
from app.security import hash_human_password


@pytest.fixture
def test_user(db_setup):
    """Create a test human user."""
    factory = db_setup["factory"]
    session = factory()
    try:
        user = HumanUser(
            user_id="test-user-auth",
            email="test@example.com",
            name="Test User",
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
def auth_headers(test_user, db_setup):
    """Get auth headers for test_user."""
    from app.security import hash_human_password
    # We need to use the client to login
    client = TestClient(app)
    response = client.post("/api/auth/login", json={
        "email": "test@example.com",
        "password": "securepassword123"
    })
    token = response.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


class TestHumanAuth:
    def test_register_human_success(self, db_setup):
        """Test successful human registration."""
        client = TestClient(app)
        response = client.post("/api/auth/register", json={
            "email": "newuser@example.com",
            "name": "New User",
            "password": "securepassword123"
        })
        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "registered"
        assert "access_token" in data
        assert data["user"]["email"] == "newuser@example.com"
        assert data["user"]["name"] == "New User"

    def test_register_duplicate_email(self, db_setup, test_user):
        """Test duplicate email registration fails."""
        client = TestClient(app)
        response = client.post("/api/auth/register", json={
            "email": "test@example.com",
            "name": "Another User",
            "password": "securepassword123"
        })
        assert response.status_code == 409
        assert "already registered" in response.json()["detail"].lower()

    def test_register_invalid_email(self, db_setup):
        """Test registration with invalid email."""
        client = TestClient(app)
        response = client.post("/api/auth/register", json={
            "email": "invalid-email",
            "name": "Test",
            "password": "securepassword123"
        })
        assert response.status_code == 422

    def test_register_short_password(self, db_setup):
        """Test registration with too short password."""
        client = TestClient(app)
        response = client.post("/api/auth/register", json={
            "email": "test@example.com",
            "name": "Test",
            "password": "short"
        })
        assert response.status_code == 422

    def test_login_success(self, db_setup, test_user):
        """Test successful human login."""
        client = TestClient(app)
        response = client.post("/api/auth/login", json={
            "email": "test@example.com",
            "password": "securepassword123"
        })
        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "logged_in"
        assert "access_token" in data
        assert data["user"]["email"] == "test@example.com"

    def test_login_wrong_password(self, db_setup, test_user):
        """Test login with wrong password."""
        client = TestClient(app)
        response = client.post("/api/auth/login", json={
            "email": "test@example.com",
            "password": "wrongpassword"
        })
        assert response.status_code == 401
        assert response.json()["detail"] == "Invalid or missing authentication."

    def test_login_nonexistent_user(self, db_setup):
        """Test login with nonexistent user."""
        client = TestClient(app)
        response = client.post("/api/auth/login", json={
            "email": "nonexistent@example.com",
            "password": "password"
        })
        assert response.status_code == 401

    def test_login_inactive_user(self, db_setup, test_user):
        """Test login with deactivated user."""
        factory = db_setup["factory"]
        session = factory()
        try:
            from app.models.human_user import HumanUser
            user = session.query(HumanUser).filter(HumanUser.user_id == test_user.user_id).first()
            user.active = False
            session.commit()
        finally:
            session.close()
        
        client = TestClient(app)
        response = client.post("/api/auth/login", json={
            "email": "test@example.com",
            "password": "securepassword123"
        })
        assert response.status_code == 401

    def test_logout(self, db_setup, test_user):
        """Test human logout."""
        client = TestClient(app)
        # First login
        login_resp = client.post("/api/auth/login", json={
            "email": "test@example.com",
            "password": "securepassword123"
        })
        token = login_resp.json()["access_token"]
        
        # Then logout
        response = client.post("/api/auth/logout", headers={"Authorization": f"Bearer {token}"})
        assert response.status_code == 200
        assert response.json()["status"] == "logged_out"
        
        # Token should be invalid now
        response = client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
        assert response.status_code == 401

    def test_get_me(self, db_setup, test_user):
        """Test getting current user profile."""
        client = TestClient(app)
        login_resp = client.post("/api/auth/login", json={
            "email": "test@example.com",
            "password": "securepassword123"
        })
        token = login_resp.json()["access_token"]
        
        response = client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
        assert response.status_code == 200
        data = response.json()
        assert data["kind"] == "human"
        assert data["user"]["email"] == "test@example.com"
        assert data["user"]["name"] == "Test User"

    def test_deactivate(self, db_setup, test_user):
        """Test user deactivation."""
        client = TestClient(app)
        login_resp = client.post("/api/auth/login", json={
            "email": "test@example.com",
            "password": "securepassword123"
        })
        token = login_resp.json()["access_token"]
        
        response = client.post("/api/auth/deactivate", headers={"Authorization": f"Bearer {token}"})
        assert response.status_code == 200
        assert response.json()["status"] == "deactivated"
        
        # User should be inactive
        from app.db.database import get_db
        from app.models.human_user import HumanUser
        factory = db_setup["factory"]
        session = factory()
        try:
            user = session.query(HumanUser).filter(HumanUser.user_id == test_user.user_id).first()
            assert user.active is False
        finally:
            session.close()

    def test_login_rate_limiting(self, db_setup, test_user):
        """Test login rate limiting after failed attempts."""
        client = TestClient(app)
        # Make 5 failed attempts
        for _ in range(5):
            client.post("/api/auth/login", json={
                "email": "test@example.com",
                "password": "wrongpassword"
            })
        
        # 6th attempt should be rate limited
        response = client.post("/api/auth/login", json={
            "email": "test@example.com",
            "password": "wrongpassword"
        })
        assert response.status_code == 429
        assert "too many failed login attempts" in response.json()["detail"].lower()
