from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.db.database import get_db
from app.security import Principal, get_principal, require_admin
from app.services.agent_service import (
    create_agent,
    deactivate_agent,
    get_agent,
    get_agent_labels,
    issue_api_key,
    list_agents,
    revoke_api_key,
    rotate_api_key,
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
def register_agent(
    data: AgentCreate,
    db: Session = Depends(get_db),
    principal: Principal = Depends(require_admin),
):
    try:
        agent = create_agent(
            db,
            agent_id=data.agent_id,
            name=data.name,
            agent_type=data.type,
            description=data.description,
        )
        issued = issue_api_key(db, data.agent_id)
        return {
            "status": "created",
            "agent": issued[0] if issued else agent,
            # Shown exactly once, at issuance. Only the hash is stored.
            "api_key": issued[1] if issued else None,
        }
    except ValueError as e:
        raise HTTPException(status_code=409, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to create agent: {type(e).__name__}")


@router.get("/")
def list_all(
    active_only: bool = Query(default=False, description="Return only active agents"),
    db: Session = Depends(get_db),
    principal: Principal = Depends(require_admin),
):
    agents = list_agents(db, active_only=active_only)
    return {
        "agents": agents,
        "total": len(agents),
    }


def _require_self_or_admin(principal: Principal, agent_id: str) -> None:
    if principal.can_administer:
        return
    if principal.agent_id == agent_id:
        return
    raise HTTPException(status_code=403, detail="Agents may only access their own profile.")


@router.get("/{agent_id}")
def get_one(
    agent_id: str,
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_principal),
):
    _require_self_or_admin(principal, agent_id)
    agent = get_agent(db, agent_id)
    if not agent:
        raise HTTPException(status_code=404, detail="Agent not found")
    return agent


@router.patch("/{agent_id}")
def update(
    agent_id: str,
    data: AgentUpdate,
    db: Session = Depends(get_db),
    principal: Principal = Depends(require_admin),
):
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
def deactivate(
    agent_id: str,
    db: Session = Depends(get_db),
    principal: Principal = Depends(require_admin),
):
    success = deactivate_agent(db, agent_id)
    if not success:
        raise HTTPException(status_code=404, detail="Agent not found")
    return {
        "status": "deactivated",
        "agent_id": agent_id,
    }


@router.get("/{agent_id}/labels")
def get_labels(
    agent_id: str,
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_principal),
):
    _require_self_or_admin(principal, agent_id)
    labels = get_agent_labels(db, agent_id)
    if not labels:
        raise HTTPException(status_code=404, detail="Agent not found")
    return {"labels": labels}


@router.post("/{agent_id}/rotate-api-key")
def rotate_key(
    agent_id: str,
    db: Session = Depends(get_db),
    principal: Principal = Depends(require_admin),
):
    issued = rotate_api_key(db, agent_id)
    if issued is None:
        raise HTTPException(status_code=404, detail="Agent not found")
    return {
        "status": "rotated",
        "agent": issued[0],
        # Shown exactly once; the previous key stops working immediately.
        "api_key": issued[1],
    }


@router.post("/{agent_id}/revoke-api-key")
def revoke_key(
    agent_id: str,
    db: Session = Depends(get_db),
    principal: Principal = Depends(require_admin),
):
    agent = revoke_api_key(db, agent_id)
    if agent is None:
        raise HTTPException(status_code=404, detail="Agent not found")
    return {
        "status": "revoked",
        "agent": agent,
    }
