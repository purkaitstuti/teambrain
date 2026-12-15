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
from app.services import geniffy_service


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

    def save_memory(self, text, title=None, labels=None):
        self.save_calls += 1
        if self.fail_save:
            raise RuntimeError("Geniffy unavailable (mocked)")
        return {"source_id": f"hash-{self.save_calls}", "status": "learned"}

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
def db_setup(tmp_path):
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

    def override_get_db():
        session = factory()
        try:
            yield session
        finally:
            session.close()

    app.dependency_overrides[get_db] = override_get_db
    yield {"engine": engine, "factory": factory, "url": url, "db_file": db_file}
    app.dependency_overrides.clear()
    engine.dispose()


@pytest.fixture()
def client(db_setup):
    return TestClient(app)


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
