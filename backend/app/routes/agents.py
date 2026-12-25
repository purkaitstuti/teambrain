import secrets

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.db.database import get_db
from app.models.workspace import MembershipRole
from app.security import Principal, get_principal, require_admin, require_human
from app.services import workspace_service
from app.services.agent_service import (
    create_agent,
    deactivate_agent,
    get_agent,
    get_agent_labels,
    get_agent_record,
    issue_api_key,
    list_agents,
    list_agents_for_principal,
    revoke_api_key,
    rotate_api_key,
    update_agent,
)

router = APIRouter(prefix="/api/agents", tags=["Agents"])


class AgentCreate(BaseModel):
    agent_id: str = Field(min_length=1, max_length=100, pattern="^[a-zA-Z0-9_-]+$")
    name: str = Field(min_length=1, max_length=200)
    type: str = Field(min_length=1, max_length=50)
    platform: str = Field(default="custom", max_length=50)
    owner_human_user_id: str | None = Field(default=None, max_length=100)
    description: str = Field(default="", max_length=1000)


class MyAgentConnect(BaseModel):
    agent_id: str | None = Field(default=None, min_length=1, max_length=100, pattern="^[a-zA-Z0-9_-]+$")
    name: str = Field(min_length=1, max_length=200)
    platform: str = Field(default="chatgpt", max_length=50)
    type: str = Field(default="ai", max_length=50)
    description: str = Field(default="", max_length=1000)
    workspace_ids: list[int] = Field(default_factory=list)


class AgentWorkspaceAttach(BaseModel):
    workspace_id: int
    role: str = Field(default="member", pattern="^(admin|member|viewer)$")


class AgentUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    type: str | None = Field(default=None, min_length=1, max_length=50)
    platform: str | None = Field(default=None, min_length=1, max_length=50)
    owner_human_user_id: str | None = Field(default=None, max_length=100)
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
            platform=data.platform,
            owner_human_user_id=data.owner_human_user_id,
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


@router.get("/connected")
def list_connected(
    active_only: bool = Query(default=False),
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_principal),
):
    """List agents visible to the authenticated user, agent, or administrator."""
    agents = list_agents_for_principal(db, principal, active_only=active_only)
    return {"agents": agents, "total": len(agents)}


@router.post("/my")
def connect_my_agent(
    data: MyAgentConnect,
    db: Session = Depends(get_db),
    principal: Principal = Depends(require_human),
):
    """Allow an authenticated human user to connect their own AI agent
    (ChatGPT, Claude, Antigravity, etc.), associate workspace access, and
    receive a one-time API key."""
    human_user_id = principal.human_user_id
    slug = (data.platform or "agent").strip().lower().replace(" ", "-")[:24]
    agent_id = data.agent_id or f"{slug}-{secrets.token_hex(4)}"

    # Verify the user has knowledge.create permission in each requested workspace
    for ws_id in data.workspace_ids:
        try:
            workspace_service.require_workspace_access(
                db, ws_id, human_user_id=human_user_id, permission="knowledge.create"
            )
        except workspace_service.WorkspacePermissionError as exc:
            raise HTTPException(
                status_code=403,
                detail=f"Cannot grant workspace {ws_id} access: {exc}",
            ) from exc

    try:
        agent = create_agent(
            db,
            agent_id=agent_id,
            name=data.name,
            agent_type=data.type,
            description=data.description,
            platform=data.platform,
            owner_human_user_id=human_user_id,
        )
        issued = issue_api_key(db, agent_id)
        for ws_id in data.workspace_ids:
            try:
                workspace_service.attach_owned_agent(
                    db,
                    ws_id,
                    owner_human_user_id=human_user_id,
                    agent_id=agent_id,
                    role=MembershipRole.MEMBER,
                )
            except ValueError:
                pass
        updated = get_agent(db, agent_id) or (issued[0] if issued else agent)
        return {
            "status": "connected",
            "agent": updated,
            "api_key": issued[1] if issued else None,
        }
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


def _require_owned_agent(db: Session, principal: Principal, agent_id: str) -> None:
    record = get_agent_record(db, agent_id)
    if record is None:
        raise HTTPException(status_code=404, detail="Agent not found")
    if principal.can_administer:
        return
    if principal.is_human and record.owner_human_user_id == principal.human_user_id:
        return
    raise HTTPException(status_code=403, detail="Only the owning user or an administrator may manage this agent.")


@router.post("/my/{agent_id}/rotate-api-key")
def rotate_my_key(
    agent_id: str,
    db: Session = Depends(get_db),
    principal: Principal = Depends(require_human),
):
    _require_owned_agent(db, principal, agent_id)
    issued = rotate_api_key(db, agent_id)
    if issued is None:
        raise HTTPException(status_code=404, detail="Agent not found")
    return {
        "status": "rotated",
        "agent": get_agent(db, agent_id) or issued[0],
        "api_key": issued[1],
    }


@router.post("/my/{agent_id}/revoke-api-key")
def revoke_my_key(
    agent_id: str,
    db: Session = Depends(get_db),
    principal: Principal = Depends(require_human),
):
    _require_owned_agent(db, principal, agent_id)
    agent = revoke_api_key(db, agent_id)
    if agent is None:
        raise HTTPException(status_code=404, detail="Agent not found")
    return {"status": "revoked", "agent": get_agent(db, agent_id) or agent}


@router.post("/my/{agent_id}/workspaces")
def attach_my_agent_workspace(
    agent_id: str,
    data: AgentWorkspaceAttach,
    db: Session = Depends(get_db),
    principal: Principal = Depends(require_human),
):
    _require_owned_agent(db, principal, agent_id)
    role_map = {
        "admin": MembershipRole.ADMIN,
        "member": MembershipRole.MEMBER,
        "viewer": MembershipRole.VIEWER,
    }
    try:
        workspace_service.attach_owned_agent(
            db,
            data.workspace_id,
            owner_human_user_id=principal.human_user_id,
            agent_id=agent_id,
            role=role_map[data.role],
        )
    except workspace_service.WorkspacePermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return {"status": "attached", "agent": get_agent(db, agent_id)}


@router.delete("/my/{agent_id}/workspaces/{workspace_id}")
def detach_my_agent_workspace(
    agent_id: str,
    workspace_id: int,
    db: Session = Depends(get_db),
    principal: Principal = Depends(require_human),
):
    _require_owned_agent(db, principal, agent_id)
    deleted = (
        db.query(WorkspaceMembership)
        .filter(
            WorkspaceMembership.workspace_id == workspace_id,
            WorkspaceMembership.agent_id == agent_id,
        )
        .delete(synchronize_session=False)
    )
    db.commit()
    if not deleted:
        raise HTTPException(status_code=404, detail="Agent is not a member of this workspace")
    return {"status": "detached", "agent": get_agent(db, agent_id)}


@router.delete("/my/{agent_id}")
def delete_my_agent(
    agent_id: str,
    db: Session = Depends(get_db),
    principal: Principal = Depends(require_human),
):
    _require_owned_agent(db, principal, agent_id)
    success = deactivate_agent(db, agent_id)
    if not success:
        raise HTTPException(status_code=404, detail="Agent not found")
    return {"status": "deactivated", "agent_id": agent_id}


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
