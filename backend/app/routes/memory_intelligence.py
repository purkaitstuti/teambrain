"""Memory intelligence API (Task 6): relationships, consolidations, review.

- Agents (authenticated) may declare relationships, re-run analysis on
  their own memories, create consolidations, and read relationship /
  consolidation state involving shared knowledge.
- Administrators additionally review pending items: approve/reject
  relationships (including proposed supersession) and consolidations,
  and resolve contradictions. Agent credentials can never approve
  privileged review actions (``403`` via ``require_admin``).
"""

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.db.database import get_db
from app.models.memory import Memory
from app.models.memory_relationship import RELATIONSHIP_TYPES
from app.security import Principal, effective_agent_id, get_principal, require_admin
from app.services import consolidation_service, memory_service, relationship_service, workspace_service
from app.services.consolidation_service import ConsolidationNotFoundError
from app.services.relationship_service import RelationshipNotFoundError

router = APIRouter(tags=["Memory Intelligence"])


class RelationshipDeclare(BaseModel):
    agent_id: str | None = Field(default=None, max_length=100)
    source_memory_id: int
    target_memory_id: int
    relationship_type: str = Field(pattern="^(duplicate_of|related_to|contradicts|supersedes|updates|derived_from|resolves|depends_on)$")
    explanation: str | None = Field(default=None, max_length=2000)


class ConsolidationCreate(BaseModel):
    agent_id: str | None = Field(default=None, max_length=100)
    title: str = Field(min_length=1, max_length=500)
    source_memory_ids: list[int] = Field(min_length=1, max_length=20)


class ReviewDecision(BaseModel):
    decision: str = Field(pattern="^(approve|reject|resolve)$")
    reason: str | None = Field(default=None, max_length=2000)


def _actor(principal: Principal, supplied_agent_id: str | None) -> tuple[str | None, str, str]:
    agent_id = effective_agent_id(principal, supplied_agent_id)
    if principal.is_agent:
        return agent_id, "agent", agent_id
    if principal.is_human:
        return agent_id, "human", principal.human.name if principal.human else "human"
    if principal.is_admin:
        return agent_id, "admin", principal.username or "admin"
    return agent_id, "system", "system"


def _check_memory_access(principal: Principal, db: Session, memory_id: int) -> object:
    record = db.get(Memory, memory_id)
    if record is None or not memory_service._retrievable(record):
        raise HTTPException(status_code=404, detail="Memory not found.")
    if not workspace_service.can_access_memory(
        db, record, principal=principal, permission="knowledge.read"
    ):
        raise HTTPException(status_code=403, detail="Not authorized to access this memory.")
    return record


def _visible_source(db: Session, principal: Principal, memory_id: int) -> bool:
    record = db.get(Memory, memory_id)
    return bool(record is not None and memory_service._retrievable(record)
                and workspace_service.can_access_memory(db, record, principal=principal))


def _visible_consolidation(db: Session, principal: Principal, item) -> bool:
    return bool(item.source_memory_ids) and all(_visible_source(db, principal, memory_id) for memory_id in item.source_memory_ids)


@router.get("/api/memories/{memory_id}/relationships")
def memory_relationships(
    memory_id: int,
    include_rejected: bool = Query(default=False),
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_principal),
):
    _check_memory_access(principal, db, memory_id)
    rows = relationship_service.list_for_memory(db, memory_id, include_rejected=include_rejected)
    return {
        "memory_id": memory_id,
        "relationships": [relationship_service.relationship_to_dict(db, r) for r in rows if _visible_source(db, principal, r.source_memory_id) and _visible_source(db, principal, r.target_memory_id)],
    }


@router.post("/api/agent/memories/{memory_id}/analyze")
def analyze_memory(
    memory_id: int,
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_principal),
):
    """Re-run relationship analysis for one memory. Owner agent or admin.
    Best-effort: Geniffy outages return warnings, never a 500."""
    record = _check_memory_access(principal, db, memory_id)
    if principal.is_agent and record.agent_id != principal.agent_id:
        raise HTTPException(status_code=403, detail="Agents may only analyze their own memories.")
    actor_agent_id = principal.agent_id if principal.is_agent else record.agent_id
    result = relationship_service.analyze_memory_best_effort(db, memory_id, actor_agent_id, principal=principal)
    return {"memory_id": memory_id, **result}


@router.post("/api/agent/relationships")
def declare_relationship(
    data: RelationshipDeclare,
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_principal),
):
    agent_id, actor_kind, actor_label = _actor(principal, data.agent_id)
    _check_memory_access(principal, db, data.source_memory_id)
    _check_memory_access(principal, db, data.target_memory_id)
    try:
        rel, created = relationship_service.declare_relationship(
            db,
            data.source_memory_id,
            data.target_memory_id,
            data.relationship_type,
            actor_agent_id=agent_id,
            actor_kind=actor_kind,
            actor_label=actor_label,
            explanation=data.explanation or "",
        )
    except LookupError as error:
        raise HTTPException(status_code=404, detail="Source or target memory not found.") from error
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error
    return {"relationship": relationship_service.relationship_to_dict(db, rel), "created": created}


@router.get("/api/agent/relationships")
def list_all_relationships(
    status: str | None = Query(default=None, pattern="^(candidate|confirmed|rejected|resolved)$"),
    relationship_type: str | None = Query(default=None),
    memory_id: int | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_principal),
):
    if relationship_type and relationship_type not in RELATIONSHIP_TYPES:
        raise HTTPException(status_code=422, detail="Unknown relationship_type.")
    def visible(row):
        return (_visible_source(db, principal, row.source_memory_id)
                and _visible_source(db, principal, row.target_memory_id))

    filters = dict(status=status, rel_type=relationship_type, memory_id=memory_id,
                   limit=limit, offset=offset, visibility_filter=visible)
    rows, total = relationship_service.list_relationships(
        db, agent_id=principal.agent_id if principal.is_agent else None, **filters
    )
    if principal.is_agent and memory_id and total == 0:
        rows, total = relationship_service.list_relationships(db, **filters)
    return {"relationships": [relationship_service.relationship_to_dict(db, r) for r in rows], "total": total}


@router.post("/api/agent/consolidations")
def create_consolidation(
    data: ConsolidationCreate,
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_principal),
):
    agent_id, actor_kind, actor_label = _actor(principal, data.agent_id)
    for memory_id in data.source_memory_ids:
        _check_memory_access(principal, db, memory_id)
    try:
        item, created = consolidation_service.create_consolidation(
            db,
            data.source_memory_ids,
            data.title,
            actor_agent_id=agent_id,
            actor_kind=actor_kind,
            actor_label=actor_label,
        )
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error
    return {"consolidation": consolidation_service.consolidation_to_dict(db, item), "created": created}


@router.get("/api/agent/consolidations")
def list_all_consolidations(
    status: str | None = Query(default=None, pattern="^(candidate|published|rejected|stale)$"),
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_principal),
):
    rows, total = consolidation_service.list_consolidations(
        db, status=status, limit=limit, offset=offset,
        visibility_filter=lambda row: _visible_consolidation(db, principal, row),
    )
    return {
        "consolidations": [consolidation_service.consolidation_to_dict(db, r) for r in rows],
        "total": total,
    }


@router.get("/api/agent/consolidations/{consolidation_id}")
def get_one_consolidation(
    consolidation_id: int,
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_principal),
):
    item = consolidation_service.get_consolidation(db, consolidation_id)
    if item is None or not _visible_consolidation(db, principal, item):
        raise HTTPException(status_code=404, detail="Consolidation not found.")
    consolidation_service.refresh_staleness(db, item)
    return consolidation_service.consolidation_to_dict(db, item)


@router.get("/api/admin/review-queue")
def review_queue(
    db: Session = Depends(get_db),
    principal: Principal = Depends(require_admin),
):
    queue = relationship_service.review_queue(db)
    consolidations, _total = consolidation_service.list_consolidations(
        db, status="candidate", limit=50, offset=0
    )
    stale, _stale_total = consolidation_service.list_consolidations(
        db, status="stale", limit=50, offset=0
    )
    return {
        "relationships": [r for r in queue["relationships"] if _visible_source(db, principal, r["source_memory_id"]) and _visible_source(db, principal, r["target_memory_id"])],
        "consolidations": [consolidation_service.consolidation_to_dict(db, c) for c in consolidations if _visible_consolidation(db, principal, c)],
        "stale_consolidations": [consolidation_service.consolidation_to_dict(db, c) for c in stale if _visible_consolidation(db, principal, c)],
    }


@router.post("/api/admin/relationships/{relationship_id}/review")
def review_relationship(
    relationship_id: int,
    data: ReviewDecision,
    db: Session = Depends(get_db),
    principal: Principal = Depends(require_admin),
):
    existing = relationship_service.get_relationship(db, relationship_id)
    if existing is None or not (_visible_source(db, principal, existing.source_memory_id) and _visible_source(db, principal, existing.target_memory_id)):
        raise HTTPException(status_code=404, detail="Relationship not found.")
    try:
        rel = relationship_service.review_relationship(
            db, relationship_id, data.decision, principal.username or "admin", data.reason
        )
    except RelationshipNotFoundError as error:
        raise HTTPException(status_code=404, detail="Relationship not found.") from error
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error
    return {"relationship": relationship_service.relationship_to_dict(db, rel)}


@router.post("/api/admin/consolidations/{consolidation_id}/review")
def review_consolidation(
    consolidation_id: int,
    data: ReviewDecision,
    db: Session = Depends(get_db),
    principal: Principal = Depends(require_admin),
):
    if data.decision == "resolve":
        raise HTTPException(status_code=400, detail="Consolidations are approved or rejected, not resolved.")
    existing = consolidation_service.get_consolidation(db, consolidation_id)
    if existing is None or not _visible_consolidation(db, principal, existing):
        raise HTTPException(status_code=404, detail="Consolidation not found.")
    try:
        item = consolidation_service.review_consolidation(
            db, consolidation_id, data.decision, principal.username or "admin", data.reason
        )
    except ConsolidationNotFoundError as error:
        raise HTTPException(status_code=404, detail="Consolidation not found.") from error
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error
    return {"consolidation": consolidation_service.consolidation_to_dict(db, item)}
