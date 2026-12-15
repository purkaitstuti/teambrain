from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.agent import Agent


def get_by_agent_id(db: Session, agent_id: str) -> Agent | None:
    return db.scalar(select(Agent).where(Agent.agent_id == agent_id))


def get_by_api_key_hash(db: Session, api_key_hash: str) -> Agent | None:
    return db.scalar(select(Agent).where(Agent.api_key_hash == api_key_hash))


def create(db: Session, agent: Agent) -> Agent:
    db.add(agent)
    db.commit()
    db.refresh(agent)
    return agent


def list_agents(db: Session, active_only: bool = False) -> list[Agent]:
    query = select(Agent).order_by(Agent.created_at, Agent.id)
    if active_only:
        query = query.where(Agent.active.is_(True))
    return list(db.scalars(query).all())


def save(db: Session, agent: Agent) -> Agent:
    db.add(agent)
    db.commit()
    db.refresh(agent)
    return agent
