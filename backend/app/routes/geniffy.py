from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.db.database import get_db
from app.schemas import MemoryCorrect, MemoryCreate
from app.security import Principal, effective_agent_id, get_principal, require_human, require_memory_author
from app.services import memory_service, workspace_service
from app.services.memory_service import GeniffySyncError, MemoryNotFoundError

router = APIRouter(prefix="/api/memories", tags=["Memories"])


def _require_memory_access(
    db: Session,
    principal: Principal,
    memory_id: int,
    *,
    permission: str = "knowledge.read",
) -> dict:
    """Resolve memory and enforce workspace + private visibility permissions."""
    try:
        memory = memory_service.get_memory_detail(db, memory_id)
    except MemoryNotFoundError as error:
        raise HTTPException(status_code=404, detail="Memory not found.") from error
    except GeniffySyncError as error:
        raise HTTPException(status_code=502, detail="Geniffy get failed.") from error

    if memory.get("workspace_id") is not None:
        try:
            if principal.is_human:
                workspace_service.require_workspace_access(
                    db, memory["workspace_id"], human_user_id=principal.human.user_id, permission=permission
                )
            elif principal.is_agent:
                workspace_service.require_workspace_access(
                    db, memory["workspace_id"], agent_id=principal.agent_id, permission=permission
                )
            elif not principal.can_administer:
                raise HTTPException(status_code=403, detail="Workspace access requires human or agent authentication.")
        except workspace_service.WorkspacePermissionError:
            raise HTTPException(status_code=403, detail="Not a member of this workspace or insufficient permissions.")

    record = memory_service.resolve_memory(db, memory_id)
    if record is not None and not workspace_service.can_access_memory(
        db, record, principal=principal, permission=permission
    ):
        raise HTTPException(status_code=403, detail="You do not have access to this private memory.")
    return memory


def _check_memory_author(principal: Principal, db: Session, memory_id: int) -> None:
    """Delete/retry-sync gate: original authoring agent, authoring human,
    owner of the authoring agent, or administrator.

    Unknown memories fall through so the service produces its normal 404.
    """
    if principal.can_administer:
        return
    record = memory_service.resolve_memory(db, memory_id, include_deleted=True)
    if record is None:
        return
    if principal.is_human and record.agent_id:
        from app.services.agent_service import get_agent_record

        agent = get_agent_record(db, record.agent_id)
        if agent is not None and getattr(agent, "owner_human_user_id", None) == principal.human_user_id:
            return
    require_memory_author(principal, record.agent_id, record.human_user_id)


@router.post("/")
def create_memory(
    data: MemoryCreate,
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_principal),
):
    # Resolve workspace if provided
    workspace_id = None
    if getattr(data, "workspace_id", None) is not None:
        workspace_id = data.workspace_id
        # Verify access
        try:
            if principal.is_human:
                workspace_service.require_workspace_access(db, workspace_id, human_user_id=principal.human.user_id, permission="knowledge.create")
            elif principal.is_agent:
                workspace_service.require_workspace_access(db, workspace_id, agent_id=principal.agent_id, permission="knowledge.create")
            elif principal.can_administer:
                pass  # Administrators bypass workspace permission checks
            else:
                raise HTTPException(status_code=403, detail="Workspace access requires human or agent authentication.")
        except workspace_service.WorkspacePermissionError:
            raise HTTPException(status_code=403, detail="Insufficient workspace permissions.")

    agent_id = effective_agent_id(principal, data.agent_id)
    human_user_id = principal.human.user_id if principal.is_human else None
    metadata = dict(data.metadata or {})
    if data.visibility == "private":
        metadata["visibility"] = "private"
    else:
        metadata.setdefault("visibility", "shared")
    kind = data.kind.strip().lower() if data.kind and data.kind.strip() else None
    try:
        memory = memory_service.create_memory(
            db,
            data.text,
            data.title,
            agent_id,
            kind=kind,
            metadata=metadata,
            human_user_id=human_user_id,
            workspace_id=workspace_id,
        )
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error
    synced = memory["sync_status"] == "synced"
    return {
        "status": "saved" if synced else "sync_failed",
        "id": memory["id"],
        "db_id": memory["db_id"],
        "source_id": memory["geniffy_source_id"],
        "sync_status": memory["sync_status"],
        "sync_error": memory["sync_error"],
        "message": (
            "Memory successfully sent to Geniffy."
            if synced
            else "Memory stored locally; Geniffy synchronization failed and can be retried."
        ),
        "agent_id": agent_id,
        "human_user_id": human_user_id,
        "workspace_id": workspace_id,
        "memory": memory,
    }


@router.get("/search")
def search(
    query: str = Query(min_length=1, max_length=2000),
    limit: int = Query(default=5, ge=1, le=50),
    agent_id: str | None = Query(default=None, description="Requesting agent ID (must be registered; does not filter shared memory)"),
    workspace_id: int | None = Query(default=None, description="Filter by workspace ID"),
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_principal),
):
    requesting_agent_id = effective_agent_id(principal, agent_id)
    # Verify workspace access if provided
    if workspace_id is not None:
        try:
            if principal.is_human:
                workspace_service.require_workspace_access(db, workspace_id, human_user_id=principal.human.user_id, permission="knowledge.read")
            elif principal.is_agent:
                workspace_service.require_workspace_access(db, workspace_id, agent_id=principal.agent_id, permission="knowledge.read")
            else:
                raise HTTPException(status_code=403, detail="Workspace access requires human or agent authentication.")
        except workspace_service.WorkspacePermissionError:
            raise HTTPException(status_code=403, detail="Not a member of this workspace.")

    try:
        results = memory_service.search_memories(
            db, query, limit, requesting_agent_id, workspace_id, principal=principal
        )
        return {"results": results, "agent_id": requesting_agent_id, "workspace_id": workspace_id}
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error
    except Exception as error:
        print("GENIFFY SEARCH ERROR:", type(error).__name__)
        raise HTTPException(status_code=502, detail="Geniffy search failed.") from error


@router.get("/context")
def context(
    question: str = Query(min_length=1, max_length=2000),
    agent_id: str | None = Query(default=None, description="Requesting agent ID (must be registered if given; context spans all agents' shared memory)"),
    workspace_id: int | None = Query(default=None, description="Filter by workspace ID"),
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_principal),
):
    requesting_agent_id = effective_agent_id(principal, agent_id)
    # Verify workspace access if provided
    if workspace_id is not None:
        try:
            if principal.is_human:
                workspace_service.require_workspace_access(db, workspace_id, human_user_id=principal.human.user_id, permission="knowledge.read")
            elif principal.is_agent:
                workspace_service.require_workspace_access(db, workspace_id, agent_id=principal.agent_id, permission="knowledge.read")
            else:
                raise HTTPException(status_code=403, detail="Workspace access requires human or agent authentication.")
        except workspace_service.WorkspacePermissionError:
            raise HTTPException(status_code=403, detail="Not a member of this workspace.")

    try:
        result = memory_service.get_context(
            db, question, requesting_agent_id, workspace_id=workspace_id, principal=principal
        )
        try:
            memories = memory_service.search_memories(
                db, question, 8, requesting_agent_id, workspace_id=workspace_id, principal=principal, allow_local_fallback=True
            )
        except Exception:
            memories = []
        notes: list[str] = []
        if memories:
            try:
                from app.services import relationship_service

                notes = relationship_service.context_notes(db, memories)
            except Exception:
                notes = []
        return {
            "context": result,
            "memories": memories,
            "knowledge_state_notes": notes,
            "agent_id": requesting_agent_id,
            "workspace_id": workspace_id,
        }
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error
    except Exception as error:
        print("GENIFFY CONTEXT ERROR:", type(error).__name__)
        raise HTTPException(status_code=502, detail="Geniffy context retrieval failed.") from error


@router.get("/")
def list_all(
    kind: str | None = Query(default=None, pattern="^(all|people|plan|pref|detail)$"),
    limit: int = Query(default=50, ge=1, le=100),
    cursor: int = Query(default=0, ge=0),
    agent_id: str | None = Query(default=None, description="Filter by agent ID"),
    sync_status: str | None = Query(
        default=None, pattern="^(pending|synced|failed)$", description="Filter by sync status"
    ),
    workspace_id: int | None = Query(default=None, description="Filter by workspace ID"),
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_principal),
):
    # Verify workspace access if provided
    if workspace_id is not None:
        try:
            if principal.is_human:
                workspace_service.require_workspace_access(db, workspace_id, human_user_id=principal.human.user_id, permission="knowledge.read")
            elif principal.is_agent:
                workspace_service.require_workspace_access(db, workspace_id, agent_id=principal.agent_id, permission="knowledge.read")
            else:
                raise HTTPException(status_code=403, detail="Workspace access requires human or agent authentication.")
        except workspace_service.WorkspacePermissionError:
            raise HTTPException(status_code=403, detail="Not a member of this workspace.")

    return memory_service.list_memories(
        db,
        kind=kind,
        limit=limit,
        cursor=cursor,
        agent_id=agent_id,
        sync_status=sync_status,
        workspace_id=workspace_id,
        principal=principal,
    )


@router.get("/{memory_id}")
def get_one(
    memory_id: int,
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_principal),
):
    return _require_memory_access(db, principal, memory_id, permission="knowledge.read")


@router.patch("/{memory_id}")
def correct(
    memory_id: int,
    data: MemoryCorrect,
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_principal),
):
    _require_memory_access(db, principal, memory_id, permission="knowledge.update_own")

    # Authenticated actor: agent credentials are authoritative (a
    # mismatched body agent_id is rejected); administrators may record
    # the actor named in the body, validated by the service.
    actor_agent_id = effective_agent_id(principal, data.agent_id)
    try:
        return memory_service.correct_memory(db, memory_id, data.text, actor_agent_id)
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error
    except MemoryNotFoundError as error:
        raise HTTPException(status_code=404, detail="Memory not found.") from error
    except GeniffySyncError as error:
        raise HTTPException(status_code=502, detail="Geniffy correction failed.") from error


@router.delete("/{memory_id}")
def delete(
    memory_id: int,
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_principal),
):
    _require_memory_access(db, principal, memory_id, permission="knowledge.delete_own")
    _check_memory_author(principal, db, memory_id)
    try:
        return memory_service.delete_memory(db, memory_id)
    except MemoryNotFoundError as error:
        raise HTTPException(status_code=404, detail="Memory not found.") from error
    except GeniffySyncError as error:
        raise HTTPException(status_code=502, detail=str(error)) from error


@router.post("/{memory_id}/retry-sync")
def retry_sync(
    memory_id: int,
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_principal),
):
    _require_memory_access(db, principal, memory_id, permission="knowledge.update_own")
    _check_memory_author(principal, db, memory_id)
    try:
        memory = memory_service.retry_sync(db, memory_id)
        if memory["sync_status"] != "synced":
            # Still failing: hand off to the background worker for
            # bounded exponential-backoff retries instead of losing it.
            from app.services.job_service import enqueue_memory_sync

            enqueue_memory_sync(db, memory["id"], actor_id=principal.agent_id or principal.username or "")
        return {
            "status": "saved" if memory["sync_status"] == "synced" else "sync_failed",
            "memory": memory,
            "sync_status": memory["sync_status"],
            "sync_error": memory["sync_error"],
        }
    except MemoryNotFoundError as error:
        raise HTTPException(status_code=404, detail="Memory not found.") from error
    except GeniffySyncError as error:
        raise HTTPException(status_code=502, detail="Geniffy synchronization failed.") from error
