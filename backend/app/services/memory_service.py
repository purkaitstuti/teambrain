import os
import re
import uuid
from datetime import datetime, timezone

from fastapi.encoders import jsonable_encoder
from sqlalchemy import or_, select, update
from geniffy import NotFoundError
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
        "metadata": {k: v for k, v in (memory.extra_metadata or {}).items()
                     if k not in ("_correction_audit", "_deletion_audit")},
        "correction_pending": bool((memory.extra_metadata or {}).get("correction_pending")),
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
        audit = (memory.extra_metadata or {}).get("_correction_audit", {})
        result["history"] = [
            {
                "text": entry.new_content,
                "previous_text": entry.previous_content,
                "agent_id": entry.actor_agent_id,
                "learned_at": _epoch(entry.created_at),
                "status": "corrected",
                "content_source": "audit",
                **audit.get(str(entry.id), {}),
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
    # ZIP bodies are a temporary retry buffer only. Reads use the Geniffy source.
    if memory.extra_metadata.get("_project_archive") and memory.geniffy_source_id:
        memory.content = ""
    memory.sync_status = SYNC_SYNCED
    memory.sync_error = None
    memory.sync_attempts = (memory.sync_attempts or 0) + 1
    memory.last_sync_at = utcnow()
    db.commit()
    db.refresh(memory)
    log_event("geniffy.synced", memory_id=memory.id, agent_id=memory.agent_id or "", attempts=memory.sync_attempts)
    return memory


def resolve_memory(db: Session, memory_id: int, include_deleted: bool = False) -> Memory | None:
    # Public and job identifiers are always logical TeamBrain IDs.
    return memory_repository.get_by_id(db, memory_id, include_deleted=include_deleted)


def _lock_memory(db: Session, memory_id: int) -> Memory | None:
    # An UPDATE takes a write lock on SQLite and a row lock on PostgreSQL.
    # Hold the transaction through the provider call and persistence.
    db.execute(update(Memory).where(Memory.id == memory_id).values(id=Memory.id, updated_at=Memory.updated_at))
    return db.scalar(select(Memory).where(Memory.id == memory_id).execution_options(populate_existing=True))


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
    # Always generate a new UUID — never trust caller-provided external_id
    # to prevent collisions between independent memories.
    merged_metadata = dict(metadata or {})
    for key in ("_project_archive", "_geniffy_migration", "_correction_audit", "_deletion_audit", "correction_revision",
                "correction_pending", "deletion_pending", "backfilled_from_geniffy"):
        merged_metadata.pop(key, None)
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
    memory = _lock_memory(db, memory.id)
    if (not _retrievable(memory) or memory.geniffy_source_id or memory.geniffy_id is not None
            or "_geniffy_migration" in memory.extra_metadata):
        db.rollback()
        return memory_to_dict(db, memory)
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
    memory = _lock_memory(db, memory_id)
    if memory is None or memory.deleted_at is not None:
        raise MemoryNotFoundError(f"Memory {memory_id} not found")
    if (memory.extra_metadata or {}).get("deletion_pending"):
        raise GeniffySyncError("Cannot synchronize a memory pending deletion.")
    if not _retrievable(memory) or "_geniffy_migration" in memory.extra_metadata:
        raise GeniffySyncError("Memory is inactive or awaiting migration verification.")
    if memory.sync_status == SYNC_SYNCED and (memory.geniffy_source_id or memory.geniffy_id):
        return memory_to_dict(db, memory)
    if memory.geniffy_source_id or memory.geniffy_id:
        return memory_to_dict(db, _mark_synced(db, memory))
    labels = get_agent_labels(db, memory.agent_id) if memory.agent_id else None
    external_id = (memory.extra_metadata or {}).get("external_id")
    if not external_id or memory.last_sync_at is not None:
        raise GeniffySyncError("Missing trusted upload identity. Reconcile this memory before retrying.")
    try:
        if association_conflict(db, memory.id, external_id=external_id):
            raise GeniffySyncError("Ambiguous external ID.")
        try:
            source = jsonable_encoder(geniffy_service.get_source_by_external_id(external_id))
        except NotFoundError:
            result = geniffy_service.save_memory(memory.content, memory.title, labels, external_id=external_id)
            if memory.extra_metadata.get("_project_archive") and (
                result.get("status") != "learned" or not result.get("source_id")
            ):
                raise GeniffySyncError("Geniffy has not confirmed indexing for this import.")
        else:
            sid = source.get("id")
            if (not sid or source.get("external_id") != external_id or source.get("status") != "learned"
                    or association_conflict(db, memory.id, source_id=sid)
                    or geniffy_service.get_source_text(sid) != memory.content):
                raise GeniffySyncError("Existing source requires verification before retrying.")
            result = {"source_id": sid}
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
    if principal is None:
        allowed_workspace_ids = []
        visibility_filter = lambda row: workspace_service.can_access_memory(db, row)
    elif not principal.can_administer:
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
    # Geniffy lists derived facts newest first. Use one page for previews,
    # then direct reads for authorized rows outside that window.
    previews = {}
    provider_available = True
    if sum(row.sync_status == SYNC_SYNCED for row in rows) > 1:
        try:
            page = jsonable_encoder(geniffy_service.list_memories(limit=100))
        except Exception:
            page = {}
            provider_available = False
        allowed = {row.id for row in rows}
        for record, item in _matched_hits(db, page.get("memories", [])):
            if record.id in allowed and (record.geniffy_id is None or record.geniffy_id == item["id"]):
                previews.setdefault(record.id, item)

    memories = [
        _retrieval_record(db, row, preview=previews.get(row.id), provider_available=provider_available)
        for row in rows
    ]
    return {
        "memories": memories,
        "total": total,
        "next_cursor": cursor + len(rows) if cursor + len(rows) < total else None,
        "agent_id": agent_id,
        "sync_status": sync_status,
        "workspace_id": workspace_id,
        "retrieval_status": "degraded" if any(m["retrieval_status"] != "available" for m in memories) else "available",
    }


def get_memory_detail(db: Session, memory_id: int, *, principal, workspace_id: int | None = None) -> dict:
    memory = db.get(Memory, memory_id)
    if (memory is None or not _retrievable(memory)
            or (workspace_id is not None and memory.workspace_id != workspace_id)
            or not workspace_service.can_access_memory(db, memory, principal=principal)):
        raise MemoryNotFoundError(f"Memory {memory_id} not found")
    return _retrieval_record(db, memory, include_history=True)


def _retrievable(memory: Memory) -> bool:
    metadata = memory.extra_metadata or {}
    return (memory.deleted_at is None and not metadata.get("deletion_pending")
            and not metadata.get("correction_pending")
            and not metadata.get("backfilled_from_geniffy")
            and memory.lifecycle_status != "superseded")


def _recovery_only(memory: Memory) -> bool:
    return (memory.sync_status in (SYNC_PENDING, SYNC_FAILED) and memory.last_sync_at is None
            and memory.geniffy_id is None and not memory.geniffy_source_id)


def _matched_hits(db: Session, items):
    """Match exact IDs in bulk, including tombstones when detecting conflicting ownership."""
    hits = [item for item in items if isinstance(item, dict) and type(item.get("id")) is int
            and item.get("status", "current") in ("current", "clash")
            and isinstance(item.get("text"), str) and item["text"].strip()]
    if not hits:
        return
    source_ids = {str(h["source"]["id"]) for h in hits
                  if isinstance(h.get("source"), dict) and h["source"].get("id")}
    ids = [h["id"] for h in hits]
    # Some detail responses omit the source. Check all local owners of
    # the stored source even then, so a tombstone cannot be bypassed.
    linked_sources = select(Memory.geniffy_source_id).where(Memory.geniffy_id.in_(ids))
    rows = db.scalars(select(Memory).where(or_(
        Memory.geniffy_id.in_(ids),
        Memory.geniffy_source_id.in_(linked_sources),
        Memory.geniffy_source_id.in_(source_ids),
    ))).all()
    by_id = {m.geniffy_id: m for m in rows if m.geniffy_id is not None}
    by_source = {}
    for row in rows:
        sid = row.geniffy_source_id
        if sid:
            by_source[sid] = row if sid not in by_source else None
    for hit in hits:
        source = hit.get("source") or {}
        if not isinstance(source, dict):
            continue
        sid = str(source.get("id") or "")
        row = by_id.get(hit["id"])
        if sid in by_source:
            owner = by_source[sid]
            if owner is None or (row is not None and owner.id != row.id):
                continue
            row = owner
        if row is None or not _retrievable(row):
            continue
        if row.geniffy_source_id and (by_source.get(row.geniffy_source_id) is None
                                      or (sid and sid != row.geniffy_source_id)):
            continue
        yield row, hit


def association_conflict(db: Session, memory_id: int, *, external_id=None, source_id=None) -> bool:
    conditions = []
    if external_id:
        conditions.append(Memory.extra_metadata["external_id"].as_string() == external_id)
    if source_id:
        conditions.extend((Memory.geniffy_source_id == source_id,
                           Memory.extra_metadata["_geniffy_migration"]["source_id"].as_string() == source_id))
    return bool(conditions) and db.scalar(select(Memory.id).where(
        Memory.id != memory_id, or_(*conditions)
    ).limit(1)) is not None


def _retrieval_record(db: Session, memory: Memory, *, include_history=False, preview=None, provider_available=True) -> dict:
    """Only materialize remote content after the caller has authorized the local record."""
    result = memory_to_dict(db, memory, include_history=include_history)
    result.update(text=None, content=None, content_source=None, retrieval_status="unavailable")

    content = None
    try:
        # A derived fact can combine evidence from other sources or lag a correction.
        # Only use a batch preview verbatim when it matches this record's synced text.
        if (preview is not None and memory.geniffy_source_id and memory.sync_status == SYNC_SYNCED
                and preview["text"] == memory.content and (preview.get("source") or {}).get("id") == memory.geniffy_source_id):
            content = preview["text"]
            result["preview_memory_id"] = preview["id"]
        elif not provider_available:
            if not _recovery_only(memory):
                return result
        elif memory.geniffy_id is not None:
            detail = jsonable_encoder(geniffy_service.get_memory(memory.geniffy_id))
            item = detail.get("memory", detail)
            matched = next(_matched_hits(db, [item]), None)
            if not matched or matched[0].id != memory.id or item["id"] != memory.geniffy_id:
                return result
            if not memory.geniffy_source_id:
                return result
            content = geniffy_service.get_source_text(memory.geniffy_source_id)
        else:
            sid = memory.geniffy_source_id
            external_id = (memory.extra_metadata or {}).get("external_id")
            if not sid and external_id:
                if association_conflict(db, memory.id, external_id=external_id):
                    result["retrieval_status"] = "ambiguous_source"
                    return result
                source = jsonable_encoder(geniffy_service.get_source_by_external_id(external_id))
                if source.get("external_id") not in (None, external_id):
                    return result
                if source.get("status") != "learned":
                    result["retrieval_status"] = "not_indexed"
                    return result
                sid = source.get("id")
            if not sid:
                result["retrieval_status"] = "awaiting_identifier"
            elif association_conflict(db, memory.id, source_id=str(sid)):
                result["retrieval_status"] = "ambiguous_source"
                return result
            else:
                content = geniffy_service.get_source_text(str(sid))
                result["source_id"] = result["geniffy_source_id"] = str(sid)
        if isinstance(content, str) and content.strip():
            result.update(text=content, content=content, content_source="geniffy", retrieval_status="available")
            return result
        if provider_available and result["retrieval_status"] == "unavailable":
            result["retrieval_status"] = "not_indexed"
    except NotFoundError:
        result["retrieval_status"] = "not_found"
    except Exception as error:
        log_event("geniffy.read_failed", level=30, memory_id=memory.id, error=type(error).__name__)
    if _recovery_only(memory):
        result.update(text=memory.content, content=memory.content, content_source="local_fallback",
                      retrieval_status="degraded")
    return result


def _local_keyword_candidates(
    db: Session,
    query: str,
    limit: int,
    workspace_id: int | None = None,
    principal=None,
    exclude_ids: set[int] | None = None,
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
        recovery_only=True,
        limit=200,
        offset=0,
    )
    scored: list[tuple[int, Memory, list[str]]] = []
    seen = exclude_ids or set()
    for row in rows:
        if not _retrievable(row):
            continue
        if row.id in seen:
            continue
        if not _recovery_only(row):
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
        entry["content_source"] = "local_fallback"
        entry["retrieval_status"] = "degraded"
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
    except Exception as error:
        if not allow_local_fallback:
            raise GeniffySyncError("Geniffy search is unavailable.") from error
        raw_results = []
        geniffy_unavailable = True

    enriched: list[dict] = []
    seen_db_ids: set[int] = set()
    for record, item in _matched_hits(db, jsonable_encoder(raw_results)):
        if record.id in seen_db_ids or (workspace_id is not None and record.workspace_id != workspace_id):
            continue
        if not workspace_service.can_access_memory(
            db, record, principal=principal, agent_id=agent_id if principal is None else None
        ):
            continue
        # Keep the highest ranked authorized fact per logical record. A
        # derived ID is not necessarily the record's correction/deletion ID.
        seen_db_ids.add(record.id)
        if not record.geniffy_source_id or (item.get("source") or {}).get("id") != record.geniffy_source_id:
            continue
        merged = _retrieval_record(db, record, preview=item)
        if merged["content_source"] != "geniffy":
            continue
        merged["status"] = item.get("status", "current")
        merged["matched_terms"] = _matched_terms(query, record.title, merged["content"])
        merged["relevance_note"] = _relevance_note(len(enriched) + 1, merged["matched_terms"])
        enriched.append(merged)
        if len(enriched) >= limit:
            break

    # A failed upload may still need recovery while search is healthy.
    if principal is not None and len(enriched) < limit:
        enriched.extend(_local_keyword_candidates(
            db, query, limit - len(enriched), workspace_id=workspace_id,
            principal=principal, exclude_ids=seen_db_ids,
        ))

    if geniffy_unavailable and not enriched:
        raise GeniffySyncError("Geniffy is unavailable and no authorized recovery content is available.")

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
            if entry.get("superseded_by_id") not in seen_db_ids:
                entry["superseded_by_id"] = None
            if ann.get("superseded_by_id") in seen_db_ids:
                entry["superseded_by_id"] = ann["superseded_by_id"]
            for key in ("contradicts", "related_memory_ids", "supersession_candidates"):
                if key in ann:
                    entry[key] = [other for other in ann[key] if other in seen_db_ids]
            if entry.get("contradicts"):
                entry["conflict_warning"] = "A retrieved memory may contradict another retrieved memory."
    final_results = enriched[:limit]
    if agent_id:
        try:
            agent_service.record_agent_activity(db, agent_id, retrieved=len(final_results))
        except Exception:
            pass
    return final_results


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
    return get_context_bundle(
        db, question, agent_id, limit, workspace_id,
        principal=principal, allow_local_fallback=allow_local_fallback,
    )["context"]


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
    memories = search_memories(
        db,
        question,
        limit=limit,
        agent_id=agent_id,
        workspace_id=workspace_id,
        principal=principal,
        allow_local_fallback=allow_local_fallback,
    )
    context_text = "\n\n".join(
        ("[Unsynced local recovery] " if m["content_source"] == "local_fallback" else "") + m["content"]
        for m in memories
    )
    notes: list[str] = []
    try:
        from app.services import relationship_service

        notes = relationship_service.context_notes(db, memories)
    except Exception:
        notes = []
    return {
        "context": context_text,
        "retrieval_status": "degraded" if any(m["content_source"] == "local_fallback" for m in memories) else "available",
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


class _Pending(Exception):
    """Provider or ownership state that cannot yet be confirmed."""


def _references(row):
    return {"source_id": row.geniffy_source_id, "external_id": row.extra_metadata.get("external_id"),
            "geniffy_id": row.geniffy_id}


def _actor(principal, agent_id=None):
    if principal is not None:
        if principal.is_human:
            return {"actor_kind": "human", "actor_id": principal.human_user_id}
        if principal.is_agent:
            return {"actor_kind": "agent", "actor_id": principal.agent_id}
        return {"actor_kind": principal.kind, "actor_id": principal.username}
    return {"actor_kind": "agent" if agent_id else "system", "actor_id": agent_id}


def _owned_source(db, row):
    """Only a trusted source UUID or app-issued external key establishes ownership."""
    meta = row.extra_metadata
    sid = row.geniffy_source_id or meta.get("_geniffy_migration", {}).get("source_id")
    key = meta.get("external_id")
    if meta.get("backfilled_from_geniffy") or not (sid or key):
        raise _Pending("No trusted source association")
    if association_conflict(db, row.id, external_id=key, source_id=sid):
        raise _Pending("Ambiguous source ownership")
    source = jsonable_encoder(geniffy_service.get_source_by_external_id(key) if key
                              else geniffy_service.get_source(sid))
    if (not source.get("id") or (sid and source["id"] != sid)
            or (key and source.get("external_id") != key)):
        raise _Pending("Source identity mismatch")
    sid = source["id"]
    external = source.get("external_id")
    if external and not key:
        reverse = jsonable_encoder(geniffy_service.get_source_by_external_id(external))
        if reverse.get("id") != sid or reverse.get("external_id") != external:
            raise _Pending("Source reverse lookup mismatch")
    if association_conflict(db, row.id, external_id=external, source_id=sid):
        raise _Pending("Ambiguous source ownership")
    if source.get("status") != "learned":
        raise _Pending("Source not ready")
    return sid, external


def _stale_summaries(db, memory_id):
    from app.services import consolidation_service

    try:
        consolidation_service.mark_stale_for_memory(db, memory_id)
    except Exception as error:
        db.rollback()
        log_event("consolidation.stale_check_failed", level=30, memory_id=memory_id, error=type(error).__name__)


def _defer(db, row, error):
    row.sync_status = SYNC_PENDING if isinstance(error, (_Pending, NotFoundError)) else SYNC_FAILED
    row.sync_error = str(error) if isinstance(error, _Pending) else type(error).__name__
    row.sync_attempts += 1
    db.commit()


def resume_correction(db: Session, memory_id: int, revision: int) -> bool:
    row = _lock_memory(db, memory_id)
    if row is None:
        return True
    meta = dict(row.extra_metadata)
    if (row.deleted_at or meta.get("deletion_pending") or row.lifecycle_status == "superseded"
            or not meta.get("correction_pending") or meta.get("correction_revision") != revision):
        return True  # An obsolete job cannot apply an older revision.
    history = db.get(MemoryHistory, revision)
    if not history or history.memory_id != memory_id or history.new_content != row.content:
        raise GeniffySyncError("Correction history mismatch")
    try:
        sid, key = _owned_source(db, row)
        if not key:
            raise _Pending("No stable external ID for source replacement")
        current = geniffy_service.get_source_text(sid)
        if current != history.new_content:
            if current != history.previous_content:
                raise _Pending("Remote source changed independently. Reconciliation required.")
            # Resubmit only the explicit user edit. Omitted labels preserve the original attribution.
            receipt = jsonable_encoder(geniffy_service.submit_source(history.new_content, row.title, None, key))
            if receipt.get("id") != sid or receipt.get("external_id") not in (None, key):
                raise _Pending("Source replacement identity mismatch")
            if _owned_source(db, row) != (sid, key) or geniffy_service.get_source_text(sid) != history.new_content:
                raise _Pending("Correction awaiting read-back")
    except Exception as error:
        _defer(db, row, error)
        return False

    # The integer fact may have been retracted. Keep it only in the audit record.
    row.geniffy_source_id = sid
    row.geniffy_id = None
    meta["external_id"] = key
    meta.pop("correction_pending", None)
    audit = dict(meta["_correction_audit"])
    audit[str(revision)] = {**audit[str(revision)], "status": "corrected", "confirmed_at": _epoch(utcnow()),
                            "updated_refs": {"source_id": sid, "external_id": key, "geniffy_id": None}}
    row.extra_metadata = {**meta, "_correction_audit": audit}
    _mark_synced(db, row)
    return True


def correct_memory(db: Session, memory_id: int, new_text: str, actor_agent_id: str | None = None,
                   *, principal=None) -> dict:
    from app.services.job_service import enqueue_correction

    row = _lock_memory(db, memory_id)
    if row is None:
        raise MemoryNotFoundError("Memory not found")
    meta = dict(row.extra_metadata)
    if (row.deleted_at or meta.get("deletion_pending") or row.lifecycle_status == "superseded"
            or meta.get("backfilled_from_geniffy") or meta.get("_geniffy_migration")):
        raise GeniffySyncError("Cannot correct an inactive memory or one awaiting migration.")
    if not new_text.strip():
        raise ValueError("Correction cannot be blank.")
    actor_id = _resolve_agent_id(db, actor_agent_id)
    if meta.get("_project_archive") and not row.content:
        original = _retrieval_record(db, row)
        if original["content_source"] != "geniffy":
            raise GeniffySyncError("Read the imported source before correcting it. Retry when Geniffy is available.")
        row.content = original["content"]
    revision = meta.get("correction_revision")
    if meta.get("correction_pending"):
        if new_text != row.content:
            raise GeniffySyncError("Another correction is pending.")
    elif revision and row.content == new_text:
        return {**memory_to_dict(db, row, include_history=True), "status": "updated", "already_applied": True}
    else:
        entry = MemoryHistory(memory_id=row.id, previous_content=row.content, new_content=new_text,
                              actor_agent_id=actor_id)
        db.add(entry)
        db.flush()
        revision = entry.id
        audit = dict(meta.get("_correction_audit", {}))
        audit[str(revision)] = {**_actor(principal, actor_id), "status": "pending",
                                "previous_refs": _references(row)}
        row.extra_metadata = {**meta, "_correction_audit": audit, "correction_revision": revision,
                              "correction_pending": True}
        row.content = new_text
        row.sync_status = SYNC_PENDING
        row.sync_error = None
        db.commit()
        _stale_summaries(db, memory_id)
    if not resume_correction(db, memory_id, revision):
        enqueue_correction(db, memory_id, revision)
    db.refresh(row)
    if row.deleted_at or row.extra_metadata.get("deletion_pending") or row.extra_metadata.get("correction_revision") != revision:
        raise GeniffySyncError("Correction superseded by another operation.")
    result = memory_to_dict(db, row, include_history=True)
    if result["correction_pending"]:
        result.update(status="pending", content_source="pending_correction", retrieval_status="unavailable")
    else:
        result.update(status="updated", content_source="geniffy")
    return result


def _source_absent(sid, key):
    try:
        geniffy_service.get_source(sid)
        return False
    except NotFoundError:
        pass
    if key:
        try:
            geniffy_service.get_source_by_external_id(key)
            return False
        except NotFoundError:
            pass
    return True


def delete_memory(db: Session, memory_id: int, *, principal=None) -> dict:
    from app.services.job_service import enqueue_deferred_deletion

    result = {"memory_id": memory_id, "db_id": memory_id, "already_deleted": False, "geniffy_deleted": False}
    while True:
        row = _lock_memory(db, memory_id)
        if row is None:
            raise MemoryNotFoundError("Memory not found")
        if row.deleted_at is not None:
            return {**result, "status": "deleted", "already_deleted": True}
        meta = dict(row.extra_metadata)
        audit = meta.get("_deletion_audit")
        if not meta.get("deletion_pending") or not audit:
            audit = {**_actor(principal), "requested_at": _epoch(utcnow()), "previous_refs": _references(row)}
            row.extra_metadata = {**meta, "_deletion_audit": audit, "deletion_pending": True}
            db.commit()
            enqueue_deferred_deletion(db, memory_id)
            continue

        # Commit the verified target before DELETE. After a crash, absence of
        # this exact UUID and external key confirms an already-completed delete.
        target = audit.get("target")
        try:
            if not target:
                sid, key = _owned_source(db, row)
            else:
                sid, key = target["source_id"], target["external_id"]
                if (row.geniffy_source_id != sid or meta.get("external_id") != key
                        or association_conflict(db, memory_id, source_id=sid, external_id=key)):
                    raise _Pending("Deletion target changed or is ambiguous")
                try:
                    if _owned_source(db, row) != (sid, key):
                        raise _Pending("Deletion target changed")
                    geniffy_service.delete_source(sid)
                except NotFoundError:
                    pass
                if not _source_absent(sid, key):
                    raise _Pending("Deletion awaiting source confirmation")
        except Exception as error:
            _defer(db, row, error)
            if row.sync_status == SYNC_FAILED:
                raise GeniffySyncError("Geniffy source deletion unavailable. Deletion remains pending.") from error
            return {**result, "status": "pending", "sync_status": row.sync_status, "message": row.sync_error}

        if not target:
            row.geniffy_source_id = sid
            if key:
                meta["external_id"] = key
            audit = {**audit, "target": {"source_id": sid, "external_id": key}}
            row.extra_metadata = {**meta, "_deletion_audit": audit}
            db.commit()
            continue
        row.deleted_at = utcnow()
        row.sync_error = None
        meta.pop("deletion_pending", None)
        if meta.pop("correction_pending", None):
            revision = str(meta["correction_revision"])
            corrections = dict(meta["_correction_audit"])
            corrections[revision] = {**corrections[revision], "status": "cancelled_by_deletion"}
            meta["_correction_audit"] = corrections
        meta["_deletion_audit"] = {**audit, "confirmed_at": _epoch(row.deleted_at)}
        row.extra_metadata = meta
        db.commit()
        _stale_summaries(db, memory_id)
        return {**result, "status": "deleted", "geniffy_deleted": True, "sync_status": row.sync_status}
