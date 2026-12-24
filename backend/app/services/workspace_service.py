"""Workspace service for permission checks and membership management."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.agent import Agent
from app.models.human_user import HumanUser
from app.models.workspace import (
    MembershipRole,
    Workspace,
    WorkspaceMembership,
    WorkspaceStatus,
    has_permission,
)


class WorkspaceNotFoundError(LookupError):
    pass


class WorkspacePermissionError(PermissionError):
    pass


def get_workspace(db: Session, workspace_id: int) -> Workspace | None:
    return db.get(Workspace, workspace_id)


def get_workspace_by_id(db: Session, workspace_id_str: str) -> Workspace | None:
    return db.scalar(select(Workspace).where(Workspace.workspace_id == workspace_id_str))


def get_membership(
    db: Session, workspace_id: int, human_user_id: str | None = None, agent_id: str | None = None
) -> WorkspaceMembership | None:
    if human_user_id:
        return db.scalar(
            select(WorkspaceMembership).where(
                WorkspaceMembership.workspace_id == workspace_id,
                WorkspaceMembership.human_user_id == human_user_id,
            )
        )
    if agent_id:
        return db.scalar(
            select(WorkspaceMembership).where(
                WorkspaceMembership.workspace_id == workspace_id,
                WorkspaceMembership.agent_id == agent_id,
            )
        )
    return None


def get_user_memberships(db: Session, user_id: str) -> list[WorkspaceMembership]:
    return list(
        db.scalars(
            select(WorkspaceMembership).where(WorkspaceMembership.human_user_id == user_id)
        ).all()
    )


def get_agent_memberships(db: Session, agent_id: str) -> list[WorkspaceMembership]:
    return list(
        db.scalars(
            select(WorkspaceMembership).where(WorkspaceMembership.agent_id == agent_id)
        ).all()
    )


def get_workspace_members(db: Session, workspace_id: int) -> list[WorkspaceMembership]:
    return list(
        db.scalars(
            select(WorkspaceMembership).where(WorkspaceMembership.workspace_id == workspace_id)
        ).all()
    )


def require_workspace_access(
    db: Session,
    workspace_id: int,
    human_user_id: str | None = None,
    agent_id: str | None = None,
    permission: str | None = None,
) -> WorkspaceMembership:
    """Verify that a human or agent has access to a workspace.

    Returns the membership if authorized, raises WorkspacePermissionError otherwise.
    """
    membership = get_membership(db, workspace_id, human_user_id, agent_id)
    if membership is None:
        raise WorkspacePermissionError("Not a member of this workspace.")

    workspace = get_workspace(db, workspace_id)
    if workspace is None or workspace.status != WorkspaceStatus.ACTIVE:
        raise WorkspacePermissionError("Workspace not found or archived.")

    if permission and not has_permission(membership.role, permission):
        raise WorkspacePermissionError(f"Role '{membership.role}' lacks permission: {permission}")

    return membership


def get_accessible_workspace_ids(
    db: Session,
    *,
    human_user_id: str | None = None,
    agent_id: str | None = None,
    permission: str | None = None,
) -> list[int]:
    """Return IDs of active workspaces accessible to the given human or agent."""
    memberships: list[WorkspaceMembership] = []
    if human_user_id:
        memberships.extend(get_user_memberships(db, human_user_id))
    if agent_id:
        memberships.extend(get_agent_memberships(db, agent_id))
    if not memberships:
        return []
    candidate_ids = [
        m.workspace_id
        for m in memberships
        if not permission or has_permission(m.role, permission)
    ]
    if not candidate_ids:
        return []
    active_ids = list(
        db.scalars(
            select(Workspace.id).where(
                Workspace.id.in_(candidate_ids),
                Workspace.status == WorkspaceStatus.ACTIVE,
            )
        ).all()
    )
    return active_ids


def create_workspace(
    db: Session, name: str, description: str, creator_user_id: str
) -> Workspace:
    """Create a new workspace with the creator as owner."""
    workspace = Workspace(
        workspace_id="wks_" + __import__("secrets").token_urlsafe(16),
        name=name,
        description=description,
        created_by=creator_user_id,
    )
    db.add(workspace)
    db.flush()

    membership = WorkspaceMembership(
        workspace_id=workspace.id,
        human_user_id=creator_user_id,
        role=MembershipRole.OWNER,
    )
    db.add(membership)
    db.commit()
    db.refresh(workspace)
    return workspace


def add_member(
    db: Session,
    workspace_id: int,
    actor_membership: WorkspaceMembership,
    *,
    human_user_id: str | None = None,
    agent_id: str | None = None,
    role: MembershipRole = MembershipRole.MEMBER,
) -> WorkspaceMembership:
    """Add a human or agent as a member of the workspace.

    The actor must have 'members.invite' permission.
    """
    if not has_permission(actor_membership.role, "members.invite"):
        raise WorkspacePermissionError("Insufficient permissions to invite members.")

    if human_user_id:
        user = db.scalar(select(HumanUser).where(HumanUser.user_id == human_user_id))
        if user is None or not user.active:
            raise ValueError("Human user not found or inactive.")
        existing = get_membership(db, workspace_id, human_user_id=human_user_id)
        if existing:
            raise ValueError("User is already a member of this workspace.")
        membership = WorkspaceMembership(
            workspace_id=workspace_id, human_user_id=human_user_id, role=role
        )
    elif agent_id:
        agent = db.scalar(select(Agent).where(Agent.agent_id == agent_id))
        if agent is None or not agent.active:
            raise ValueError("Agent not found or inactive.")
        existing = get_membership(db, workspace_id, agent_id=agent_id)
        if existing:
            raise ValueError("Agent is already a member of this workspace.")
        membership = WorkspaceMembership(
            workspace_id=workspace_id, agent_id=agent_id, role=role
        )
    else:
        raise ValueError("Either human_user_id or agent_id must be provided.")

    db.add(membership)
    db.commit()
    db.refresh(membership)
    return membership


def attach_owned_agent(
    db: Session,
    workspace_id: int,
    owner_human_user_id: str,
    agent_id: str,
    role: MembershipRole = MembershipRole.MEMBER,
) -> WorkspaceMembership:
    """Attach a human user's own personal AI agent to a workspace they belong to.

    Collaborators with ``knowledge.create`` may connect their own personal
    agent at ``MEMBER`` (or ``VIEWER``) role; elevating to ``ADMIN`` still
    requires ``members.invite``.
    """
    required_perm = "members.invite" if role == MembershipRole.ADMIN else "knowledge.create"
    require_workspace_access(
        db, workspace_id, human_user_id=owner_human_user_id, permission=required_perm
    )
    agent = db.scalar(select(Agent).where(Agent.agent_id == agent_id))
    if agent is None or not agent.active:
        raise ValueError("Agent not found or inactive.")
    if getattr(agent, "owner_human_user_id", None) != owner_human_user_id:
        raise WorkspacePermissionError("You can only attach agents you own.")
    existing = get_membership(db, workspace_id, agent_id=agent_id)
    if existing:
        raise ValueError("Agent is already a member of this workspace.")
    membership = WorkspaceMembership(
        workspace_id=workspace_id, agent_id=agent_id, role=role
    )
    db.add(membership)
    db.commit()
    db.refresh(membership)
    return membership


def change_member_role(
    db: Session,
    workspace_id: int,
    actor_membership: WorkspaceMembership,
    target_human_user_id: str | None = None,
    target_agent_id: str | None = None,
    new_role: MembershipRole = MembershipRole.MEMBER,
) -> WorkspaceMembership:
    """Change a member's role. Actor must have 'members.change_role'."""
    if not has_permission(actor_membership.role, "members.change_role"):
        raise WorkspacePermissionError("Insufficient permissions to change roles.")

    membership = get_membership(db, workspace_id, target_human_user_id, target_agent_id)
    if membership is None:
        raise WorkspacePermissionError("Target is not a member of this workspace.")

    # Cannot change owner's role
    if membership.role == MembershipRole.OWNER:
        raise WorkspacePermissionError("Cannot change owner's role.")

    membership.role = new_role
    db.commit()
    db.refresh(membership)
    return membership


def remove_member(
    db: Session,
    workspace_id: int,
    actor_membership: WorkspaceMembership,
    target_human_user_id: str | None = None,
    target_agent_id: str | None = None,
) -> None:
    """Remove a member. Actor must have 'members.remove'."""
    if not has_permission(actor_membership.role, "members.remove"):
        raise WorkspacePermissionError("Insufficient permissions to remove members.")

    membership = get_membership(db, workspace_id, target_human_user_id, target_agent_id)
    if membership is None:
        raise WorkspacePermissionError("Target is not a member of this workspace.")

    # Cannot remove owner
    if membership.role == MembershipRole.OWNER:
        raise WorkspacePermissionError("Cannot remove workspace owner.")

    db.delete(membership)
    db.commit()


def can_access_memory(
    db: Session,
    memory_or_id,
    human_user_id: str | None = None,
    agent_id: str | None = None,
    *,
    principal=None,
    can_administer: bool = False,
    permission: str = "knowledge.read",
    include_deleted: bool = False,
) -> bool:
    """Check if a human, agent, or principal can access a memory (workspace + private checks)."""
    from app.models.memory import Memory

    if isinstance(memory_or_id, int):
        memory = db.get(Memory, memory_or_id)
    else:
        memory = memory_or_id
    if memory is None or (not include_deleted and getattr(memory, "deleted_at", None) is not None):
        return False

    if principal is not None:
        can_administer = bool(getattr(principal, "can_administer", False))
        if getattr(principal, "is_human", False):
            human_user_id = principal.human_user_id
        elif getattr(principal, "is_agent", False):
            agent_id = principal.agent_id

    if can_administer:
        return True

    workspace_id = getattr(memory, "workspace_id", None)
    if workspace_id is not None:
        try:
            require_workspace_access(
                db,
                workspace_id,
                human_user_id=human_user_id,
                agent_id=agent_id,
                permission=permission,
            )
        except WorkspacePermissionError:
            return False

    extra_meta = getattr(memory, "extra_metadata", None) or {}
    visibility = extra_meta.get("visibility", "shared")
    if visibility == "private":
        mem_human_id = getattr(memory, "human_user_id", None)
        mem_agent_id = getattr(memory, "agent_id", None)
        if human_user_id and mem_human_id == human_user_id:
            return True
        if agent_id and mem_agent_id == agent_id:
            return True
        if human_user_id and mem_agent_id:
            mem_agent = db.scalar(select(Agent).where(Agent.agent_id == mem_agent_id))
            if mem_agent is not None and getattr(mem_agent, "owner_human_user_id", None) == human_user_id:
                return True
        if agent_id and mem_human_id:
            caller_agent = db.scalar(select(Agent).where(Agent.agent_id == agent_id))
            if caller_agent is not None and getattr(caller_agent, "owner_human_user_id", None) == mem_human_id:
                return True
        return False

    return True


def can_create_memory(
    db: Session, workspace_id: int, human_user_id: str | None = None, agent_id: str | None = None
) -> bool:
    try:
        require_workspace_access(db, workspace_id, human_user_id, agent_id, "knowledge.create")
        return True
    except WorkspacePermissionError:
        return False
