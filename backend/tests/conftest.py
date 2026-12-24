import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_DIR))

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker

from app.db.base import Base
from app.db.database import get_db
from app.main import app
from app.models.admin_session import AdminSession
from app.security import hash_admin_password, hash_token, reset_login_rate_limit
from app.services import geniffy_service

TEST_ADMIN_USERNAME = "test-admin"
TEST_ADMIN_PASSWORD = "test-admin-password"
TEST_ADMIN_TOKEN = "test-admin-session-token"
TEST_ADMIN_PASSWORD_HASH = hash_admin_password(TEST_ADMIN_PASSWORD, iterations=1000)


class FakeGeniffy:
    def __init__(self):
        self.save_calls = 0
        self.correct_calls = 0
        self.delete_calls = 0
        self.fail_save = False
        self.fail_correct = False
        self.fail_delete = False
        self.search_results = []
        self.context_text = "fake geniffy context"
        self.known_memories = {}
        self.source_texts = {}
        self.sources = {}

    def save_memory(self, text, title=None, labels=None, external_id=None):
        self.save_calls += 1
        if self.fail_save:
            raise RuntimeError("Geniffy unavailable (mocked)")
        source_id = f"hash-{self.save_calls}"
        self.source_texts[source_id] = text
        self.sources[source_id] = dict(id=source_id, external_id=external_id, status="learned")
        return {"source_id": source_id, "status": "learned", "external_id": external_id}

    def correct_memory(self, memory_id, text):
        self.correct_calls += 1
        if self.fail_correct:
            raise RuntimeError("Geniffy correct failed (mocked)")
        return {"id": 9000 + self.correct_calls, "source_id": f"hash-corrected-{self.correct_calls}"}

    def delete_memory(self, memory_id):
        self.delete_calls += 1
        if self.fail_delete:
            raise RuntimeError("Geniffy delete failed (mocked)")
        return {"status": "deleted", "memory_id": memory_id}

    def search_memories(self, query, limit=5, labels=None):
        return list(self.search_results)

    def get_context(self, question, limit=12, agent_labels=None):
        return self.context_text

    def get_memory(self, memory_id):
        if memory_id in self.known_memories:
            return self.known_memories[memory_id]
        raise RuntimeError("404 memory not found")


@pytest.fixture()
def db_setup(tmp_path, monkeypatch):
    from datetime import timedelta

    from app.models.agent import utcnow

    monkeypatch.setenv("TEAMBRAIN_ADMIN_USERNAME", TEST_ADMIN_USERNAME)

    def fake_page(**kwargs):
        provider = getattr(geniffy_service.save_memory, "__self__", None)
        return {"memories": list(reversed(getattr(provider, "store", [])))[:kwargs["limit"]]}

    def fake_source_text(source_id):
        provider = getattr(geniffy_service.save_memory, "__self__", None)
        if provider is not None:
            if source_id in getattr(provider, "source_texts", {}):
                return provider.source_texts[source_id]
            for item in getattr(provider, "store", []):
                if item.get("source", {}).get("id") == source_id:
                    return item["text"]
        raise RuntimeError("Source unavailable in test provider")

    def offline():
        raise RuntimeError("Live Geniffy disabled in tests")

    def source_lookup(**kwargs):
        from geniffy import NotFoundError
        provider = getattr(geniffy_service.save_memory, "__self__", None)
        sources = list(getattr(provider, "sources", {}).values())
        sources.extend(dict(id=i["source"]["id"], external_id=i.get("external_id"), status="learned")
                       for i in getattr(provider, "store", []))
        for source in sources:
            if all(source.get(k) == v for k, v in kwargs.items()):
                return source
        raise NotFoundError("No such test source")

    def replace_source(text, title, labels, external_id):
        provider = geniffy_service.save_memory.__self__
        source = source_lookup(external_id=external_id)
        if hasattr(provider, "source_texts"):
            provider.correct_calls += 1
            if provider.fail_correct:
                raise RuntimeError("Geniffy unavailable")
            provider.source_texts[source["id"]] = text
        else:
            for fact in provider.store:
                if fact["source"]["id"] == source["id"]:
                    fact["text"] = text
        return source

    def delete_source(sid):
        provider = geniffy_service.save_memory.__self__
        if hasattr(provider, "sources"):
            provider.delete_calls += 1
            if provider.fail_delete:
                raise RuntimeError("Geniffy unavailable")
            provider.sources.pop(sid)
            provider.source_texts.pop(sid, None)
        else:
            provider.store = [fact for fact in provider.store if fact["source"]["id"] != sid]

    monkeypatch.setattr(geniffy_service, "get_source_by_external_id", lambda key: source_lookup(external_id=key))
    monkeypatch.setattr(geniffy_service, "get_source", lambda sid: source_lookup(id=sid))
    monkeypatch.setattr(geniffy_service, "submit_source", replace_source)
    monkeypatch.setattr(geniffy_service, "delete_source", delete_source)
    monkeypatch.setattr(geniffy_service, "list_memories", fake_page)
    monkeypatch.setattr(geniffy_service, "get_source_text", fake_source_text)
    monkeypatch.setattr(geniffy_service, "_get_memory_space", offline)
    monkeypatch.setenv("TEAMBRAIN_ADMIN_PASSWORD_HASH", TEST_ADMIN_PASSWORD_HASH)
    monkeypatch.delenv("TEAMBRAIN_ALLOW_UNAUTHENTICATED_DEV", raising=False)
    monkeypatch.delenv("TEAMBRAIN_ADMIN_PASSWORD", raising=False)
    reset_login_rate_limit()
    db_file = tmp_path / "test.db"
    url = f"sqlite:///{db_file}"
    engine = create_engine(url, future=True, connect_args={"check_same_thread": False})

    @event.listens_for(engine, "connect")
    def _enable_foreign_keys(dbapi_connection, connection_record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)

    # Default test principal: a valid administrator session (hashed token).
    session = factory()
    try:
        session.add(
            AdminSession(
                token_hash=hash_token(TEST_ADMIN_TOKEN),
                username=TEST_ADMIN_USERNAME,
                expires_at=utcnow() + timedelta(hours=12),
            )
        )
        session.commit()
    finally:
        session.close()

    def override_get_db():
        session = factory()
        try:
            yield session
        finally:
            session.close()

    app.dependency_overrides[get_db] = override_get_db
    monkeypatch.setenv("DATABASE_URL", url)
    monkeypatch.setattr("app.db.database.get_engine", lambda: engine)
    yield {"engine": engine, "factory": factory, "url": url, "db_file": db_file}
    app.dependency_overrides.clear()
    engine.dispose()


@pytest.fixture()
def client(db_setup):
    return TestClient(app, headers={"Authorization": f"Bearer {TEST_ADMIN_TOKEN}"})


@pytest.fixture()
def raw_client(db_setup):
    """Unauthenticated client (no default Authorization header)."""
    return TestClient(app)


@pytest.fixture()
def agent_client(db_setup):
    """Factory: build a TestClient authenticated as an agent by API key."""

    def _make(api_key):
        return TestClient(app, headers={"Authorization": f"Bearer {api_key}"})

    return _make


@pytest.fixture()
def fake_geniffy(monkeypatch):
    fake = FakeGeniffy()
    monkeypatch.setattr(geniffy_service, "save_memory", fake.save_memory)
    monkeypatch.setattr(geniffy_service, "correct_memory", fake.correct_memory)
    monkeypatch.setattr(geniffy_service, "delete_memory", fake.delete_memory)
    monkeypatch.setattr(geniffy_service, "search_memories", fake.search_memories)
    monkeypatch.setattr(geniffy_service, "get_context", fake.get_context)
    monkeypatch.setattr(geniffy_service, "get_memory", fake.get_memory)
    return fake


@pytest.fixture()
def make_agent(client):
    def _make(agent_id="agent-1", name="Agent One", type="ai"):
        response = client.post(
            "/api/agents/",
            json={"agent_id": agent_id, "name": name, "type": type, "description": ""},
        )
        assert response.status_code == 200, response.text
        return response.json()["agent"]

    return _make


@pytest.fixture()
def make_agent_with_key(client):
    def _make(agent_id="agent-1", name="Agent One", type="ai"):
        response = client.post(
            "/api/agents/",
            json={"agent_id": agent_id, "name": name, "type": type, "description": ""},
        )
        assert response.status_code == 200, response.text
        body = response.json()
        return body["agent"], body["api_key"]

    return _make
