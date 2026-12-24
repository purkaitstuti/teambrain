from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.models.memory import Memory
from app.models.memory_history import MemoryHistory


def create(db: Session, memory: Memory) -> Memory:
    db.add(memory)
    db.commit()
    db.refresh(memory)
    return memory


def save(db: Session, memory: Memory) -> Memory:
    db.add(memory)
    db.commit()
    db.refresh(memory)
    return memory


def get_by_id(db: Session, memory_id: int, include_deleted: bool = False) -> Memory | None:
    memory = db.get(Memory, memory_id)
    if memory is None:
        return None
    if memory.deleted_at is not None and not include_deleted:
        return None
    return memory


def get_by_geniffy_id(db: Session, geniffy_id: int) -> Memory | None:
    return db.scalar(
        select(Memory).where(Memory.geniffy_id == geniffy_id, Memory.deleted_at.is_(None))
    )


def get_by_geniffy_source_id(db: Session, source_id: str) -> Memory | None:
    return db.scalar(
        select(Memory).where(
            Memory.geniffy_source_id == source_id, Memory.deleted_at.is_(None)
        )
    )


def list_memories(
    db: Session,
    kind: str | None = None,
    agent_id: str | None = None,
    sync_status: str | None = None,
    workspace_id: int | None = None,
    allowed_workspace_ids: list[int] | None = None,
    visibility_filter=None,
    recovery_only: bool = False,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[Memory], int]:
    query = select(Memory).where(Memory.deleted_at.is_(None))
    count_query = select(func.count()).select_from(Memory).where(Memory.deleted_at.is_(None))
    visible = (
        func.coalesce(Memory.extra_metadata["deletion_pending"].as_boolean(), False).is_(False),
        func.coalesce(Memory.extra_metadata["correction_pending"].as_boolean(), False).is_(False),
        func.coalesce(Memory.extra_metadata["backfilled_from_geniffy"].as_boolean(), False).is_(False),
        Memory.lifecycle_status != "superseded",
    )
    if recovery_only:
        visible += (Memory.sync_status.in_(["pending", "failed"]), Memory.last_sync_at.is_(None),
                    Memory.geniffy_id.is_(None), Memory.geniffy_source_id.is_(None))
    query = query.where(*visible)
    count_query = count_query.where(*visible)
    if kind and kind != "all":
        query = query.where(Memory.kind == kind)
        count_query = count_query.where(Memory.kind == kind)
    if agent_id:
        query = query.where(Memory.agent_id == agent_id)
        count_query = count_query.where(Memory.agent_id == agent_id)
    if sync_status:
        query = query.where(Memory.sync_status == sync_status)
        count_query = count_query.where(Memory.sync_status == sync_status)
    if workspace_id is not None:
        query = query.where(Memory.workspace_id == workspace_id)
        count_query = count_query.where(Memory.workspace_id == workspace_id)
    elif allowed_workspace_ids is not None:
        if allowed_workspace_ids:
            ws_clause = or_(Memory.workspace_id.is_(None), Memory.workspace_id.in_(allowed_workspace_ids))
        else:
            ws_clause = Memory.workspace_id.is_(None)
        query = query.where(ws_clause)
        count_query = count_query.where(ws_clause)

    query = query.order_by(Memory.created_at.desc(), Memory.id.desc())
    if visibility_filter is not None:
        all_rows = [row for row in db.scalars(query).all() if visibility_filter(row)]
        total = len(all_rows)
        return all_rows[offset : offset + limit], total

    total = db.scalar(count_query) or 0
    query = query.offset(offset).limit(limit)
    return list(db.scalars(query).all()), int(total)


def add_history(db: Session, history: MemoryHistory) -> MemoryHistory:
    db.add(history)
    db.commit()
    db.refresh(history)
    return history


def list_history(db: Session, memory_id: int) -> list[MemoryHistory]:
    query = (
        select(MemoryHistory)
        .where(MemoryHistory.memory_id == memory_id)
        .order_by(MemoryHistory.created_at, MemoryHistory.id)
    )
    return list(db.scalars(query).all())
