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


class TestGoogleOAuth:
    @staticmethod
    def _make_signed_jwt(private_key, claims, kid="test-kid"):
        import jwt

        return jwt.encode(claims, private_key, algorithm="RS256", headers={"kid": kid})

    def test_google_login_provisions_user_and_links_identity(self, db_setup, monkeypatch):
        """First Google login creates a passwordless HumanUser + OAuthIdentity and returns a session token."""
        from datetime import datetime, timedelta, timezone
        from cryptography.hazmat.primitives.asymmetric import rsa
        from app.models.oauth_identity import OAuthIdentity
        from app import supabase_auth

        private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        public_key = private_key.public_key()

        monkeypatch.setenv("SUPABASE_URL", "https://example.supabase.co")

        class _FakeSigningKey:
            key = public_key

        class _FakeJWKClient:
            def get_signing_key_from_jwt(self, token):
                return _FakeSigningKey()

        monkeypatch.setattr(supabase_auth, "_jwks_client_for_url", lambda url: _FakeJWKClient())

        now = datetime.now(timezone.utc)
        token_jwt = self._make_signed_jwt(
            private_key,
            {
                "sub": "supa-google-sub-123",
                "email": "Alice.Dev@gmail.com",
                "aud": "authenticated",
                "iss": "https://example.supabase.co/auth/v1",
                "iat": int(now.timestamp()),
                "exp": int((now + timedelta(minutes=10)).timestamp()),
                "app_metadata": {"provider": "google", "providers": ["google"]},
                "user_metadata": {"full_name": "Alice Dev", "email_verified": True},
            },
        )

        client = TestClient(app)
        resp = client.post("/api/auth/google", json={"access_token": token_jwt})
        assert resp.status_code == 200, resp.text
        data = resp.json()
        assert data["status"] == "logged_in"
        assert data["token_type"] == "bearer"
        assert data["user"]["email"] == "alice.dev@gmail.com"
        assert data["user"]["name"] == "Alice Dev"
        tb_token = data["access_token"]

        # Returned TeamBrain session token works for human endpoints
        me = client.get("/api/auth/me", headers={"Authorization": f"Bearer {tb_token}"})
        assert me.status_code == 200
        assert me.json()["user"]["user_id"] == data["user"]["user_id"]

        # Password login fails cleanly on passwordless OAuth user
        pw_resp = client.post("/api/auth/login", json={
            "email": "alice.dev@gmail.com",
            "password": "any-password",
        })
        assert pw_resp.status_code == 401

        # Second login with same sub reuses the same HumanUser and OAuthIdentity
        resp2 = client.post("/api/auth/google", json={"access_token": token_jwt})
        assert resp2.status_code == 200
        assert resp2.json()["user"]["user_id"] == data["user"]["user_id"]

        session = db_setup["factory"]()
        try:
            users = session.query(HumanUser).filter(HumanUser.email == "alice.dev@gmail.com").all()
            assert len(users) == 1
            assert users[0].password_hash is None
            identities = session.query(OAuthIdentity).filter(OAuthIdentity.human_user_id == users[0].user_id).all()
            assert len(identities) == 1
            assert identities[0].provider == "google"
            assert identities[0].provider_user_id == "supa-google-sub-123"
        finally:
            session.close()

    def test_google_login_links_existing_email_user(self, db_setup, test_user, monkeypatch):
        """Google login with matching email links OAuthIdentity to the existing HumanUser."""
        from app.models.oauth_identity import OAuthIdentity
        from app.routes import human_auth

        monkeypatch.setattr(
            human_auth,
            "verify_supabase_token",
            lambda token: {
                "sub": "supa-existing-sub",
                "email": "test@example.com",
                "app_metadata": {"provider": "google", "providers": ["google"]},
                "user_metadata": {"full_name": "Test User", "email_verified": True},
            },
        )

        client = TestClient(app)
        resp = client.post("/api/auth/google", json={"access_token": "fake-jwt"})
        assert resp.status_code == 200
        assert resp.json()["user"]["user_id"] == test_user.user_id

        session = db_setup["factory"]()
        try:
            oauth = session.query(OAuthIdentity).filter(OAuthIdentity.provider_user_id == "supa-existing-sub").one()
            assert oauth.human_user_id == test_user.user_id
        finally:
            session.close()

    def test_google_login_rejects_deactivated_user(self, db_setup, test_user, monkeypatch):
        from app.routes import human_auth

        session = db_setup["factory"]()
        try:
            u = session.query(HumanUser).filter(HumanUser.user_id == test_user.user_id).one()
            u.active = False
            session.commit()
        finally:
            session.close()

        monkeypatch.setattr(
            human_auth,
            "verify_supabase_token",
            lambda token: {
                "sub": "supa-deactivated-sub",
                "email": "test@example.com",
                "app_metadata": {"provider": "google", "providers": ["google"]},
                "user_metadata": {"email_verified": True},
            },
        )

        client = TestClient(app)
        resp = client.post("/api/auth/google", json={"access_token": "fake-jwt"})
        assert resp.status_code == 401

    def test_google_login_rejects_invalid_and_non_google_tokens(self, db_setup, monkeypatch):
        from app.routes import human_auth
        from app.supabase_auth import SupabaseConfigError, SupabaseTokenError

        client = TestClient(app)

        def _raise_config(_token):
            raise SupabaseConfigError("SUPABASE_URL is not configured")

        monkeypatch.setattr(human_auth, "verify_supabase_token", _raise_config)
        assert client.post("/api/auth/google", json={"access_token": "x"}).status_code == 503

        def _raise_invalid(_token):
            raise SupabaseTokenError("Invalid token")

        monkeypatch.setattr(human_auth, "verify_supabase_token", _raise_invalid)
        assert client.post("/api/auth/google", json={"access_token": "x"}).status_code == 401

        monkeypatch.setattr(
            human_auth,
            "verify_supabase_token",
            lambda _token: {
                "sub": "sub-email-only",
                "email": "user@example.com",
                "app_metadata": {"provider": "email", "providers": ["email"]},
            },
        )
        assert client.post("/api/auth/google", json={"access_token": "x"}).status_code == 401

        monkeypatch.setattr(
            human_auth,
            "verify_supabase_token",
            lambda _token: {
                "sub": "sub-unverified",
                "email": "user@example.com",
                "app_metadata": {"provider": "google", "providers": ["google"]},
                "user_metadata": {"email_verified": False},
            },
        )
        assert client.post("/api/auth/google", json={"access_token": "x"}).status_code == 401

        monkeypatch.setattr(
            human_auth,
            "verify_supabase_token",
            lambda _token: {
                "sub": "sub-no-email",
                "app_metadata": {"provider": "google", "providers": ["google"]},
            },
        )
        assert client.post("/api/auth/google", json={"access_token": "x"}).status_code == 400

    def test_google_login_hs256_fallback_via_supabase_user_api(self, db_setup, monkeypatch):
        """HS256 Supabase tokens verify cleanly via Supabase Auth /auth/v1/user when no JWT secret is set."""
        import jwt
        from app import supabase_auth

        monkeypatch.setenv("SUPABASE_URL", "https://example.supabase.co")
        monkeypatch.setenv("VITE_SUPABASE_PUBLISHABLE_KEY", "sb_publishable_test_key")
        monkeypatch.delenv("SUPABASE_JWT_SECRET", raising=False)

        hs_token = jwt.encode({"sub": "supa-hs-sub"}, "some-secret", algorithm="HS256")

        class _FakeResp:
            status_code = 200

            def json(self):
                return {
                    "id": "supa-hs-sub",
                    "email": "hsuser@gmail.com",
                    "email_confirmed_at": "2026-12-16T00:00:00Z",
                    "app_metadata": {"provider": "google", "providers": ["google"]},
                    "user_metadata": {"full_name": "HS User", "email_verified": True},
                }

        monkeypatch.setattr(supabase_auth.httpx, "get", lambda *args, **kwargs: _FakeResp())

        client = TestClient(app)
        resp = client.post("/api/auth/google", json={"access_token": hs_token})
        assert resp.status_code == 200, resp.text
        data = resp.json()
        assert data["user"]["email"] == "hsuser@gmail.com"
        assert data["user"]["name"] == "HS User"
