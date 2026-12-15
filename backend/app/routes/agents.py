from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.db.database import get_db
from app.services.agent_service import (
    create_agent,
    deactivate_agent,
    get_agent,
    get_agent_labels,
    list_agents,
    update_agent,
)

router = APIRouter(prefix="/api/agents", tags=["Agents"])


class AgentCreate(BaseModel):
    agent_id: str = Field(min_length=1, max_length=100, pattern="^[a-zA-Z0-9_-]+$")
    name: str = Field(min_length=1, max_length=200)
    type: str = Field(min_length=1, max_length=50)
    description: str = Field(default="", max_length=1000)


class AgentUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    type: str | None = Field(default=None, min_length=1, max_length=50)
    description: str | None = Field(default=None, max_length=1000)
    active: bool | None = None


@router.post("/")
def register_agent(data: AgentCreate, db: Session = Depends(get_db)):
    try:
        agent = create_agent(
            db,
            agent_id=data.agent_id,
            name=data.name,
            agent_type=data.type,
            description=data.description,
        )
        return {
            "status": "created",
            "agent": agent,
        }
    except ValueError as e:
        raise HTTPException(status_code=409, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to create agent: {type(e).__name__}")


@router.get("/")
def list_all(
    active_only: bool = Query(default=False, description="Return only active agents"),
    db: Session = Depends(get_db),
):
    agents = list_agents(db, active_only=active_only)
    return {
        "agents": agents,
        "total": len(agents),
    }


@router.get("/{agent_id}")
def get_one(agent_id: str, db: Session = Depends(get_db)):
    agent = get_agent(db, agent_id)
    if not agent:
        raise HTTPException(status_code=404, detail="Agent not found")
    return agent


@router.patch("/{agent_id}")
def update(agent_id: str, data: AgentUpdate, db: Session = Depends(get_db)):
    updates = data.model_dump(exclude_unset=True)
    if not updates:
        raise HTTPException(status_code=400, detail="No valid fields to update")

    agent = update_agent(db, agent_id, updates)
    if not agent:
        raise HTTPException(status_code=404, detail="Agent not found")
    return {
        "status": "updated",
        "agent": agent,
    }


@router.delete("/{agent_id}")
def deactivate(agent_id: str, db: Session = Depends(get_db)):
    success = deactivate_agent(db, agent_id)
    if not success:
        raise HTTPException(status_code=404, detail="Agent not found")
    return {
        "status": "deactivated",
        "agent_id": agent_id,
    }


@router.get("/{agent_id}/labels")
def get_labels(agent_id: str, db: Session = Depends(get_db)):
    labels = get_agent_labels(db, agent_id)
    if not labels:
        raise HTTPException(status_code=404, detail="Agent not found")
    return {"labels": labels}
