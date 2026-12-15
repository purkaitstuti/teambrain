import json
import os
import time
from pathlib import Path
from typing import Any
from threading import Lock

DATA_DIR = Path(__file__).resolve().parent / "data"
AGENTS_FILE = DATA_DIR / "agents.json"

DATA_DIR.mkdir(exist_ok=True)

_file_lock = Lock()


def _load_agents() -> dict[str, Any]:
    if not AGENTS_FILE.exists():
        return {}
    try:
        with open(AGENTS_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except (json.JSONDecodeError, OSError):
        return {}


def _save_agents(agents: dict[str, Any]) -> None:
    with _file_lock:
        tmp_file = AGENTS_FILE.with_suffix(".tmp")
        with open(tmp_file, "w", encoding="utf-8") as f:
            json.dump(agents, f, indent=2, ensure_ascii=False)
        tmp_file.replace(AGENTS_FILE)


def create_agent(
    agent_id: str,
    name: str,
    agent_type: str,
    description: str = "",
) -> dict[str, Any]:
    agents = _load_agents()
    if agent_id in agents:
        raise ValueError(f"Agent with ID '{agent_id}' already exists")

    now = time.time()
    agent = {
        "agent_id": agent_id,
        "name": name,
        "type": agent_type,
        "description": description,
        "active": True,
        "created_at": now,
        "updated_at": now,
    }
    agents[agent_id] = agent
    _save_agents(agents)
    return agent


def get_agent(agent_id: str) -> dict[str, Any] | None:
    agents = _load_agents()
    return agents.get(agent_id)


def list_agents(active_only: bool = False) -> list[dict[str, Any]]:
    agents = _load_agents()
    result = list(agents.values())
    if active_only:
        result = [a for a in result if a.get("active", True)]
    result.sort(key=lambda a: a.get("created_at", 0))
    return result


def update_agent(agent_id: str, updates: dict[str, Any]) -> dict[str, Any] | None:
    agents = _load_agents()
    if agent_id not in agents:
        return None

    allowed_fields = {"name", "type", "description", "active"}
    agent = agents[agent_id]
    for key, value in updates.items():
        if key in allowed_fields:
            agent[key] = value
    agent["updated_at"] = time.time()
    _save_agents(agents)
    return agent


def deactivate_agent(agent_id: str) -> bool:
    agents = _load_agents()
    if agent_id not in agents:
        return False
    agents[agent_id]["active"] = False
    agents[agent_id]["updated_at"] = time.time()
    _save_agents(agents)
    return True


def get_agent_labels(agent_id: str) -> dict[str, str] | None:
    """Get labels for agent attribution on memories."""
    agent = get_agent(agent_id)
    if not agent:
        return None
    return {
        "agent_id": agent_id,
        "agent_name": agent["name"],
        "agent_type": agent["type"],
    }