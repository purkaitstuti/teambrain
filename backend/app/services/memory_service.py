import os
import re
import uuid
from datetime import datetime, timezone

from fastapi.encoders import jsonable_encoder
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.agent import utcnow
from app.models.human_user import HumanUser
from app.models.memory import (
    SYNC_FAILED,
    SYNC_PENDING,
    SYNC_SYNCED,
    Memory,
)
from app.models.memory_history import MemoryHistory
from app.repositories import agent_repository, memory_repository
from app.observability import log_event
from app.services import agent_service, geniffy_service, workspace_service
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


_TOKEN_RE = re.compile(r"[a-z0-9]+")


def _token_set(text: str | None) -> set[str]:
    return set(_TOKEN_RE.findall((text or "").lower()))


_STOPWORDS = {
    "a", "an", "and", "are", "as", "at", "be", "been", "by", "for", "in",
    "is", "it", "its", "of", "on", "or", "that", "the", "this", "to", "was", "were", "with",
}


def _matched_terms(query: str, *texts: str | None) -> list[str]:
    """Exact query terms present in the given texts (word-level, sorted).

    Deterministic and transparent: this explains part of why a result was
    retrieved without inventing a numeric similarity score. Common
    stopwords are omitted so the explanation highlights meaningful terms.
    """
    haystack: set[str] = set()
    for text in texts:
        haystack |= _token_set(text)
    return sorted((_token_set(query) & haystack) - _STOPWORDS)


def _relevance_note(rank: int, matched_terms: list[str]) -> str:
    if matched_terms:
        return f"Geniffy semantic rank #{rank}; matched terms: {', '.join(matched_terms)}."
    return f"Geniffy semantic rank #{rank}; no exact query terms matched (semantic match only)."


def memory_to_dict(db: Session, memory: Memory, include_history: bool = False) -> dict:
    agent = None
    if memory.agent_id:
        agent = agent_repository.get_by_agent_id(db, memory.agent_id)
    human = None
    if memory.human_user_id:
        human = db.scalar(select(HumanUser).where(HumanUser.user_id == memory.human_user_id))
    labels = None
    if agent is not None:
        labels = {
            "agent_id": agent.agent_id,
            "agent_name": agent.name,
            "agent_type": agent.type,
        }
    agent_platform = (getattr(agent, "platform", "custom") or "custom") if agent else None
    if agent is not None:
        platform_label = agent_service.get_platform_info(agent_platform)["label"]
        source_attribution = f"{platform_label} · {agent.name}"
    elif human is not None:
        source_attribution = f"Human · {human.name or human.email or human.user_id}"
    else:
        source_attribution = "Unknown source"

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
        "agent_platform": agent_platform,
        "source_attribution": source_attribution,
        "human_user_id": memory.human_user_id,
        "human_name": human.name if human else None,
        "workspace_id": memory.workspace_id,
        "visibility": ((memory.extra_metadata or {}).get("visibility") or "shared"),
        "labels": labels,
        "metadata": memory.extra_metadata or {},
        "lifecycle_status": getattr(memory, "lifecycle_status", "current") or "current",
        "superseded_by_id": getattr(memory, "superseded_by_id", None),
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
    log_event("geniffy.synced", memory_id=memory.id, agent_id=memory.agent_id or "", attempts=memory.sync_attempts)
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


def create_memory(
    db: Session,
    text: str,
    title: str | None,
    agent_id: str | None,
    kind: str | None = None,
    metadata: dict | None = None,
    human_user_id: str | None = None,
    workspace_id: int | None = None,
) -> dict:
    agent_id = _resolve_agent_id(db, agent_id)
    # Generate a stable external_id for Geniffy idempotency.
    # Persist it in metadata before calling Geniffy so retries reuse it.
    merged_metadata = dict(metadata or {})
    external_id = merged_metadata.get("external_id")
    if not external_id:
        external_id = str(uuid.uuid4())
        merged_metadata["external_id"] = external_id
    memory = Memory(
        title=title,
        content=text,
        kind=kind,
        agent_id=agent_id,
        human_user_id=human_user_id,
        workspace_id=workspace_id,
        extra_metadata=merged_metadata,
        sync_status=SYNC_PENDING,
        sync_attempts=0,
    )
    memory_repository.create(db, memory)
    labels = get_agent_labels(db, agent_id) if agent_id else None
    try:
        result = geniffy_service.save_memory(text, title, labels, external_id=external_id)
        _apply_geniffy_result(memory, result)
        db.commit()
        db.refresh(memory)
        _mark_synced(db, memory)
    except Exception as error:
        log_event("geniffy.save_failed", level=40, memory_id=memory.id, agent_id=agent_id or "", error=_safe_error(error))
        _mark_failed(db, memory, error)
        # Persisted locally; schedule background recovery (restart-safe).
        try:
            from app.services.job_service import enqueue_memory_sync

            enqueue_memory_sync(db, memory.id, actor_id=agent_id)
        except Exception:
            db.rollback()
            log_event("geniffy.save_failed_enqueue_error", level=40, memory_id=memory.id, agent_id=agent_id or "")
    if agent_id:
        try:
            agent_service.record_agent_activity(
                db, agent_id, contributed=1, synced=(memory.sync_status == SYNC_SYNCED)
            )
        except Exception:
            pass
    if workspace_id is not None and (memory.extra_metadata or {}).get("visibility", "shared") != "private":
        try:
            from app.services import notification_service

            notification_service.emit_activity(
                db,
                workspace_id=workspace_id,
                event_type="memory.created",
                actor_id=agent_id or human_user_id,
                actor_kind="agent" if agent_id else ("human" if human_user_id else "system"),
                title=memory.title or "Shared memory added",
                description=(memory.content or "")[:200],
                related_memory_id=memory.id,
            )
        except Exception:
            pass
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
    external_id = (memory.extra_metadata or {}).get("external_id")
    try:
        result = geniffy_service.save_memory(memory.content, memory.title, labels, external_id=external_id)
        _apply_geniffy_result(memory, result)
        db.commit()
        db.refresh(memory)
        _mark_synced(db, memory)
        if memory.agent_id:
            try:
                agent_service.record_agent_activity(db, memory.agent_id, synced=True)
            except Exception:
                pass
    except Exception as error:
        log_event("geniffy.retry_failed", level=40, memory_id=memory.id, agent_id=memory.agent_id or "", error=_safe_error(error))
        _mark_failed(db, memory, error)
    return memory_to_dict(db, memory)


def list_memories(
    db: Session,
    kind: str | None = None,
    limit: int = 50,
    cursor: int = 0,
    agent_id: str | None = None,
    sync_status: str | None = None,
    workspace_id: int | None = None,
    *,
    principal=None,
) -> dict:
    allowed_workspace_ids = None
    visibility_filter = None
    if principal is not None and not getattr(principal, "can_administer", False):
        allowed_workspace_ids = workspace_service.get_accessible_workspace_ids(
            db,
            human_user_id=principal.human_user_id if principal.is_human else None,
            agent_id=principal.agent_id if principal.is_agent else None,
            permission="knowledge.read",
        )
        visibility_filter = lambda row: workspace_service.can_access_memory(
            db, row, principal=principal, permission="knowledge.read"
        )

    rows, total = memory_repository.list_memories(
        db,
        kind=kind,
        agent_id=agent_id,
        sync_status=sync_status,
        workspace_id=workspace_id,
        allowed_workspace_ids=allowed_workspace_ids,
        visibility_filter=visibility_filter,
        limit=limit,
        offset=cursor,
    )
    next_cursor = cursor + len(rows) if cursor + len(rows) < total else None
    return {
        "memories": [memory_to_dict(db, row) for row in rows],
        "total": total,
        "next_cursor": next_cursor,
        "agent_id": agent_id,
        "sync_status": sync_status,
        "workspace_id": workspace_id,
    }


def get_memory_detail(db: Session, memory_id: int) -> dict:
    memory = _resolve_or_backfill(db, memory_id)
    return memory_to_dict(db, memory, include_history=True)


def _local_keyword_candidates(
    db: Session,
    query: str,
    limit: int,
    workspace_id: int | None = None,
    principal=None,
    exclude_ids: set[int] | None = None,
    only_unsynced: bool = False,
) -> list[dict]:
    """Deterministic local DB keyword lookup for outage-persisted or workspace-scoped records."""
    query_terms = _token_set(query) - _STOPWORDS
    if not query_terms:
        query_terms = _token_set(query)
    if not query_terms:
        return []

    allowed_workspace_ids = None
    visibility_filter = None
    if principal is not None and not getattr(principal, "can_administer", False):
        allowed_workspace_ids = workspace_service.get_accessible_workspace_ids(
            db,
            human_user_id=principal.human_user_id if principal.is_human else None,
            agent_id=principal.agent_id if principal.is_agent else None,
            permission="knowledge.read",
        )
        visibility_filter = lambda row: workspace_service.can_access_memory(
            db, row, principal=principal, permission="knowledge.read"
        )

    rows, _total = memory_repository.list_memories(
        db,
        workspace_id=workspace_id,
        allowed_workspace_ids=allowed_workspace_ids,
        visibility_filter=visibility_filter,
        limit=200,
        offset=0,
    )
    scored: list[tuple[int, Memory, list[str]]] = []
    seen = exclude_ids or set()
    for row in rows:
        if row.id in seen:
            continue
        if only_unsynced and row.sync_status == SYNC_SYNCED:
            continue
        matched = _matched_terms(query, row.title, row.content)
        if not matched:
            # Check raw non-stopword tokens too
            raw_matched = sorted(query_terms & _token_set(f"{row.title or ''} {row.content or ''}"))
            matched = raw_matched
        if matched:
            scored.append((len(matched), row, matched))
    scored.sort(key=lambda item: (-item[0], -item[1].id))
    results: list[dict] = []
    for idx, (_score, row, matched) in enumerate(scored[:limit], start=1):
        entry = memory_to_dict(db, row)
        entry["status"] = row.sync_status
        entry["matched_terms"] = matched
        entry["relevance_note"] = (
            f"Local keyword rank #{idx}; matched terms: {', '.join(matched)}."
        )
        results.append(entry)
    return results


def search_memories(
    db: Session,
    query: str,
    limit: int = 5,
    agent_id: str | None = None,
    workspace_id: int | None = None,
    *,
    principal=None,
    allow_local_fallback: bool = False,
) -> list[dict]:
    # agent_id identifies the requesting agent; it must be registered if given.
    # It is deliberately NOT passed to Geniffy as labels: in Geniffy, labels on
    # search are a strict filter (every name=value must match the source), so
    # filtering by the requester would hide memories saved by other agents.
    # Shared memory is searched across all agents; attribution comes from the
    # local record during enrichment below.
    _resolve_agent_id(db, agent_id)
    geniffy_unavailable = False
    try:
        raw_results = geniffy_service.search_memories(query, max(limit * 4, 20), None)
    except Exception:
        if not allow_local_fallback:
            raise
        raw_results = []
        geniffy_unavailable = True

    items = jsonable_encoder(raw_results)
    if not isinstance(items, list):
        items = [items]
    enriched: list[dict] = []
    seen_db_ids: set[int] = set()
    restrict_scope = workspace_id is not None or (
        principal is not None and not getattr(principal, "can_administer", False)
    )
    for rank, item in enumerate(items, start=1):
        if not isinstance(item, dict):
            if not restrict_scope:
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
        if record is None and not restrict_scope:
            record = _backfill_from_geniffy_dict(db, item)
        if record is not None:
            if workspace_id is not None and record.workspace_id != workspace_id:
                continue
            if principal is not None and not workspace_service.can_access_memory(
                db, record, principal=principal, permission="knowledge.read"
            ):
                continue
            if record.id in seen_db_ids:
                continue
            seen_db_ids.add(record.id)
            if geniffy_id is not None and record.geniffy_id is None:
                record.geniffy_id = geniffy_id
                memory_repository.save(db, record)
            merged = dict(item)
            merged.update(memory_to_dict(db, record))
            merged["status"] = item.get("status", record.sync_status)
            merged["matched_terms"] = _matched_terms(query, record.title, record.content)
            merged["relevance_note"] = _relevance_note(rank, merged["matched_terms"])
            enriched.append(merged)
        elif not restrict_scope:
            merged = dict(item)
            merged["db_id"] = None
            merged["matched_terms"] = _matched_terms(query, item.get("text") or item.get("content"), item.get("about"))
            merged["relevance_note"] = _relevance_note(rank, merged["matched_terms"])
            enriched.append(merged)
        if len(enriched) >= limit:
            break

    # Supplement with local DB records (unsynced outage memories, or authorized
    # workspace/user/agent hits when Geniffy's top-N wasn't scoped).
    if len(enriched) < limit:
        is_unrestricted = workspace_id is None and (
            principal is None or getattr(principal, "can_administer", False)
        )
        local_hits = _local_keyword_candidates(
            db,
            query,
            limit - len(enriched),
            workspace_id=workspace_id,
            principal=principal,
            exclude_ids=seen_db_ids,
            only_unsynced=(not geniffy_unavailable and is_unrestricted),
        )
        enriched.extend(local_hits)

    # Task 6: batch-annotate lifecycle/relationship state so retrieved
    # memories never appear as unquestioned current facts when they are
    # superseded or conflicted. Additive fields only (backward compatible).
    db_ids = [e["db_id"] for e in enriched if e.get("db_id")]
    if db_ids:
        try:
            from app.services import relationship_service

            annotations = relationship_service.annotations_for_memories(db, db_ids)
        except Exception as error:
            print("INTELLIGENCE ANNOTATION UNAVAILABLE:", type(error).__name__)
            annotations = {}
        for entry in enriched:
            ann = annotations.get(entry.get("db_id")) or {}
            entry["lifecycle_status"] = entry.get("lifecycle_status") or "current"
            entry["is_superseded"] = entry["lifecycle_status"] == "superseded"
            if ann.get("superseded_by_id") is not None:
                entry["superseded_by_id"] = ann["superseded_by_id"]
            for key in ("contradicts", "related_memory_ids", "supersession_candidates", "conflict_warning"):
                if key in ann:
                    entry[key] = ann[key]
    final_results = enriched[:limit]
    if agent_id:
        try:
            agent_service.record_agent_activity(db, agent_id, retrieved=len(final_results))
        except Exception:
            pass
    return final_results


def _should_use_filtered_context(db: Session, workspace_id: int | None, principal) -> bool:
    if workspace_id is not None:
        return True
    if principal is None or getattr(principal, "can_administer", False):
        return False
    # If any workspace-scoped or private memory exists in DB, build context
    # strictly from access-controlled memories so Geniffy's raw cross-tenant
    # context never leaks restricted data.
    any_scoped = db.scalar(
        select(Memory.id)
        .where(Memory.deleted_at.is_(None), Memory.workspace_id.is_not(None))
        .limit(1)
    )
    if any_scoped is not None:
        return True
    rows, _ = memory_repository.list_memories(db, limit=100, offset=0)
    return any(((m.extra_metadata or {}).get("visibility") == "private") for m in rows)


def get_context(
    db: Session,
    question: str,
    agent_id: str | None = None,
    limit: int = 12,
    workspace_id: int | None = None,
    *,
    principal=None,
    allow_local_fallback: bool = False,
):
    # Same rule as search_memories: validate the requesting agent if given,
    # but never filter Geniffy by its labels, so context spans all agents.
    _resolve_agent_id(db, agent_id)
    try:
        raw_context = geniffy_service.get_context(question, limit=limit, agent_labels=None)
    except Exception:
        if not allow_local_fallback:
            raise
        raw_context = None

    if raw_context is not None and not _should_use_filtered_context(db, workspace_id, principal):
        return raw_context

    memories = search_memories(
        db,
        question,
        limit=limit,
        agent_id=agent_id,
        workspace_id=workspace_id,
        principal=principal,
        allow_local_fallback=True,
    )
    if not memories:
        return ""
    return "\n\n".join((m.get("content") or m.get("text") or "") for m in memories)


def get_context_bundle(
    db: Session,
    question: str,
    agent_id: str | None = None,
    limit: int = 8,
    workspace_id: int | None = None,
    *,
    principal=None,
    allow_local_fallback: bool = True,
) -> dict:
    """Return both formatted context/answer and attributed source memories."""
    context_text = get_context(
        db,
        question,
        agent_id=agent_id,
        limit=limit,
        workspace_id=workspace_id,
        principal=principal,
        allow_local_fallback=allow_local_fallback,
    )
    memories = search_memories(
        db,
        question,
        limit=limit,
        agent_id=agent_id,
        workspace_id=workspace_id,
        principal=principal,
        allow_local_fallback=allow_local_fallback,
    )
    if not context_text and memories:
        context_text = "\n\n".join((m.get("content") or m.get("text") or "") for m in memories)
    notes: list[str] = []
    try:
        from app.services import relationship_service

        notes = relationship_service.context_notes(db, memories)
    except Exception:
        notes = []
    return {
        "context": context_text,
        "memories": memories,
        "knowledge_state_notes": notes,
    }


# Duplicate-detection thresholds (deterministic local token metrics over
# Geniffy-ranked candidates; Geniffy itself provides no similarity score).
DUPLICATE_JACCARD_THRESHOLD = 0.8
DUPLICATE_NEW_INFO_THRESHOLD = 0.1
RELATED_JACCARD_THRESHOLD = 0.3


def _text_similarity(new_title, new_text, old_title, old_text) -> dict:
    new_tokens = _token_set(f"{new_title or ''} {new_text or ''}")
    old_tokens = _token_set(f"{old_title or ''} {old_text or ''}")
    if not new_tokens or not old_tokens:
        return {
            "jaccard": 0.0,
            "new_information_ratio": 1.0,
            "matched_terms": [],
            "_new_tokens": new_tokens,
            "_old_tokens": old_tokens,
        }
    common = new_tokens & old_tokens
    union = new_tokens | old_tokens
    return {
        "jaccard": round(len(common) / len(union), 3) if union else 0.0,
        "new_information_ratio": round(len(new_tokens - old_tokens) / len(new_tokens), 3),
        "matched_terms": sorted(common),
        "_new_tokens": new_tokens,
        "_old_tokens": old_tokens,
    }


def _is_duplicate(metrics: dict) -> bool:
    new_tokens = metrics["_new_tokens"]
    old_tokens = metrics["_old_tokens"]
    if not new_tokens or not old_tokens:
        return False
    if min(len(new_tokens), len(old_tokens)) < 4:
        # Too few tokens for ratios to mean anything: only exact token-set
        # equality counts as a duplicate.
        return new_tokens == old_tokens
    if metrics["jaccard"] >= DUPLICATE_JACCARD_THRESHOLD:
        return True
    # Almost nothing in the new submission is new information.
    return metrics["new_information_ratio"] <= DUPLICATE_NEW_INFO_THRESHOLD and bool(
        metrics["matched_terms"]
    )


def check_duplicate(
    db: Session,
    content: str,
    title: str | None,
    agent_id: str | None,
    workspace_id: int | None = None,
    principal=None,
) -> dict:
    """Check whether a proposed memory duplicates existing shared knowledge.

    Candidates come from Geniffy semantic search (ranked, across all
    agents); the duplicate judgement itself is a deterministic local token
    comparison (Jaccard similarity + fraction of new information), fully
    explainable in the response. Returns outcome one of:
    duplicate | related | clear | unavailable (search service failed;
    caller may still proceed - saving reports sync status honestly).
    Nothing is created, overwritten or deleted here.
    """
    query = f"{title or ''} {content}".strip()[:500]
    try:
        results = search_memories(
            db, query, 10, agent_id, workspace_id=workspace_id, principal=principal
        )
    except ValueError:
        raise
    except Exception as error:
        print("DUPLICATE CHECK UNAVAILABLE:", type(error).__name__)
        return {"outcome": "unavailable", "existing": None, "related": [], "metrics": None}
    best = None
    best_metrics = None
    for result in results:
        if not result.get("db_id"):
            continue
        metrics = _text_similarity(
            title, content, result.get("title"), result.get("text") or result.get("content")
        )
        if best_metrics is None or metrics["jaccard"] > best_metrics["jaccard"]:
            best, best_metrics = result, metrics
    if best is None:
        return {"outcome": "clear", "existing": None, "related": [], "metrics": None}
    public_metrics = {
        key: best_metrics[key] for key in ("jaccard", "new_information_ratio", "matched_terms")
    }
    if _is_duplicate(best_metrics):
        return {"outcome": "duplicate", "existing": best, "related": [], "metrics": public_metrics}
    if best_metrics["jaccard"] >= RELATED_JACCARD_THRESHOLD:
        return {"outcome": "related", "existing": best, "related": [best], "metrics": public_metrics}
    return {"outcome": "clear", "existing": None, "related": [], "metrics": public_metrics}


def correct_memory(
    db: Session, memory_id: int, new_text: str, actor_agent_id: str | None = None
) -> dict:
    memory = _resolve_or_backfill(db, memory_id)
    # An actor, when supplied, must be a registered agent; never silently
    # record an unattributed correction for an unknown agent.
    actor_id = _resolve_agent_id(db, actor_agent_id)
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
    if actor_id:
        try:
            agent_service.record_agent_activity(
                db, actor_id, synced=(memory.sync_status == SYNC_SYNCED)
            )
        except Exception:
            pass
    # Task 6: a corrected source may invalidate derived consolidations.
    try:
        from app.services import consolidation_service

        consolidation_service.mark_stale_for_memory(db, memory.id)
    except Exception as error:
        print("CONSOLIDATION STALE MARK SKIPPED:", type(error).__name__)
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
    # Task 6: deletion of a source memory makes dependent consolidations stale.
    try:
        from app.services import consolidation_service

        consolidation_service.mark_stale_for_memory(db, memory.id)
    except Exception as error:
        print("CONSOLIDATION STALE MARK SKIPPED:", type(error).__name__)
    return {
        "status": "deleted",
        "memory_id": memory.id,
        "db_id": memory.id,
        "already_deleted": False,
        "geniffy_deleted": geniffy_deleted,
        "sync_status": memory.sync_status,
    }
