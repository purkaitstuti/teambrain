import os
from datetime import datetime, timezone

from fastapi.encoders import jsonable_encoder
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.agent import utcnow
from app.models.memory import (
    SYNC_FAILED,
    SYNC_PENDING,
    SYNC_SYNCED,
    Memory,
)
from app.models.memory_history import MemoryHistory
from app.repositories import agent_repository, memory_repository
from app.services import geniffy_service
from app.services.agent_service import get_agent_labels


class MemoryNotFoundError(LookupError):
    pass


class GeniffySyncError(RuntimeError):
    pass


def _epoch(value: datetime | None) -> float | None:
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.timestamp()


def _safe_error(error: Exception) -> str:
    message = str(error)
    key = os.getenv("GENIFFY_API_KEY", "")
    if key:
        message = message.replace(key, "[REDACTED]")
    return f"{type(error).__name__}: {message}"[:1000]


def memory_to_dict(db: Session, memory: Memory, include_history: bool = False) -> dict:
    agent = None
    if memory.agent_id:
        agent = agent_repository.get_by_agent_id(db, memory.agent_id)
    labels = None
    if agent is not None:
        labels = {
            "agent_id": agent.agent_id,
            "agent_name": agent.name,
            "agent_type": agent.type,
        }
    result = {
        "id": memory.id,
        "db_id": memory.id,
        "geniffy_id": memory.geniffy_id,
        "geniffy_source_id": memory.geniffy_source_id,
        "source_id": memory.geniffy_source_id,
        "title": memory.title,
        "text": memory.content,
        "content": memory.content,
        "kind": memory.kind,
        "agent_id": memory.agent_id,
        "agent_name": agent.name if agent else None,
        "agent_type": agent.type if agent else None,
        "labels": labels,
        "metadata": memory.extra_metadata or {},
        "sync_status": memory.sync_status,
        "sync_error": memory.sync_error,
        "sync_attempts": memory.sync_attempts,
        "last_sync_at": _epoch(memory.last_sync_at),
        "deleted_at": _epoch(memory.deleted_at),
        "created_at": _epoch(memory.created_at),
        "updated_at": _epoch(memory.updated_at),
    }
    if include_history:
        result["history"] = [
            {
                "text": entry.new_content,
                "previous_text": entry.previous_content,
                "agent_id": entry.actor_agent_id,
                "learned_at": _epoch(entry.created_at),
                "status": "corrected",
            }
            for entry in memory_repository.list_history(db, memory.id)
        ]
    return result


def _resolve_agent_id(db: Session, agent_id: str | None) -> str | None:
    if not agent_id:
        return None
    if agent_repository.get_by_agent_id(db, agent_id) is None:
        raise ValueError(f"Unknown agent_id: {agent_id}")
    return agent_id


def _extract_source_ref(result) -> tuple[int | None, str | None]:
    geniffy_id = None
    source_ref = None
    if isinstance(result, dict):
        candidate_id = result.get("id")
        candidate_source = result.get("source_id") or result.get("source_ref")
        if isinstance(candidate_id, int):
            geniffy_id = candidate_id
        if candidate_source is not None:
            source_ref = str(candidate_source)
        elif isinstance(candidate_id, str):
            source_ref = candidate_id
    else:
        candidate_id = getattr(result, "id", None)
        candidate_source = getattr(result, "source_id", None)
        if isinstance(candidate_id, int):
            geniffy_id = candidate_id
        if candidate_source is not None:
            source_ref = str(candidate_source)
        elif isinstance(candidate_id, str):
            source_ref = candidate_id
    return geniffy_id, source_ref


def _apply_geniffy_result(memory: Memory, result, *, store_source_ref: bool = True) -> None:
    geniffy_id, source_ref = _extract_source_ref(result)
    if geniffy_id is not None:
        memory.geniffy_id = geniffy_id
    if store_source_ref and source_ref is not None:
        memory.geniffy_source_id = source_ref


def _mark_failed(db: Session, memory: Memory, error: Exception) -> Memory:
    memory.sync_status = SYNC_FAILED
    memory.sync_error = _safe_error(error)
    memory.sync_attempts = (memory.sync_attempts or 0) + 1
    db.commit()
    db.refresh(memory)
    return memory


def _mark_synced(db: Session, memory: Memory) -> Memory:
    memory.sync_status = SYNC_SYNCED
    memory.sync_error = None
    memory.sync_attempts = (memory.sync_attempts or 0) + 1
    memory.last_sync_at = utcnow()
    db.commit()
    db.refresh(memory)
    return memory


def resolve_memory(db: Session, memory_id: int, include_deleted: bool = False) -> Memory | None:
    record = memory_repository.get_by_id(db, memory_id, include_deleted=include_deleted)
    if record is not None:
        return record
    record = memory_repository.get_by_geniffy_id(db, memory_id)
    if record is not None:
        return record
    if include_deleted:
        return memory_repository.get_by_id(db, memory_id, include_deleted=True)
    return None


def _backfill_from_geniffy_dict(db: Session, item: dict) -> Memory | None:
    text = item.get("text") or item.get("content")
    if not text:
        return None
    source = item.get("source") or {}
    source_id = source.get("id") if isinstance(source, dict) else None
    geniffy_id = item.get("id") if isinstance(item.get("id"), int) else None
    labels = source.get("labels") if isinstance(source, dict) else None
    agent_id = None
    if isinstance(labels, dict) and labels.get("agent_id"):
        if agent_repository.get_by_agent_id(db, labels["agent_id"]) is not None:
            agent_id = labels["agent_id"]
    memory = Memory(
        title=item.get("about") or source.get("title") if isinstance(source, dict) else item.get("about"),
        content=text,
        kind=item.get("kind"),
        agent_id=agent_id,
        geniffy_id=geniffy_id,
        geniffy_source_id=str(source_id) if source_id is not None else None,
        extra_metadata={"backfilled_from_geniffy": True},
        sync_status=SYNC_SYNCED,
        sync_attempts=1,
        last_sync_at=utcnow(),
    )
    try:
        return memory_repository.create(db, memory)
    except IntegrityError:
        db.rollback()
        existing = None
        if geniffy_id is not None:
            existing = memory_repository.get_by_geniffy_id(db, geniffy_id)
        if existing is None and source_id is not None:
            existing = memory_repository.get_by_geniffy_source_id(db, str(source_id))
        return existing


def _resolve_or_backfill(db: Session, memory_id: int) -> Memory:
    record = resolve_memory(db, memory_id)
    if record is not None:
        return record
    deleted = memory_repository.get_by_id(db, memory_id, include_deleted=True)
    if deleted is not None and deleted.deleted_at is not None:
        raise MemoryNotFoundError(f"Memory {memory_id} not found")
    try:
        detail = geniffy_service.get_memory(memory_id)
    except Exception as error:
        if "not found" in str(error).lower() or "404" in str(error):
            raise MemoryNotFoundError(f"Memory {memory_id} not found") from error
        raise GeniffySyncError(_safe_error(error)) from error
    item = jsonable_encoder(detail)
    if isinstance(item, dict):
        item.setdefault("id", memory_id)
    record = _backfill_from_geniffy_dict(db, item) if isinstance(item, dict) else None
    if record is None:
        raise MemoryNotFoundError(f"Memory {memory_id} not found")
    return record


def create_memory(db: Session, text: str, title: str | None, agent_id: str | None) -> dict:
    agent_id = _resolve_agent_id(db, agent_id)
    memory = Memory(
        title=title,
        content=text,
        agent_id=agent_id,
        extra_metadata={},
        sync_status=SYNC_PENDING,
        sync_attempts=0,
    )
    memory_repository.create(db, memory)
    labels = get_agent_labels(db, agent_id) if agent_id else None
    try:
        result = geniffy_service.save_memory(text, title, labels)
        _apply_geniffy_result(memory, result)
        db.commit()
        db.refresh(memory)
        _mark_synced(db, memory)
    except Exception as error:
        print("GENIFFY SAVE ERROR:", _safe_error(error))
        _mark_failed(db, memory, error)
    return memory_to_dict(db, memory)


def retry_sync(db: Session, memory_id: int) -> dict:
    memory = _resolve_or_backfill(db, memory_id)
    if memory.deleted_at is not None:
        raise MemoryNotFoundError(f"Memory {memory_id} not found")
    if memory.sync_status == SYNC_SYNCED and (memory.geniffy_source_id or memory.geniffy_id):
        return memory_to_dict(db, memory)
    if memory.geniffy_source_id or memory.geniffy_id:
        return memory_to_dict(db, _mark_synced(db, memory))
    labels = get_agent_labels(db, memory.agent_id) if memory.agent_id else None
    try:
        result = geniffy_service.save_memory(memory.content, memory.title, labels)
        _apply_geniffy_result(memory, result)
        db.commit()
        db.refresh(memory)
        _mark_synced(db, memory)
    except Exception as error:
        print("GENIFFY RETRY ERROR:", _safe_error(error))
        _mark_failed(db, memory, error)
    return memory_to_dict(db, memory)


def list_memories(
    db: Session,
    kind: str | None = None,
    limit: int = 50,
    cursor: int = 0,
    agent_id: str | None = None,
    sync_status: str | None = None,
) -> dict:
    rows, total = memory_repository.list_memories(
        db, kind=kind, agent_id=agent_id, sync_status=sync_status, limit=limit, offset=cursor
    )
    next_cursor = cursor + len(rows) if cursor + len(rows) < total else None
    return {
        "memories": [memory_to_dict(db, row) for row in rows],
        "total": total,
        "next_cursor": next_cursor,
        "agent_id": agent_id,
        "sync_status": sync_status,
    }


def get_memory_detail(db: Session, memory_id: int) -> dict:
    memory = _resolve_or_backfill(db, memory_id)
    return memory_to_dict(db, memory, include_history=True)


def search_memories(
    db: Session, query: str, limit: int = 5, agent_id: str | None = None
) -> list[dict]:
    labels = get_agent_labels(db, agent_id) if agent_id else None
    raw_results = geniffy_service.search_memories(query, limit, labels)
    items = jsonable_encoder(raw_results)
    if not isinstance(items, list):
        items = [items]
    enriched: list[dict] = []
    for item in items:
        if not isinstance(item, dict):
            enriched.append({"text": str(item), "db_id": None})
            continue
        record = None
        geniffy_id = item.get("id") if isinstance(item.get("id"), int) else None
        source = item.get("source") or {}
        source_id = source.get("id") if isinstance(source, dict) else None
        if geniffy_id is not None:
            record = memory_repository.get_by_geniffy_id(db, geniffy_id)
        if record is None and source_id is not None:
            record = memory_repository.get_by_geniffy_source_id(db, str(source_id))
        if record is None:
            record = _backfill_from_geniffy_dict(db, item)
        if record is not None:
            if geniffy_id is not None and record.geniffy_id is None:
                record.geniffy_id = geniffy_id
                memory_repository.save(db, record)
            merged = dict(item)
            merged.update(memory_to_dict(db, record))
            merged["status"] = item.get("status", record.sync_status)
            enriched.append(merged)
        else:
            merged = dict(item)
            merged["db_id"] = None
            enriched.append(merged)
    return enriched


def get_context(db: Session, question: str, agent_id: str | None = None):
    labels = get_agent_labels(db, agent_id) if agent_id else None
    return geniffy_service.get_context(question, agent_labels=labels)


def correct_memory(
    db: Session, memory_id: int, new_text: str, actor_agent_id: str | None = None
) -> dict:
    memory = _resolve_or_backfill(db, memory_id)
    actor_id = None
    if actor_agent_id and agent_repository.get_by_agent_id(db, actor_agent_id) is not None:
        actor_id = actor_agent_id
    history = MemoryHistory(
        memory_id=memory.id,
        previous_content=memory.content,
        new_content=new_text,
        actor_agent_id=actor_id,
    )
    db.add(history)
    memory.content = new_text
    memory.sync_status = SYNC_PENDING
    db.commit()
    db.refresh(memory)
    try:
        if memory.geniffy_id is not None:
            result = geniffy_service.correct_memory(memory.geniffy_id, new_text)
            _apply_geniffy_result(memory, result)
        else:
            labels = get_agent_labels(db, memory.agent_id) if memory.agent_id else None
            result = geniffy_service.save_memory(new_text, memory.title, labels)
            _apply_geniffy_result(memory, result)
        db.commit()
        db.refresh(memory)
        _mark_synced(db, memory)
    except Exception as error:
        print("GENIFFY CORRECT ERROR:", _safe_error(error))
        _mark_failed(db, memory, error)
    return memory_to_dict(db, memory, include_history=True)


def delete_memory(db: Session, memory_id: int) -> dict:
    memory = resolve_memory(db, memory_id, include_deleted=True)
    if memory is None:
        memory = _resolve_or_backfill(db, memory_id)
    if memory.deleted_at is not None:
        return {
            "status": "deleted",
            "memory_id": memory.id,
            "db_id": memory.id,
            "already_deleted": True,
            "geniffy_deleted": False,
        }
    geniffy_deleted = False
    if memory.geniffy_id is not None:
        try:
            geniffy_service.delete_memory(memory.geniffy_id)
            geniffy_deleted = True
        except Exception as error:
            print("GENIFFY DELETE ERROR:", _safe_error(error))
            _mark_failed(db, memory, error)
            raise GeniffySyncError(
                "Memory was not deleted locally because Geniffy deletion failed."
            ) from error
    memory.deleted_at = utcnow()
    memory.sync_error = None
    db.commit()
    return {
        "status": "deleted",
        "memory_id": memory.id,
        "db_id": memory.id,
        "already_deleted": False,
        "geniffy_deleted": geniffy_deleted,
        "sync_status": memory.sync_status,
    }
