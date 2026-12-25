from datetime import datetime, timezone
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.agent import Agent, utcnow
from app.models.integration_record import IntegrationRecord
from app.models.human_user import HumanUser
from app.models.mcp_oauth import McpOAuthToken
from app.models.memory import SYNC_FAILED, Memory
from app.models.workspace import WorkspaceMembership
from app.repositories import agent_repository
from app.security import generate_agent_api_key, hash_token


# Honest capability metadata per platform. No platform browser UI supports
# arbitrary automated prompt injection into a user's private conversation,
# so supports_auto_context_injection is explicitly False everywhere.
PLATFORM_CAPABILITIES: dict[str, dict[str, Any]] = {
    "chatgpt": {
        "label": "ChatGPT",
        "launch_url": "https://chatgpt.com/",
        "mcp_supported": True,
        "mcp_mode": "oauth_http",
        "supports_auto_context_injection": False,
        "handoff_note": (
            "ChatGPT supports custom MCP connectors (OAuth 2.1 + PKCE) at /api/mcp. "
            "If MCP is not connected yet, copy the prepared project context into your ChatGPT chat."
        ),
    },
    "claude": {
        "label": "Claude",
        "launch_url": "https://claude.ai/new",
        "mcp_supported": True,
        "mcp_mode": "oauth_http",
        "supports_auto_context_injection": False,
        "handoff_note": (
            "Claude supports custom MCP connectors (OAuth 2.1 + PKCE) at /api/mcp and local stdio MCP. "
            "If MCP is not connected yet, copy the prepared project context into your Claude chat."
        ),
    },
    "antigravity": {
        "label": "Antigravity",
        "launch_url": None,
        "mcp_supported": True,
        "mcp_mode": "stdio_or_http",
        "supports_auto_context_injection": False,
        "handoff_note": (
            "Antigravity runs locally and connects via MCP (stdio bridge or HTTP /api/mcp with Agent API Key). "
            "Copy the prepared project context or configure the TeamBrain MCP server in your workspace."
        ),
    },
    "cursor": {
        "label": "Cursor",
        "launch_url": None,
        "mcp_supported": True,
        "mcp_mode": "stdio_or_http",
        "supports_auto_context_injection": False,
        "handoff_note": (
            "Cursor connects via MCP (stdio bridge or HTTP /api/mcp with Agent API Key). "
            "Copy the prepared project context or add the TeamBrain MCP server in Cursor settings."
        ),
    },
    "custom": {
        "label": "Custom AI Agent",
        "launch_url": None,
        "mcp_supported": True,
        "mcp_mode": "api_key_http",
        "supports_auto_context_injection": False,
        "handoff_note": (
            "Connect via HTTP REST (/api/agent/*), the Python SDK (sdk/teambrain_client.py), "
            "or MCP (/api/mcp) using this agent's API key."
        ),
    },
}


def get_platform_info(platform: str | None) -> dict[str, Any]:
    key = (platform or "custom").strip().lower()
    base = PLATFORM_CAPABILITIES.get(key)
    if base is not None:
        return {"platform": key, **base}
    return {
        "platform": key,
        "label": key.replace("-", " ").replace("_", " ").title(),
        "launch_url": None,
        "mcp_supported": True,
        "mcp_mode": "api_key_http",
        "supports_auto_context_injection": False,
        "handoff_note": (
            "Connect via HTTP REST (/api/agent/*), the Python SDK, or MCP (/api/mcp) using this agent's API key."
        ),
    }


def _compute_integration_level(
    *,
    active: bool,
    has_key: bool,
    has_mcp: bool,
    sync_error_count: int,
) -> tuple[str, str]:
    if not active:
        return "launch_only", "Inactive"
    if sync_error_count > 0:
        return "sync_error", "Sync error"
    if has_mcp:
        return "mcp_connected", "MCP connected"
    if has_key:
        return "connected", "Connected"
    return "launch_only", "Launch only"


def _epoch(value: datetime | None) -> float | None:
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.timestamp()


def record_mcp_step(db, principal, method, workspace_id=None):
    """Keep handshake evidence per credential across stateless HTTP requests."""
    agent = principal.agent
    credential = f"{agent.id}:{_epoch(agent.api_key_created_at)}:{principal.mcp_token_id or 0}"
    query = select(IntegrationRecord).where(
        IntegrationRecord.source_type == "mcp_handshake", IntegrationRecord.external_id == credential
    ).with_for_update()
    row = db.scalar(query)
    if row is None:
        if method != "initialize":
            return
        row = IntegrationRecord(source_type="mcp_handshake", external_id=credential)
        db.add(row)
    data = dict(row.extra_metadata or {})
    now = utcnow()
    if method == "initialize":
        data.update(stage="initialized", token_id=principal.mcp_token_id)
    elif method == "tools/list" and data.get("stage") == "initialized":
        data["stage"] = "discovered"
    elif method == "tools/call" and workspace_id and data.get("stage") == "discovered":
        data["verified"] = {**data.get("verified", {}), str(workspace_id): now.timestamp()}
    else:
        return
    row.extra_metadata = data
    agent.last_active_at = now
    try:
        db.commit()
    except IntegrityError:
        db.rollback()  # Concurrent initialization of the same credential.


def agent_to_dict(agent: Agent, db: Session | None = None) -> dict[str, Any]:
    # Credential *status* only - the API key hash is never exposed.
    has_key = bool(agent.api_key_hash) and agent.api_key_revoked_at is None
    if not agent.active:
        connection_status = "inactive"
    elif has_key:
        connection_status = "connected"
    else:
        connection_status = "revoked" if agent.api_key_revoked_at else "pending_key"

    owner_name = None
    owner_email = None
    workspace_ids: list[int] = []
    mcp_token_count = 0
    verified = {}
    stage = None
    sync_error_count = 0
    if db is not None:
        if agent.owner_human_user_id:
            owner = db.scalar(
                select(HumanUser).where(HumanUser.user_id == agent.owner_human_user_id)
            )
            if owner is not None:
                owner_name = owner.name
                owner_email = owner.email
        workspace_ids = list(
            db.scalars(
                select(WorkspaceMembership.workspace_id).where(
                    WorkspaceMembership.agent_id == agent.agent_id
                )
            ).all()
        )
        if has_key and agent.api_key_hash:
            now = utcnow()
            token_ids = set(db.scalars(
                    select(McpOAuthToken.id).where(
                        McpOAuthToken.agent_id == agent.agent_id,
                        McpOAuthToken.agent_key_hash == agent.api_key_hash,
                        McpOAuthToken.revoked_at.is_(None),
                        McpOAuthToken.expires_at > now,
                    )
                ))
            mcp_token_count = len(token_ids)
            prefix = f"{agent.id}:{_epoch(agent.api_key_created_at)}:"
            for data in db.scalars(select(IntegrationRecord.extra_metadata).where(
                IntegrationRecord.source_type == "mcp_handshake", IntegrationRecord.external_id.startswith(prefix)
            )):
                if data.get("token_id") and data["token_id"] not in token_ids:
                    continue
                stage = data.get("stage")
                for wid, stamp in data.get("verified", {}).items():
                    if int(wid) in workspace_ids:
                        verified[wid] = max(stamp, verified.get(wid, 0))
        sync_error_count = int(
            db.scalar(
                select(func.count(Memory.id)).where(
                    Memory.agent_id == agent.agent_id,
                    Memory.deleted_at.is_(None),
                    Memory.sync_status == SYNC_FAILED,
                )
            )
            or 0
        )
    elif getattr(agent, "owner", None) is not None:
        owner_name = agent.owner.name
        owner_email = agent.owner.email

    platform = getattr(agent, "platform", "custom") or "custom"
    has_mcp_connection = mcp_token_count > 0
    integration_level, integration_label = _compute_integration_level(
        active=bool(agent.active),
        has_key=has_key,
        has_mcp=has_mcp_connection,
        sync_error_count=sync_error_count,
    )

    return {
        "agent_id": agent.agent_id,
        "name": agent.name,
        "type": agent.type,
        "platform": platform,
        "platform_info": get_platform_info(platform),
        "owner_human_user_id": getattr(agent, "owner_human_user_id", None),
        "owner_name": owner_name,
        "owner_email": owner_email,
        "workspace_ids": workspace_ids,
        "description": agent.description or "",
        "active": bool(agent.active),
        "connection_status": connection_status,
        "mcp_verified_projects": verified if agent.active else {},
        "mcp_stage": stage,
        "integration_level": integration_level,
        "integration_label": integration_label,
        "has_mcp_connection": has_mcp_connection,
        "mcp_token_count": mcp_token_count,
        "sync_error_count": sync_error_count,
        "has_api_key": has_key,
        "api_key_created_at": _epoch(agent.api_key_created_at),
        "api_key_revoked_at": _epoch(agent.api_key_revoked_at),
        "last_active_at": _epoch(getattr(agent, "last_active_at", None)),
        "last_sync_at": _epoch(getattr(agent, "last_sync_at", None)),
        "memories_contributed": int(getattr(agent, "memories_contributed", 0) or 0),
        "memories_retrieved": int(getattr(agent, "memories_retrieved", 0) or 0),
        "created_at": _epoch(agent.created_at),
        "updated_at": _epoch(agent.updated_at),
    }


def create_agent(
    db: Session,
    agent_id: str,
    name: str,
    agent_type: str,
    description: str = "",
    platform: str = "custom",
    owner_human_user_id: str | None = None,
) -> dict[str, Any]:
    if agent_repository.get_by_agent_id(db, agent_id) is not None:
        raise ValueError(f"Agent with ID '{agent_id}' already exists")
    agent = Agent(
        agent_id=agent_id,
        name=name,
        type=agent_type,
        platform=(platform or "custom").strip().lower(),
        owner_human_user_id=owner_human_user_id,
        description=description or "",
        active=True,
    )
    try:
        agent_repository.create(db, agent)
    except IntegrityError as exc:
        db.rollback()
        raise ValueError(f"Agent with ID '{agent_id}' already exists") from exc
    return agent_to_dict(agent, db)


def get_agent(db: Session, agent_id: str) -> dict[str, Any] | None:
    agent = agent_repository.get_by_agent_id(db, agent_id)
    return agent_to_dict(agent, db) if agent else None


def get_agent_record(db: Session, agent_id: str) -> Agent | None:
    return agent_repository.get_by_agent_id(db, agent_id)


def list_agents(db: Session, active_only: bool = False) -> list[dict[str, Any]]:
    return [agent_to_dict(agent, db) for agent in agent_repository.list_agents(db, active_only)]


def list_agents_for_principal(
    db: Session, principal, active_only: bool = False
) -> list[dict[str, Any]]:
    """Return agents visible to the caller with owner/platform/telemetry details."""
    agents = agent_repository.list_agents(db, active_only)
    if principal is None or getattr(principal, "can_administer", False):
        return [agent_to_dict(a, db) for a in agents]

    visible_ws_ids: set[int] = set()
    if getattr(principal, "is_human", False) and principal.human_user_id:
        visible_ws_ids = set(
            db.scalars(
                select(WorkspaceMembership.workspace_id).where(
                    WorkspaceMembership.human_user_id == principal.human_user_id
                )
            ).all()
        )
    elif getattr(principal, "is_agent", False) and principal.agent_id:
        visible_ws_ids = set(
            db.scalars(
                select(WorkspaceMembership.workspace_id).where(
                    WorkspaceMembership.agent_id == principal.agent_id
                )
            ).all()
        )

    result: list[dict[str, Any]] = []
    for agent in agents:
        data = agent_to_dict(agent, db)
        if getattr(principal, "is_human", False):
            if agent.owner_human_user_id == principal.human_user_id:
                result.append(data)
                continue
            if visible_ws_ids and (visible_ws_ids & set(data["workspace_ids"])):
                result.append(data)
        elif getattr(principal, "is_agent", False):
            if agent.agent_id == principal.agent_id:
                result.append(data)
                continue
            if visible_ws_ids and (visible_ws_ids & set(data["workspace_ids"])):
                result.append(data)
    return result


def record_agent_activity(
    db: Session,
    agent_id: str | None,
    *,
    contributed: int = 0,
    retrieved: int = 0,
    synced: bool = False,
) -> None:
    """Update agent activity timestamp and contribution/retrieval counters."""
    if not agent_id:
        return
    agent = agent_repository.get_by_agent_id(db, agent_id)
    if agent is None:
        return
    now = utcnow()
    agent.last_active_at = now
    if synced:
        agent.last_sync_at = now
    if contributed:
        agent.memories_contributed = int(agent.memories_contributed or 0) + contributed
    if retrieved:
        agent.memories_retrieved = int(agent.memories_retrieved or 0) + retrieved
    db.commit()


def update_agent(db: Session, agent_id: str, updates: dict[str, Any]) -> dict[str, Any] | None:
    agent = agent_repository.get_by_agent_id(db, agent_id)
    if agent is None:
        return None
    allowed_fields = {"name", "type", "description", "active", "platform", "owner_human_user_id"}
    for key, value in updates.items():
        if key in allowed_fields:
            if key == "platform" and isinstance(value, str):
                value = value.strip().lower()
            setattr(agent, key, value)
    agent_repository.save(db, agent)
    return agent_to_dict(agent, db)


def deactivate_agent(db: Session, agent_id: str) -> bool:
    agent = agent_repository.get_by_agent_id(db, agent_id)
    if agent is None:
        return False
    now = utcnow()
    agent.active = False
    agent.api_key_hash = None
    agent.api_key_revoked_at = now
    db.query(McpOAuthToken).filter(
        McpOAuthToken.agent_id == agent_id,
        McpOAuthToken.revoked_at.is_(None),
    ).update({"revoked_at": now}, synchronize_session=False)
    db.query(WorkspaceMembership).filter(
        WorkspaceMembership.agent_id == agent_id,
    ).delete(synchronize_session=False)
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


def issue_api_key(db: Session, agent_id: str) -> tuple[dict[str, Any], str] | None:
    """Issue (or rotate) an agent API key.

    Returns ``(agent_dict, plaintext_key)`` - the plaintext is returned
    exactly once here; only its SHA-256 hash is stored. Rotating replaces
    the hash, so the previous key stops working immediately.
    """
    agent = agent_repository.get_by_agent_id(db, agent_id)
    if agent is None:
        return None
    plaintext = generate_agent_api_key()
    agent.api_key_hash = hash_token(plaintext)
    agent.api_key_created_at = utcnow()
    agent.api_key_revoked_at = None
    agent_repository.save(db, agent)
    return agent_to_dict(agent), plaintext


def rotate_api_key(db: Session, agent_id: str) -> tuple[dict[str, Any], str] | None:
    return issue_api_key(db, agent_id)


def revoke_api_key(db: Session, agent_id: str) -> dict[str, Any] | None:
    """Revoke an agent's API key. Status timestamps are retained; the
    hash is cleared so the old key can never authenticate again."""
    agent = agent_repository.get_by_agent_id(db, agent_id)
    if agent is None:
        return None
    agent.api_key_hash = None
    agent.api_key_revoked_at = utcnow()
    agent_repository.save(db, agent)
    return agent_to_dict(agent)
