from datetime import datetime, timezone
from typing import Any

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.agent import Agent
from app.repositories import agent_repository


def _epoch(value: datetime | None) -> float | None:
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.timestamp()


def agent_to_dict(agent: Agent) -> dict[str, Any]:
    return {
        "agent_id": agent.agent_id,
        "name": agent.name,
        "type": agent.type,
        "description": agent.description or "",
        "active": bool(agent.active),
        "created_at": _epoch(agent.created_at),
        "updated_at": _epoch(agent.updated_at),
    }


def create_agent(
    db: Session,
    agent_id: str,
    name: str,
    agent_type: str,
    description: str = "",
) -> dict[str, Any]:
    if agent_repository.get_by_agent_id(db, agent_id) is not None:
        raise ValueError(f"Agent with ID '{agent_id}' already exists")
    agent = Agent(
        agent_id=agent_id,
        name=name,
        type=agent_type,
        description=description or "",
        active=True,
    )
    try:
        agent_repository.create(db, agent)
    except IntegrityError as exc:
        db.rollback()
        raise ValueError(f"Agent with ID '{agent_id}' already exists") from exc
    return agent_to_dict(agent)


def get_agent(db: Session, agent_id: str) -> dict[str, Any] | None:
    agent = agent_repository.get_by_agent_id(db, agent_id)
    return agent_to_dict(agent) if agent else None


def get_agent_record(db: Session, agent_id: str) -> Agent | None:
    return agent_repository.get_by_agent_id(db, agent_id)


def list_agents(db: Session, active_only: bool = False) -> list[dict[str, Any]]:
    return [agent_to_dict(agent) for agent in agent_repository.list_agents(db, active_only)]


def update_agent(db: Session, agent_id: str, updates: dict[str, Any]) -> dict[str, Any] | None:
    agent = agent_repository.get_by_agent_id(db, agent_id)
    if agent is None:
        return None
    allowed_fields = {"name", "type", "description", "active"}
    for key, value in updates.items():
        if key in allowed_fields:
            setattr(agent, key, value)
    agent_repository.save(db, agent)
    return agent_to_dict(agent)


def deactivate_agent(db: Session, agent_id: str) -> bool:
    agent = agent_repository.get_by_agent_id(db, agent_id)
    if agent is None:
        return False
    agent.active = False
    agent_repository.save(db, agent)
    return True


def get_agent_labels(db: Session, agent_id: str) -> dict[str, str] | None:
    agent = agent_repository.get_by_agent_id(db, agent_id)
    if agent is None:
        return None
    return {
        "agent_id": agent.agent_id,
        "agent_name": agent.name,
        "agent_type": agent.type,
    }
