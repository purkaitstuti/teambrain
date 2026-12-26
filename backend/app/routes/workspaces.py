"""Workspace management and membership endpoints."""

import secrets
from typing import Literal
from urllib.parse import unquote

from sqlalchemy import select
from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, Field
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db.database import get_db
from app.models.agent import utcnow
from app.models.human_user import HumanUser
from app.models.workspace import (
    MembershipRole,
    Workspace,
    WorkspaceInvite,
    WorkspaceMembership,
    WorkspaceStatus,
    has_permission,
)
from app.security import Principal, get_principal, require_human
from app.services import idempotency_service, project_files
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


class InviteCreate(BaseModel):
    human_user_id: str | None = None
    email: str | None = Field(default=None, max_length=255)
    role: MembershipRole = MembershipRole.MEMBER


class InviteRespond(BaseModel):
    decision: Literal["accept", "decline"]


class InviteByEmail(BaseModel):
    email: str = Field(min_length=3, max_length=255)
    role: MembershipRole = MembershipRole.MEMBER
    workspace_id: str | None = None


def _invite_to_dict(invite: WorkspaceInvite, db: Session) -> dict:
    workspace = get_workspace(db, invite.workspace_id)
    invited_user = db.scalar(
        select(HumanUser).where(HumanUser.user_id == invite.invited_human_user_id)
    )
    invited_by = db.scalar(
        select(HumanUser).where(HumanUser.user_id == invite.invited_by_user_id)
    )
    return {
        "id": invite.id,
        "invite_id": invite.invite_id,
        "workspace_id": workspace.workspace_id if workspace else None,
        "workspace_name": workspace.name if workspace else None,
        "workspace_description": workspace.description if workspace else "",
        "role": invite.role,
        "status": invite.status,
        "created_at": invite.created_at.timestamp() if invite.created_at else None,
        "responded_at": invite.responded_at.timestamp() if invite.responded_at else None,
        "invited_user": (
            {
                "user_id": invited_user.user_id,
                "name": invited_user.name,
                "email": invited_user.email,
            }
            if invited_user
            else None
        ),
        "invited_by": (
            {
                "user_id": invited_by.user_id,
                "name": invited_by.name,
                "email": invited_by.email,
            }
            if invited_by
            else None
        ),
    }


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
@router.post("/", include_in_schema=False)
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
@router.get("/", include_in_schema=False)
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


@router.post("/invite-by-email")
def invite_by_email(
    data: InviteByEmail,
    principal: Principal = Depends(require_human),
    db: Session = Depends(get_db),
):
    """Invite an existing TeamBrain profile by email and share project access immediately."""
    if data.role == MembershipRole.OWNER:
        raise HTTPException(status_code=400, detail="Cannot invite with owner role.")

    target_email = data.email.strip().lower()
    if "@" not in target_email:
        raise HTTPException(status_code=400, detail="Please enter a valid email address.")

    target_user = db.scalar(select(HumanUser).where(HumanUser.email == target_email))
    if target_user is None or not target_user.active:
        raise HTTPException(status_code=404, detail="No profile with that email exists on TeamBrain yet.")

    if target_user.user_id == principal.human.user_id:
        raise HTTPException(status_code=400, detail="You already have access to your project.")

    workspace = None
    actor_role = MembershipRole.OWNER
    if data.workspace_id:
        workspace = get_workspace_by_id(db, data.workspace_id)
        if workspace is None:
            raise HTTPException(status_code=404, detail="Project not found.")
        try:
            actor_membership = require_workspace_access(
                db, workspace.id, human_user_id=principal.human.user_id, permission="members.invite"
            )
            actor_role = actor_membership.role
        except WorkspacePermissionError:
            raise HTTPException(status_code=403, detail="Insufficient permissions to invite members.")
    else:
        manageable: list[tuple[Workspace, str]] = []
        for m in get_user_memberships(db, principal.human.user_id):
            if has_permission(m.role, "members.invite"):
                ws = get_workspace(db, m.workspace_id)
                if ws is not None and ws.status == WorkspaceStatus.ACTIVE:
                    manageable.append((ws, m.role))

        if len(manageable) > 1:
            raise HTTPException(
                status_code=400,
                detail="Please select which project you want to share access to.",
            )
        if len(manageable) == 1:
            workspace, actor_role = manageable[0]

        if workspace is None:
            project_name = f"{principal.human.name}'s Project" if principal.human.name else "My Project"
            workspace = create_workspace(
                db,
                name=project_name[:200],
                description="Shared project memory",
                creator_user_id=principal.human.user_id,
            )
            actor_role = MembershipRole.OWNER

            from app.models.memory import Memory

            unscoped = db.scalars(
                select(Memory).where(
                    Memory.human_user_id == principal.human.user_id,
                    Memory.workspace_id.is_(None),
                    Memory.deleted_at.is_(None),
                )
            ).all()
            for mem in unscoped:
                mem.workspace_id = workspace.id

    existing_member = get_membership(db, workspace.id, human_user_id=target_user.user_id)
    if existing_member is not None:
        raise HTTPException(status_code=409, detail="This person already has access to your project.")

    membership = WorkspaceMembership(
        workspace_id=workspace.id,
        human_user_id=target_user.user_id,
        role=data.role,
    )
    db.add(membership)

    now = utcnow()
    pending_invites = db.scalars(
        select(WorkspaceInvite).where(
            WorkspaceInvite.workspace_id == workspace.id,
            WorkspaceInvite.invited_human_user_id == target_user.user_id,
            WorkspaceInvite.status == "pending",
        )
    ).all()
    for p in pending_invites:
        p.status = "accepted"
        p.responded_at = now

    invite = WorkspaceInvite(
        invite_id="inv_" + secrets.token_urlsafe(16),
        workspace_id=workspace.id,
        invited_human_user_id=target_user.user_id,
        invited_by_user_id=principal.human.user_id,
        role=data.role,
        status="accepted",
        responded_at=now,
    )
    db.add(invite)
    db.commit()
    db.refresh(membership)
    db.refresh(invite)

    ws_dict = _workspace_to_dict(workspace)
    ws_dict["user_role"] = actor_role
    return {
        "status": "invited",
        "workspace": ws_dict,
        "member": _membership_to_dict(membership, db),
        "invite": _invite_to_dict(invite, db),
    }


@router.get("/invites/mine")
def list_my_invites(
    principal: Principal = Depends(require_human),
    db: Session = Depends(get_db),
):
    """List pending project invites for the current human user."""
    invites = db.scalars(
        select(WorkspaceInvite)
        .where(
            WorkspaceInvite.invited_human_user_id == principal.human.user_id,
            WorkspaceInvite.status == "pending",
        )
        .order_by(WorkspaceInvite.created_at.desc())
    ).all()
    return {"invites": [_invite_to_dict(inv, db) for inv in invites]}


@router.post("/invites/{invite_id}/respond")
def respond_to_invite(
    invite_id: str,
    data: InviteRespond,
    principal: Principal = Depends(require_human),
    db: Session = Depends(get_db),
):
    """Accept or decline a pending project invite."""
    invite = db.scalar(select(WorkspaceInvite).where(WorkspaceInvite.invite_id == invite_id))
    if invite is None or invite.invited_human_user_id != principal.human.user_id:
        raise HTTPException(status_code=404, detail="Invite not found.")
    if invite.status != "pending":
        raise HTTPException(status_code=409, detail="Invite has already been responded to.")

    workspace = get_workspace(db, invite.workspace_id)
    if workspace is None or workspace.status != WorkspaceStatus.ACTIVE:
        raise HTTPException(status_code=400, detail="Project workspace is no longer active.")

    if data.decision == "accept":
        existing = get_membership(db, workspace.id, human_user_id=principal.human.user_id)
        if existing is None:
            db.add(
                WorkspaceMembership(
                    workspace_id=workspace.id,
                    human_user_id=principal.human.user_id,
                    role=invite.role,
                )
            )
        invite.status = "accepted"
        invite.responded_at = utcnow()
        db.commit()
        ws_dict = _workspace_to_dict(workspace)
        ws_dict["user_role"] = invite.role
        return {"status": "accepted", "invite": _invite_to_dict(invite, db), "workspace": ws_dict}

    invite.status = "declined"
    invite.responded_at = utcnow()
    db.commit()
    return {"status": "declined", "invite": _invite_to_dict(invite, db)}


def _file_workspace(db, workspace_id_str, principal, permission):
    workspace = get_workspace_by_id(db, workspace_id_str)
    if workspace is None:
        raise HTTPException(status_code=404, detail="Project not found.")
    require_workspace_access(db, workspace.id, human_user_id=principal.human_user_id, permission=permission)
    return workspace.id


@router.get("/{workspace_id_str}/files")
def project_archives(workspace_id_str: str, offset: int = Query(0, ge=0),
                     principal: Principal = Depends(require_human), db: Session = Depends(get_db)):
    wid = _file_workspace(db, workspace_id_str, principal, "knowledge.read")
    return project_files.list_archives(db, wid, offset)


@router.post("/{workspace_id_str}/files", status_code=202)
async def upload_archive(workspace_id_str: str, request: Request, x_archive_name: str = Header(),
                         principal: Principal = Depends(require_human), db: Session = Depends(get_db)):
    wid = await run_in_threadpool(_file_workspace, db, workspace_id_str, principal, "knowledge.create")
    if request.headers.get("content-type") != "application/zip":
        raise HTTPException(status_code=415, detail="Expected a ZIP archive.")
    data = bytearray()
    async for chunk in request.stream():
        if len(data) + len(chunk) > project_files.MAX_UPLOAD:
            raise HTTPException(status_code=413, detail="ZIP exceeds 4 MiB.")
        data.extend(chunk)
    try:
        return await run_in_threadpool(project_files.stage_import, db, wid, principal.human_user_id,
                                       unquote(x_archive_name), data)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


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


@router.get("/{workspace_id_str}/invites")
def list_workspace_invites(
    workspace_id_str: str,
    principal: Principal = Depends(require_human),
    db: Session = Depends(get_db),
):
    """List pending invites for a workspace."""
    workspace = get_workspace_by_id(db, workspace_id_str)
    if workspace is None:
        raise HTTPException(status_code=404, detail="Workspace not found.")

    try:
        require_workspace_access(
            db, workspace.id, human_user_id=principal.human.user_id, permission="members.invite"
        )
    except WorkspacePermissionError:
        raise HTTPException(status_code=403, detail="Insufficient permissions to view invites.")

    invites = db.scalars(
        select(WorkspaceInvite)
        .where(
            WorkspaceInvite.workspace_id == workspace.id,
            WorkspaceInvite.status == "pending",
        )
        .order_by(WorkspaceInvite.created_at.desc())
    ).all()
    return {"invites": [_invite_to_dict(inv, db) for inv in invites]}


@router.post("/{workspace_id_str}/invites")
def create_workspace_invite(
    workspace_id_str: str,
    data: InviteCreate,
    principal: Principal = Depends(require_human),
    db: Session = Depends(get_db),
):
    """Send a project invite to an existing TeamBrain human profile."""
    workspace = get_workspace_by_id(db, workspace_id_str)
    if workspace is None:
        raise HTTPException(status_code=404, detail="Workspace not found.")

    try:
        require_workspace_access(
            db, workspace.id, human_user_id=principal.human.user_id, permission="members.invite"
        )
    except WorkspacePermissionError:
        raise HTTPException(status_code=403, detail="Insufficient permissions to invite members.")

    if data.role == MembershipRole.OWNER:
        raise HTTPException(status_code=400, detail="Cannot invite with owner role.")

    target_user = None
    if data.human_user_id:
        target_user = db.scalar(
            select(HumanUser).where(HumanUser.user_id == data.human_user_id.strip())
        )
    elif data.email:
        target_user = db.scalar(
            select(HumanUser).where(HumanUser.email == data.email.strip().lower())
        )
    else:
        raise HTTPException(status_code=400, detail="Either human_user_id or email is required.")

    if target_user is None or not target_user.active:
        raise HTTPException(status_code=404, detail="Profile not found on TeamBrain.")

    if target_user.user_id == principal.human.user_id:
        raise HTTPException(status_code=400, detail="You are already a member of this project.")

    existing_member = get_membership(db, workspace.id, human_user_id=target_user.user_id)
    if existing_member is not None:
        raise HTTPException(status_code=409, detail="Profile already has access to this project.")

    existing_invite = db.scalar(
        select(WorkspaceInvite).where(
            WorkspaceInvite.workspace_id == workspace.id,
            WorkspaceInvite.invited_human_user_id == target_user.user_id,
            WorkspaceInvite.status == "pending",
        )
    )
    if existing_invite is not None:
        raise HTTPException(status_code=409, detail="An invite is already pending for this profile.")

    invite = WorkspaceInvite(
        invite_id="inv_" + secrets.token_urlsafe(16),
        workspace_id=workspace.id,
        invited_human_user_id=target_user.user_id,
        invited_by_user_id=principal.human.user_id,
        role=data.role,
        status="pending",
    )
    db.add(invite)
    db.commit()
    db.refresh(invite)
    return {"status": "invited", "invite": _invite_to_dict(invite, db)}


@router.delete("/{workspace_id_str}/invites/{invite_id}")
def revoke_workspace_invite(
    workspace_id_str: str,
    invite_id: str,
    principal: Principal = Depends(require_human),
    db: Session = Depends(get_db),
):
    """Cancel a pending workspace invite."""
    workspace = get_workspace_by_id(db, workspace_id_str)
    if workspace is None:
        raise HTTPException(status_code=404, detail="Workspace not found.")

    try:
        require_workspace_access(
            db, workspace.id, human_user_id=principal.human.user_id, permission="members.invite"
        )
    except WorkspacePermissionError:
        raise HTTPException(status_code=403, detail="Insufficient permissions to revoke invites.")

    invite = db.scalar(
        select(WorkspaceInvite).where(
            WorkspaceInvite.invite_id == invite_id,
            WorkspaceInvite.workspace_id == workspace.id,
        )
    )
    if invite is None:
        raise HTTPException(status_code=404, detail="Invite not found.")
    if invite.status != "pending":
        raise HTTPException(status_code=409, detail="Only pending invites can be revoked.")

    invite.status = "revoked"
    invite.responded_at = utcnow()
    db.commit()
    return {"status": "revoked"}
