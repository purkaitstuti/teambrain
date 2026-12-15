import importlib.util
import json
from pathlib import Path

from fastapi.testclient import TestClient

from app.main import app

BACKEND_DIR = Path(__file__).resolve().parents[1]


def _load_migration_module():
    path = BACKEND_DIR / "scripts" / "migrate_agents_json.py"
    spec = importlib.util.spec_from_file_location("migrate_agents_json", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_agent_registration_and_duplicate_rejection(client, make_agent):
    agent = make_agent()
    assert agent["agent_id"] == "agent-1"
    assert agent["active"] is True

    response = client.post(
        "/api/agents/",
        json={"agent_id": "agent-1", "name": "Duplicate", "type": "ai", "description": ""},
    )
    assert response.status_code == 409


def test_agent_listing_retrieval_update_deactivation(client, make_agent):
    make_agent("agent-a", "Agent A")
    make_agent("agent-b", "Agent B", type="human")

    response = client.get("/api/agents/")
    assert response.status_code == 200
    assert response.json()["total"] == 2

    response = client.get("/api/agents/agent-a")
    assert response.json()["name"] == "Agent A"

    response = client.get("/api/agents/missing")
    assert response.status_code == 404

    response = client.patch("/api/agents/agent-a", json={"name": "Agent A2"})
    assert response.status_code == 200
    assert response.json()["agent"]["name"] == "Agent A2"

    response = client.get("/api/agents/agent-a/labels")
    assert response.json()["labels"] == {
        "agent_id": "agent-a",
        "agent_name": "Agent A2",
        "agent_type": "ai",
    }

    response = client.delete("/api/agents/agent-b")
    assert response.status_code == 200

    response = client.get("/api/agents/?active_only=true")
    ids = [a["agent_id"] for a in response.json()["agents"]]
    assert ids == ["agent-a"]


def test_agent_persistence_across_restarts(db_setup, client, make_agent):
    make_agent("persisted-agent", "Persisted Agent")
    assert app.dependency_overrides

    restarted_client = TestClient(app)
    restarted_client.headers.update(client.headers)
    response = restarted_client.get("/api/agents/persisted-agent")
    assert response.status_code == 200
    assert response.json()["name"] == "Persisted Agent"


def test_json_migration_is_idempotent_and_validates(db_setup, client, tmp_path):
    module = _load_migration_module()
    factory = db_setup["factory"]

    agents_file = tmp_path / "agents.json"
    agents_file.write_text(
        json.dumps(
            {
                "agents": [
                    {
                        "agent_id": "legacy-1",
                        "name": "Legacy One",
                        "type": "ai",
                        "description": "from json",
                        "active": True,
                        "created_at": 1700000000.0,
                        "updated_at": 1700000100.0,
                    },
                    {"agent_id": "bad type!", "name": "Bad", "type": "ai"},
                    {"agent_id": "legacy-2", "type": "robot"},
                    {"agent_id": "legacy-3", "name": "Bad Type", "type": "robot"},
                ]
            }
        ),
        encoding="utf-8",
    )

    first = module.run_migration(factory, agents_file)
    assert first["imported"] == 1
    assert first["skipped_duplicates"] == 0
    assert len(first["rejected"]) == 3

    second = module.run_migration(factory, agents_file)
    assert second["imported"] == 0
    assert second["skipped_duplicates"] == 1
    assert len(second["rejected"]) == 3

    response = client.get("/api/agents/legacy-1")
    assert response.status_code == 200
    assert response.json()["created_at"] == 1700000000.0

    assert agents_file.exists()
