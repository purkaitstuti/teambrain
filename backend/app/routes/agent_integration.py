"""Standardized external-agent integration interface.

Thin, stable wrappers over the existing memory services so external AI
agents (any framework) can:
- fetch pre-task context for a task description (POST /api/agent/context)
- submit post-task knowledge (POST /api/agent/knowledge)
- search shared memory (GET /api/agent/search)

Agent registration/identification stays on /api/agents. These endpoints do
not duplicate business logic: they validate input, delegate to
memory_service, and shape a consistent response/error envelope.
"""

import re

from fastapi import APIRouter, Depends, Header, HTTPException, Query
from pydantic import BaseModel, Field, field_validator
from sqlalchemy.orm import Session

from app.db.database import get_db
from app.security import Principal, effective_agent_id, get_principal
from app.services import idempotency_service, memory_service, workspace_service

router = APIRouter(prefix="/api/agent", tags=["Agent Integration"])

ALLOWED_KINDS = {"people", "plan", "pref", "detail"}

_TRANSIENT_RE = re.compile(r"^(done|ok|okay|wip|working on|in progress|still working|progress)\b")


def _possibly_transient(content: str) -> bool:
    """Heuristic only: short status-like messages are flagged for future
    agents, never rejected. Short legitimate knowledge whose text does not
    look like a status update is unaffected."""
    text = content.strip().lower().rstrip(".!")
    if len(text.split()) > 12:
        return False
    return bool(_TRANSIENT_RE.match(text))


class AgentContextRequest(BaseModel):
    agent_id: str = Field(min_length=1, max_length=100)
    task: str = Field(min_length=1, max_length=2000)
    project: str | None = Field(default=None, max_length=200)
    workspace_id: int | None = None
    metadata: dict | None = None
    limit: int = Field(default=5, ge=1, le=50)

    @field_validator("task")
    @classmethod
    def task_not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("task must not be empty")
        return value


class KnowledgeCreate(BaseModel):
    agent_id: str = Field(min_length=1, max_length=100)
    content: str = Field(min_length=1, max_length=2000000)
    title: str | None = Field(default=None, max_length=500)
    task_ref: str | None = Field(default=None, max_length=2000)
    category: str | None = Field(default=None, max_length=50)
    metadata: dict | None = None
    allow_duplicate: bool = False
    supersedes_memory_id: int | None = None
    updates_memory_id: int | None = None
    derived_from_memory_ids: list[int] | None = None
    depends_on_memory_ids: list[int] | None = None
    workspace_id: int | None = None
    project_id: int | None = None
    tags: list[str] | None = None
    importance: str | None = Field(default=None, pattern="^(low|medium|high|critical)$")
    visibility: str = Field(default="shared", pattern="^(shared|private)$")

    @field_validator("content")
    @classmethod
    def content_not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("content must not be empty")
        return value


def _check_workspace_perm(db: Session, principal: Principal, workspace_id: int | None, permission: str) -> None:
    if workspace_id is None:
        return
    try:
        if principal.is_agent:
            workspace_service.require_workspace_access(db, workspace_id, agent_id=principal.agent_id, permission=permission)
        elif principal.is_human:
            workspace_service.require_workspace_access(db, workspace_id, human_user_id=principal.human.user_id, permission=permission)
        elif principal.can_administer:
            return
        else:
            raise HTTPException(status_code=403, detail="Workspace access requires human, agent, or admin authentication.")
    except workspace_service.WorkspacePermissionError:
        raise HTTPException(status_code=403, detail="Insufficient workspace permissions.")


@router.post("/context")
def agent_context(
    data: AgentContextRequest,
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_principal),
):
    """Pre-task context: validate agent, retrieve shared semantic context
    (all agents) plus the attributed memories it came from."""
    agent_id = effective_agent_id(principal, data.agent_id)
    _check_workspace_perm(db, principal, data.workspace_id, "knowledge.read")
    try:
        context = memory_service.get_context(
            db, data.task, agent_id, limit=data.limit, workspace_id=data.workspace_id, principal=principal
        )
        memories = memory_service.search_memories(
            db, data.task, data.limit, agent_id, workspace_id=data.workspace_id, principal=principal
        )
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error
    except Exception as error:
        print("GENIFFY CONTEXT ERROR:", type(error).__name__)
        raise HTTPException(status_code=502, detail="Geniffy context retrieval failed.") from error
    notes: list[str] = []
    try:
        from app.services import relationship_service

        notes = relationship_service.context_notes(db, memories)
    except Exception as error:
        print("CONTEXT NOTES UNAVAILABLE:", type(error).__name__)
    return {
        "agent_id": agent_id,
        "task": data.task,
        "project": data.project,
        "context": context,
        "memories": memories,
        "knowledge_state_notes": notes,
    }


@router.post("/knowledge")
def save_knowledge(
    data: KnowledgeCreate,
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_principal),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
):
    """Post-task knowledge submission through the existing memory service.

    Categories: any label is accepted and stored normalized (lowercased) in
    metadata["category"] - e.g. decision, bug_report, bug_resolution,
    architecture, implementation, convention, known_limitation,
    lesson_learned, unresolved_problem. The Geniffy kinds (people, plan,
    pref, detail) additionally set the memory kind.

    Duplicate detection: before creating, existing shared memories are
    checked (see memory_service.check_duplicate). A highly similar existing
    memory returns status="duplicate" with the original record (author
    attribution preserved) and deterministic similarity metrics - nothing
    is copied, overwritten or deleted. Moderately similar knowledge is
    still saved, with related_memories attached. Set allow_duplicate=true
    to bypass the check. If the check itself is unavailable, saving
    proceeds and duplicate_check="unavailable" says so.

    Quality: very short status-like submissions (e.g. "done", "working on
    it") are still saved but flagged metadata.possibly_transient=true so
    future agents can deprioritize them. Short legitimate knowledge is
    never rejected for length alone.

    Synchronization failure is reported honestly as status=sync_failed
    (the record is persisted locally and can be retried); persistence
    failure raises instead of returning a false success.

    Workspace: if workspace_id is provided, the memory is scoped to that
    workspace and the requesting principal must have knowledge.create
    permission in that workspace.
    """
    agent_id = effective_agent_id(principal, data.agent_id)
    human_user_id = principal.human.user_id if principal.is_human else None

    # Handle workspace (accept project_id as an alias for workspace_id)
    workspace_id = data.workspace_id if data.workspace_id is not None else data.project_id
    _check_workspace_perm(db, principal, workspace_id, "knowledge.create")

    _idem_payload = data.model_dump()
    if idempotency_key:
        _stored, _conflict = idempotency_service.lookup(
            db, "agent.knowledge", idempotency_key, agent_id, _idem_payload
        )
        if _conflict:
            raise HTTPException(status_code=409, detail="Idempotency-Key already used with a different payload for this agent.")
        if _stored is not None:
            return _stored

    metadata = dict(data.metadata or {})
    if data.visibility == "private":
        metadata["visibility"] = "private"
    else:
        metadata.setdefault("visibility", "shared")
    if data.task_ref and "task_ref" not in metadata:
        metadata["task_ref"] = data.task_ref
    if data.tags:
        metadata["tags"] = [str(t).strip().lower() for t in data.tags if str(t).strip()][:20]
    if data.importance:
        metadata["importance"] = data.importance
    kind = None
    if data.category and data.category.strip():
        normalized_category = data.category.strip().lower()
        metadata.setdefault("category", normalized_category)
        if normalized_category in ALLOWED_KINDS:
            kind = normalized_category
    if _possibly_transient(data.content):
        metadata["possibly_transient"] = True
    try:
        duplicate_check = "skipped"
        related_memories: list = []
        similarity = None
        if not data.allow_duplicate:
            check = memory_service.check_duplicate(
                db, data.content, data.title, agent_id, workspace_id=workspace_id, principal=principal
            )
            duplicate_check = check["outcome"]
            if check["outcome"] == "duplicate":
                existing = check["existing"]
                return {
                    "status": "duplicate",
                    "duplicate": True,
                    "agent_id": agent_id,
                    "existing_memory_id": existing.get("db_id") or existing.get("id"),
                    "existing_memory": existing,
                    "similarity": check["metrics"],
                    "duplicate_check": "duplicate",
                    "message": (
                        "A highly similar memory already exists; no new copy was stored. "
                        "Add meaningful new information, set allow_duplicate=true, or update "
                        "the existing memory via PATCH /api/memories/{id}."
                    ),
                }
            related_memories = check["related"]
            similarity = check["metrics"]
        memory = memory_service.create_memory(
            db,
            data.content,
            data.title,
            agent_id,
            kind=kind,
            metadata=metadata,
            human_user_id=human_user_id,
            workspace_id=workspace_id,
        )
        # Task 6: explicit lifecycle declarations + best-effort analysis.
        # Optional intelligence never fails an otherwise saved submission.
        intelligence: list[dict] = []
        try:
            from app.models.memory_relationship import REL_DEPENDS_ON, REL_DERIVED_FROM, REL_SUPERSEDES, REL_UPDATES
            from app.services import relationship_service

            declared: list[tuple[int, str]] = []
            if data.supersedes_memory_id:
                declared.append((data.supersedes_memory_id, REL_SUPERSEDES))
            if data.updates_memory_id:
                declared.append((data.updates_memory_id, REL_UPDATES))
            for derived_id in data.derived_from_memory_ids or []:
                declared.append((derived_id, REL_DERIVED_FROM))
            for dep_id in data.depends_on_memory_ids or []:
                declared.append((dep_id, REL_DEPENDS_ON))
            for other_id, rel_type in declared:
                rel, _created = relationship_service.declare_relationship(
                    db,
                    memory["id"],
                    other_id,
                    rel_type,
                    actor_agent_id=agent_id,
                    actor_kind="agent" if principal.is_agent else "admin",
                    actor_label=agent_id,
                    explanation=f"Explicitly declared by submitting agent {agent_id}.",
                )
                intelligence.append(relationship_service.relationship_to_dict(db, rel))
            analysis = relationship_service.analyze_memory_best_effort(db, memory["id"], agent_id)
            intelligence.extend(analysis.get("created") or [])
            if analysis.get("warnings"):
                intelligence.append({"warnings": analysis["warnings"]})
        except Exception as error:
            print("INTELLIGENCE SKIPPED:", type(error).__name__)
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error
    except Exception as error:
        print("MEMORY STORAGE ERROR:", type(error).__name__)
        raise HTTPException(status_code=500, detail="Memory storage failed.") from error
    synced = memory["sync_status"] == "synced"
    response = {
        "status": "saved" if synced else "sync_failed",
        "agent_id": agent_id,
        "memory_id": memory["id"],
        "db_id": memory["db_id"],
        "source_id": memory["geniffy_source_id"],
        "sync_status": memory["sync_status"],
        "sync_error": memory["sync_error"],
        "duplicate_check": duplicate_check,
        "related_memories": related_memories,
        "relationships": intelligence,
        "message": (
            "Knowledge saved and synchronized."
            if synced
            else "Knowledge stored locally; Geniffy synchronization failed and can be retried."
        ),
        "memory": memory,
    }
    if duplicate_check == "related":
        response["similarity"] = similarity
    if idempotency_key:
        idempotency_service.store(
            db, "agent.knowledge", idempotency_key, agent_id, _idem_payload,
            200, response, resource_id=memory["id"],
        )
    return response


@router.get("/search")
def agent_search(
    query: str = Query(min_length=1, max_length=2000),
    agent_id: str = Query(min_length=1, max_length=100),
    limit: int = Query(default=5, ge=1, le=50),
    workspace_id: int | None = Query(default=None),
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_principal),
):
    """Memory lookup independent of the pre-task workflow. The requesting
    agent must be registered; results span all authorized agents and keep each
    memory's original author attribution."""
    requesting_agent_id = effective_agent_id(principal, agent_id)
    _check_workspace_perm(db, principal, workspace_id, "knowledge.read")
    try:
        results = memory_service.search_memories(
            db, query, limit, requesting_agent_id, workspace_id=workspace_id, principal=principal
        )
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error
    except Exception as error:
        print("GENIFFY SEARCH ERROR:", type(error).__name__)
        raise HTTPException(status_code=502, detail="Geniffy search failed.") from error
    return {
        "agent_id": requesting_agent_id,
        "workspace_id": workspace_id,
        "query": query,
        "results": results,
    }
