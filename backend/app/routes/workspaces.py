"""Workspace management and membership endpoints."""

from sqlalchemy import select
from fastapi import APIRouter, Depends, Header, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db.database import get_db
from app.models.human_user import HumanUser
from app.models.workspace import MembershipRole, Workspace, WorkspaceMembership, WorkspaceStatus, has_permission
from app.security import Principal, get_principal, require_human
from app.services import idempotency_service
from app.services.workspace_service import (
    WorkspaceNotFoundError,
    WorkspacePermissionError,
    add_member,
    change_member_role,
    create_workspace,
    get_membership,
    get_workspace,
    get_workspace_by_id,
    get_user_memberships,
    get_workspace_members,
    remove_member,
    require_workspace_access,
)

router = APIRouter(prefix="/api/workspaces", tags=["Workspaces"])


class WorkspaceCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    description: str = Field(default="", max_length=5000)


class WorkspaceUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=5000)
    status: WorkspaceStatus | None = None


class MembershipCreate(BaseModel):
    human_user_id: str | None = None
    agent_id: str | None = None
    role: MembershipRole = MembershipRole.MEMBER


class MembershipUpdate(BaseModel):
    role: MembershipRole


def _workspace_to_dict(workspace: Workspace) -> dict:
    return {
        "id": workspace.id,
        "workspace_id": workspace.workspace_id,
        "name": workspace.name,
        "description": workspace.description,
        "created_by": workspace.created_by,
        "status": workspace.status,
        "created_at": workspace.created_at.timestamp() if workspace.created_at else None,
        "updated_at": workspace.updated_at.timestamp() if workspace.updated_at else None,
    }


def _membership_to_dict(membership: WorkspaceMembership, db: Session) -> dict:
    identity = {}
    if membership.human_user_id:
        user = db.scalar(select(HumanUser).where(HumanUser.user_id == membership.human_user_id))
        if user:
            identity = {"kind": "human", "user_id": user.user_id, "email": user.email, "name": user.name}
    elif membership.agent_id:
        from app.repositories import agent_repository
        agent = agent_repository.get_by_agent_id(db, membership.agent_id)
        if agent:
            identity = {"kind": "agent", "agent_id": agent.agent_id, "name": agent.name, "type": agent.type}
    return {
        "id": membership.id,
        "workspace_id": membership.workspace_id,
        "role": membership.role,
        "joined_at": membership.joined_at.timestamp() if membership.joined_at else None,
        "identity": identity,
    }


@router.post("")
def create_workspace_endpoint(
    data: WorkspaceCreate,
    principal: Principal = Depends(require_human),
    db: Session = Depends(get_db),
):
    workspace = create_workspace(db, data.name, data.description, principal.human.user_id)
    result = _workspace_to_dict(workspace)
    result["user_role"] = "owner"
    return result


@router.get("")
def list_workspaces(
    principal: Principal = Depends(require_human),
    db: Session = Depends(get_db),
):
    """List workspaces the current human user is a member of."""
    memberships = get_user_memberships(db, principal.human.user_id)
    workspaces = []
    for m in memberships:
        ws = get_workspace(db, m.workspace_id)
        if ws:
            d = _workspace_to_dict(ws)
            d["user_role"] = m.role
            workspaces.append(d)
    return {"workspaces": workspaces}


@router.get("/{workspace_id_str}")
def get_workspace_endpoint(
    workspace_id_str: str,
    principal: Principal = Depends(require_human),
    db: Session = Depends(get_db),
):
    workspace = get_workspace_by_id(db, workspace_id_str)
    if workspace is None:
        raise HTTPException(status_code=404, detail="Workspace not found.")

    try:
        membership = require_workspace_access(db, workspace.id, human_user_id=principal.human.user_id)
    except WorkspacePermissionError:
        raise HTTPException(status_code=403, detail="Not a member of this workspace.")

    result = _workspace_to_dict(workspace)
    result["user_role"] = membership.role
    return result


@router.patch("/{workspace_id_str}")
def update_workspace(
    workspace_id_str: str,
    data: WorkspaceUpdate,
    principal: Principal = Depends(require_human),
    db: Session = Depends(get_db),
):
    workspace = get_workspace_by_id(db, workspace_id_str)
    if workspace is None:
        raise HTTPException(status_code=404, detail="Workspace not found.")

    try:
        membership = require_workspace_access(db, workspace.id, human_user_id=principal.human.user_id, permission="workspace.settings")
    except WorkspacePermissionError:
        raise HTTPException(status_code=403, detail="Insufficient permissions.")

    if data.name is not None:
        workspace.name = data.name
    if data.description is not None:
        workspace.description = data.description
    if data.status is not None:
        if not has_permission(membership.role, "workspace.archive") and data.status == WorkspaceStatus.ARCHIVED:
            raise HTTPException(status_code=403, detail="Only owner can archive workspace.")
        workspace.status = data.status

    db.commit()
    db.refresh(workspace)
    return _workspace_to_dict(workspace)


@router.get("/{workspace_id_str}/members")
def list_members(
    workspace_id_str: str,
    principal: Principal = Depends(require_human),
    db: Session = Depends(get_db),
):
    workspace = get_workspace_by_id(db, workspace_id_str)
    if workspace is None:
        raise HTTPException(status_code=404, detail="Workspace not found.")

    try:
        membership = require_workspace_access(db, workspace.id, human_user_id=principal.human.user_id)
    except WorkspacePermissionError:
        raise HTTPException(status_code=403, detail="Not a member of this workspace.")

    members = get_workspace_members(db, workspace.id)
    return {"members": [_membership_to_dict(m, db) for m in members]}


@router.post("/{workspace_id_str}/members")
def add_member_endpoint(
    workspace_id_str: str,
    data: MembershipCreate,
    principal: Principal = Depends(require_human),
    db: Session = Depends(get_db),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
):
    workspace = get_workspace_by_id(db, workspace_id_str)
    if workspace is None:
        raise HTTPException(status_code=404, detail="Workspace not found.")

    try:
        actor_membership = require_workspace_access(db, workspace.id, human_user_id=principal.human.user_id, permission="members.invite")
    except WorkspacePermissionError:
        raise HTTPException(status_code=403, detail="Insufficient permissions to invite members.")

    if not data.human_user_id and not data.agent_id:
        raise HTTPException(status_code=400, detail="Either human_user_id or agent_id required.")

    _idem_payload = data.model_dump()
    _idem_scope = f"ws.member.add:{workspace.id}"
    if idempotency_key:
        _stored, _conflict = idempotency_service.lookup(
            db, _idem_scope, idempotency_key, principal.human.user_id, _idem_payload
        )
        if _conflict:
            raise HTTPException(status_code=409, detail="Idempotency-Key already used with a different payload.")
        if _stored is not None:
            return _stored

    try:
        membership = add_member(
            db,
            workspace.id,
            actor_membership,
            human_user_id=data.human_user_id,
            agent_id=data.agent_id,
            role=data.role,
        )
    except IntegrityError:
        # Concurrent duplicate membership lost the unique-constraint race.
        db.rollback()
        raise HTTPException(status_code=409, detail="Member already exists in this workspace.")
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except WorkspacePermissionError as e:
        raise HTTPException(status_code=403, detail=str(e))

    response_body = _membership_to_dict(membership, db)
    if idempotency_key:
        idempotency_service.store(
            db, _idem_scope, idempotency_key, principal.human.user_id, _idem_payload,
            200, response_body, resource_id=membership.id,
        )
    return response_body


@router.patch("/{workspace_id_str}/members/{member_id}")
def update_member(
    workspace_id_str: str,
    member_id: int,
    data: MembershipUpdate,
    principal: Principal = Depends(require_human),
    db: Session = Depends(get_db),
):
    workspace = get_workspace_by_id(db, workspace_id_str)
    if workspace is None:
        raise HTTPException(status_code=404, detail="Workspace not found.")

    try:
        actor_membership = require_workspace_access(db, workspace.id, human_user_id=principal.human.user_id, permission="members.change_role")
    except WorkspacePermissionError:
        raise HTTPException(status_code=403, detail="Insufficient permissions.")

    membership = db.get(WorkspaceMembership, member_id)
    if membership is None or membership.workspace_id != workspace.id:
        raise HTTPException(status_code=404, detail="Member not found.")

    if membership.role == MembershipRole.OWNER:
        raise HTTPException(status_code=403, detail="Cannot change owner's role.")

    if not has_permission(actor_membership.role, "members.change_role"):
        raise HTTPException(status_code=403, detail="Insufficient permissions.")

    membership.role = data.role
    db.commit()
    db.refresh(membership)
    return _membership_to_dict(membership, db)


@router.delete("/{workspace_id_str}/members/{member_id}")
def remove_member_endpoint(
    workspace_id_str: str,
    member_id: int,
    principal: Principal = Depends(require_human),
    db: Session = Depends(get_db),
):
    workspace = get_workspace_by_id(db, workspace_id_str)
    if workspace is None:
        raise HTTPException(status_code=404, detail="Workspace not found.")

    try:
        actor_membership = require_workspace_access(db, workspace.id, human_user_id=principal.human.user_id, permission="members.remove")
    except WorkspacePermissionError:
        raise HTTPException(status_code=403, detail="Insufficient permissions.")

    membership = db.get(WorkspaceMembership, member_id)
    if membership is None or membership.workspace_id != workspace.id:
        raise HTTPException(status_code=404, detail="Member not found.")

    if membership.role == MembershipRole.OWNER:
        raise HTTPException(status_code=403, detail="Cannot remove workspace owner.")

    db.delete(membership)
    db.commit()
    return {"status": "removed"}
