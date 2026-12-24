"""Memory relationship intelligence (Task 6).

Identifies typed relationships between memories using the existing
Geniffy semantic search for candidates plus deterministic local token
analysis (the same metrics as Task 3 duplicate detection). Similarity
alone never proves equivalence:

- High-confidence deterministic outcomes (Task 3 duplicate metric,
  strong overlap) become ``confirmed`` ``duplicate_of``/``related_to``
  with explainable evidence.
- Suspected contradictions and heuristic supersessions become
  ``candidate`` relationships requiring administrator review; both
  original memories are preserved untouched and neither is chosen over
  the other automatically.
- Explicit agent declarations (including explicit supersession) are
  recorded with the authenticated actor as provenance.

All creation is idempotent (unique source/target/type, canonical
ordering for symmetric types) and best-effort: analysis failures never
block or roll back normal memory creation (callers wrap in try/except
and this module itself swallows Geniffy outages).
"""

from __future__ import annotations

import re
from datetime import datetime, timezone

from sqlalchemy import or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.agent import utcnow
from app.models.memory import (
    LIFECYCLE_CONFLICTED,
    LIFECYCLE_CURRENT,
    LIFECYCLE_POTENTIALLY_OUTDATED,
    LIFECYCLE_SUPERSEDED,
    LIFECYCLE_UNDER_REVIEW,
    Memory,
)
from app.models.memory_relationship import (
    REL_CONTRADICTS,
    REL_DEPENDS_ON,
    REL_DERIVED_FROM,
    REL_DUPLICATE_OF,
    REL_RELATED_TO,
    REL_RESOLVES,
    REL_SUPERSEDES,
    REL_UPDATES,
    RELATIONSHIP_TYPES,
    REVIEW_APPROVED,
    REVIEW_NOT_REQUIRED,
    REVIEW_PENDING,
    REVIEW_REJECTED,
    REVIEW_RESOLVED,
    STATUS_CANDIDATE,
    STATUS_CONFIRMED,
    STATUS_REJECTED,
    STATUS_RESOLVED,
    SYMMETRIC_TYPES,
    MemoryRelationship,
)
from app.repositories import memory_repository
from app.services import memory_service

_TOKEN_RE = re.compile(r"[a-z0-9]+")
_NUMBER_RE = re.compile(r"\b\d+(?:\.\d+)?\b")

_NEGATIONS = {"not", "no", "never", "without", "cannot", "cant", "isnt", "doesnt", "dont"}

# Antonym token pairs: presence of opposite terms in otherwise similar
# memories is a contradiction candidate (not proof).
_ANTONYM_PAIRS = [
    ("complete", "incomplete"),
    ("completed", "incomplete"),
    ("finished", "unfinished"),
    ("enabled", "disabled"),
    ("supported", "unsupported"),
    ("available", "unavailable"),
    ("working", "broken"),
    ("works", "fails"),
    ("passes", "fails"),
    ("passing", "failing"),
    ("healthy", "unhealthy"),
    ("open", "closed"),
    ("required", "optional"),
    ("approved", "rejected"),
    ("merged", "reverted"),
]

# Mutually exclusive technology alternatives within a group: two similar
# memories naming different members of a group likely conflict.
_ALTERNATIVE_GROUPS = [
    {"postgresql", "postgres", "sqlite", "mysql", "mariadb", "mongodb", "redis", "cassandra", "dynamodb"},
    {"python", "javascript", "typescript", "java", "golang", "rust", "ruby"},
    {"kubernetes", "nomad", "ecs", "ec2"},
]

_SUPERSEDE_MARKERS = (
    "supersedes",
    "supersede",
    "replaces",
    "replaced by",
    "no longer uses",
    "now uses",
    "instead of",
    "updated decision",
    "new decision",
    "deprecates",
    "obsoletes",
)

_RESOLUTION_CATEGORIES = {"bug_resolution", "lesson_learned"}
_PROBLEM_CATEGORIES = {"bug_report", "unresolved_problem"}

MAX_CANDIDATES = 10
MAX_RELATED_PER_MEMORY = 3


class RelationshipNotFoundError(LookupError):
    pass


def _epoch(value: datetime | None) -> float | None:
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.timestamp()


def _tokens(text: str | None) -> set[str]:
    return set(_TOKEN_RE.findall((text or "").lower()))


def canonical_pair(source_id: int, target_id: int, rel_type: str) -> tuple[int, int]:
    if rel_type in SYMMETRIC_TYPES and target_id < source_id:
        return target_id, source_id
    return source_id, target_id


def get_relationship(db: Session, relationship_id: int) -> MemoryRelationship | None:
    return db.get(MemoryRelationship, relationship_id)


def find_relationship(
    db: Session, source_id: int, target_id: int, rel_type: str
) -> MemoryRelationship | None:
    source_id, target_id = canonical_pair(source_id, target_id, rel_type)
    return db.scalar(
        select(MemoryRelationship).where(
            MemoryRelationship.source_memory_id == source_id,
            MemoryRelationship.target_memory_id == target_id,
            MemoryRelationship.relationship_type == rel_type,
        )
    )


def _memory_summary(db: Session, memory_id: int) -> dict | None:
    record = memory_repository.get_by_id(db, memory_id, include_deleted=True)
    if record is None:
        return None
    agent_name = None
    from app.repositories import agent_repository

    if record.agent_id:
        agent = agent_repository.get_by_agent_id(db, record.agent_id)
        agent_name = agent.name if agent else None
    return {
        "id": record.id,
        "db_id": record.id,
        "title": record.title,
        "agent_id": record.agent_id,
        "agent_name": agent_name,
        "lifecycle_status": record.lifecycle_status,
        "deleted": record.deleted_at is not None,
    }


def relationship_to_dict(db: Session, rel: MemoryRelationship) -> dict:
    return {
        "id": rel.id,
        "source_memory_id": rel.source_memory_id,
        "target_memory_id": rel.target_memory_id,
        "relationship_type": rel.relationship_type,
        "status": rel.status,
        "review_status": rel.review_status,
        "needs_review": bool(rel.needs_review),
        "actor_agent_id": rel.actor_agent_id,
        "actor_kind": rel.actor_kind,
        "actor_label": rel.actor_label,
        "explanation": rel.explanation,
        "evidence": rel.evidence or {},
        "reviewed_by": rel.reviewed_by,
        "reviewed_at": _epoch(rel.reviewed_at),
        "review_reason": rel.review_reason,
        "created_at": _epoch(rel.created_at),
        "updated_at": _epoch(rel.updated_at),
        "source_memory": _memory_summary(db, rel.source_memory_id),
        "target_memory": _memory_summary(db, rel.target_memory_id),
    }


def create_relationship(
    db: Session,
    source_memory_id: int,
    target_memory_id: int,
    rel_type: str,
    *,
    actor_agent_id: str | None = None,
    actor_kind: str = "system",
    actor_label: str | None = None,
    explanation: str = "",
    evidence: dict | None = None,
    status: str = STATUS_CANDIDATE,
    needs_review: bool = True,
    commit: bool = True,
) -> tuple[MemoryRelationship, bool]:
    """Idempotently create (or fetch) a relationship. Returns
    (relationship, created). Explicit confirmed supersession applies
    the superseded lifecycle label to the target."""
    if rel_type not in RELATIONSHIP_TYPES:
        raise ValueError(f"Unknown relationship type: {rel_type}")
    if source_memory_id == target_memory_id:
        raise ValueError("A memory cannot be related to itself.")
    source_id, target_id = canonical_pair(source_memory_id, target_memory_id, rel_type)
    existing = find_relationship(db, source_id, target_id, rel_type)
    if existing is not None:
        return existing, False
    rel = MemoryRelationship(
        source_memory_id=source_id,
        target_memory_id=target_id,
        relationship_type=rel_type,
        status=status,
        review_status=REVIEW_PENDING if needs_review else REVIEW_NOT_REQUIRED,
        needs_review=needs_review,
        actor_agent_id=actor_agent_id,
        actor_kind=actor_kind,
        actor_label=actor_label,
        explanation=explanation or "",
        evidence=dict(evidence or {}),
    )
    db.add(rel)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        existing = find_relationship(db, source_id, target_id, rel_type)
        if existing is not None:
            return existing, False
        raise
    if commit:
        db.commit()
        db.refresh(rel)
    if rel_type == REL_SUPERSEDES and status == STATUS_CONFIRMED:
        _apply_supersession(db, rel)
    elif status in (STATUS_CANDIDATE, STATUS_CONFIRMED):
        refresh_lifecycle(db, source_id)
        refresh_lifecycle(db, target_id)
    return rel, True


def _apply_supersession(db: Session, rel: MemoryRelationship) -> None:
    target = memory_repository.get_by_id(db, rel.target_memory_id, include_deleted=True)
    if target is not None and target.deleted_at is None:
        target.lifecycle_status = LIFECYCLE_SUPERSEDED
        target.superseded_by_id = rel.source_memory_id
        db.commit()
    try:
        from app.services import consolidation_service

        consolidation_service.mark_stale_for_memory(db, rel.target_memory_id)
    except Exception as error:
        print("CONSOLIDATION STALE MARK SKIPPED:", type(error).__name__)
    refresh_lifecycle(db, rel.source_memory_id)


def refresh_lifecycle(db: Session, memory_id: int) -> str | None:
    """Recompute a memory's stored lifecycle label from its relationships.

    Priority: superseded (confirmed supersession) > conflicted
    (active contradiction candidate/confirmed) > under_review (pending
    supersession candidate targeting it) > potentially_outdated
    (confirmed updates relationship) > current. Recency alone never
    changes the label, and stale labels from rejected/resolved
    relationships are cleared.
    """
    record = memory_repository.get_by_id(db, memory_id, include_deleted=True)
    if record is None:
        return None
    if record.lifecycle_status == LIFECYCLE_SUPERSEDED and record.superseded_by_id is not None:
        confirmed = find_relationship(db, record.superseded_by_id, memory_id, REL_SUPERSEDES)
        if confirmed is not None and confirmed.status == STATUS_CONFIRMED:
            return record.lifecycle_status
        record.superseded_by_id = None
    rels = list(
        db.scalars(
            select(MemoryRelationship).where(
                or_(
                    MemoryRelationship.source_memory_id == memory_id,
                    MemoryRelationship.target_memory_id == memory_id,
                )
            )
        ).all()
    )
    new_status = LIFECYCLE_CURRENT
    active = [r for r in rels if r.status in (STATUS_CANDIDATE, STATUS_CONFIRMED)]
    superseding = [
        r for r in active
        if r.relationship_type == REL_SUPERSEDES and r.status == STATUS_CONFIRMED
        and r.target_memory_id == memory_id
    ]
    if superseding:
        record.lifecycle_status = LIFECYCLE_SUPERSEDED
        record.superseded_by_id = superseding[0].source_memory_id
        db.commit()
        return record.lifecycle_status
    if any(r.relationship_type == REL_CONTRADICTS for r in active):
        new_status = LIFECYCLE_CONFLICTED
    elif any(
        r.relationship_type == REL_SUPERSEDES and r.status == STATUS_CANDIDATE
        and r.target_memory_id == memory_id
        for r in active
    ):
        new_status = LIFECYCLE_UNDER_REVIEW
    elif any(
        r.relationship_type == REL_UPDATES and r.status == STATUS_CONFIRMED
        and r.target_memory_id == memory_id
        for r in active
    ):
        new_status = LIFECYCLE_POTENTIALLY_OUTDATED
    if record.lifecycle_status != new_status:
        record.lifecycle_status = new_status
        if new_status != LIFECYCLE_SUPERSEDED:
            record.superseded_by_id = None
        db.commit()
    return record.lifecycle_status


def refresh_lifecycle_for_ids(db: Session, memory_ids) -> None:
    for memory_id in memory_ids:
        refresh_lifecycle(db, memory_id)


def list_for_memory(db: Session, memory_id: int, include_rejected: bool = False) -> list[MemoryRelationship]:
    rows = list(
        db.scalars(
            select(MemoryRelationship)
            .where(
                or_(
                    MemoryRelationship.source_memory_id == memory_id,
                    MemoryRelationship.target_memory_id == memory_id,
                )
            )
            .order_by(MemoryRelationship.created_at.desc(), MemoryRelationship.id.desc())
        ).all()
    )
    if not include_rejected:
        rows = [r for r in rows if r.status != STATUS_REJECTED]
    return rows


def list_relationships(
    db: Session,
    status: str | None = None,
    rel_type: str | None = None,
    memory_id: int | None = None,
    agent_id: str | None = None,
    limit: int = 50,
    offset: int = 0,
    visibility_filter=None,
) -> tuple[list[MemoryRelationship], int]:
    query = select(MemoryRelationship).order_by(
        MemoryRelationship.created_at.desc(), MemoryRelationship.id.desc()
    )
    if status:
        query = query.where(MemoryRelationship.status == status)
    if rel_type:
        query = query.where(MemoryRelationship.relationship_type == rel_type)
    if memory_id:
        query = query.where(
            or_(
                MemoryRelationship.source_memory_id == memory_id,
                MemoryRelationship.target_memory_id == memory_id,
            )
        )
    if agent_id:
        query = query.where(MemoryRelationship.actor_agent_id == agent_id)
    rows = db.scalars(query).all()
    if visibility_filter is not None:
        rows = [row for row in rows if visibility_filter(row)]
    return rows[offset : offset + limit], len(rows)


def _contradiction_evidence(new_text: str, old_text: str, metrics: dict) -> dict | None:
    """Deterministic contradiction heuristics. Returns evidence dict when
    conflicting claims are suspected, else None. Different wording alone
    is not a contradiction: we require substantial shared subject matter
    plus a concrete conflicting signal (antonym pair, alternative
    technologies, disjoint numbers, or negation asymmetry)."""
    new_tokens = _tokens(new_text)
    old_tokens = _tokens(old_text)
    shared = new_tokens & old_tokens
    if len(shared) < 3 or metrics["jaccard"] < 0.15:
        return None
    reasons: list[str] = []
    details: dict = {"matched_terms": metrics["matched_terms"]}

    for a, b in _ANTONYM_PAIRS:
        if (a in new_tokens and b in old_tokens) or (b in new_tokens and a in old_tokens):
            reasons.append(f"antonym pair: '{a}' vs '{b}'")
            details["antonym_pair"] = [a, b]
            break

    for group in _ALTERNATIVE_GROUPS:
        new_alt = sorted(new_tokens & group)
        old_alt = sorted(old_tokens & group)
        if new_alt and old_alt and not (set(new_alt) & set(old_alt)):
            reasons.append(f"different alternatives in same group: {new_alt} vs {old_alt}")
            details["alternatives"] = {"new": new_alt, "existing": old_alt}
            break

    new_numbers = set(_NUMBER_RE.findall(new_text or ""))
    old_numbers = set(_NUMBER_RE.findall(old_text or ""))
    if new_numbers and old_numbers and not (new_numbers & old_numbers) and metrics["jaccard"] >= 0.3:
        reasons.append(f"conflicting numeric values: {sorted(new_numbers)} vs {sorted(old_numbers)}")
        details["numbers"] = {"new": sorted(new_numbers), "existing": sorted(old_numbers)}

    new_neg = bool(new_tokens & _NEGATIONS)
    old_neg = bool(old_tokens & _NEGATIONS)
    if new_neg != old_neg and metrics["jaccard"] >= 0.3:
        reasons.append("negation asymmetry between otherwise similar claims")
        details["negation"] = {"new": new_neg, "existing": old_neg}

    if not reasons:
        return None
    details["reasons"] = reasons
    details["jaccard"] = metrics["jaccard"]
    return details


def _category_of(memory_dict: dict) -> str | None:
    metadata = memory_dict.get("metadata") or {}
    category = metadata.get("category")
    return category.strip().lower() if isinstance(category, str) else None


def analyze_new_memory(db: Session, memory_id: int, actor_agent_id: str | None, *, principal=None) -> dict:
    """Best-effort relationship analysis for a newly created memory.

    One Geniffy search supplies candidates; all judgements are local and
    deterministic. Failures are reported in ``warnings`` and never raise
    (except unknown memory, which raises LookupError for the caller).
    Returns {"created": [...], "existing": n, "warnings": [...]}.
    """
    record = memory_repository.get_by_id(db, memory_id, include_deleted=True)
    if record is None:
        raise LookupError(f"Memory {memory_id} not found")
    result: dict = {"created": [], "existing": 0, "warnings": []}
    if record.deleted_at is not None:
        return result
    query = f"{record.title or ''} {record.content}".strip()[:500]
    try:
        candidates = memory_service.search_memories(
            db, query, MAX_CANDIDATES, actor_agent_id, workspace_id=record.workspace_id, principal=principal
        )
    except ValueError:
        raise
    except Exception as error:  # Geniffy unavailable: skip analysis gracefully
        print("RELATIONSHIP ANALYSIS UNAVAILABLE:", type(error).__name__)
        result["warnings"].append("candidate_search_unavailable")
        return result

    actor_kind = "agent" if actor_agent_id else "system"
    new_text_lower = (record.content or "").lower()
    has_supersede_marker = any(marker in new_text_lower for marker in _SUPERSEDE_MARKERS)
    related_created = 0

    for candidate in candidates:
        other_id = candidate.get("db_id")
        if not other_id or other_id == memory_id:
            continue
        other = memory_repository.get_by_id(db, other_id, include_deleted=True)
        if other is None or other.workspace_id != record.workspace_id or not memory_service._retrievable(other):
            continue
        metrics = memory_service._text_similarity(
            record.title, record.content, candidate.get("title"), candidate.get("text") or candidate.get("content")
        )
        public_metrics = {
            key: metrics[key] for key in ("jaccard", "new_information_ratio", "matched_terms")
        }
        is_dup = memory_service._is_duplicate(metrics)

        def _record(rel_type, explanation, evidence, status, needs_review):
            rel, created = create_relationship(
                db,
                memory_id,
                other_id,
                rel_type,
                actor_agent_id=actor_agent_id,
                actor_kind=actor_kind,
                actor_label=actor_agent_id or "system",
                explanation=explanation,
                evidence=evidence,
                status=status,
                needs_review=needs_review,
            )
            if created:
                result["created"].append(relationship_to_dict(db, rel))
            else:
                result["existing"] += 1
            return rel

        # Contradiction evidence wins over the duplicate metric: texts that
        # are near-identical except for one conflicting claim (PostgreSQL
        # vs SQLite, 30s vs 300s, complete vs incomplete) contradict; they
        # are not duplicates.
        contradiction = _contradiction_evidence(record.content, candidate["content"], metrics)
        if contradiction is not None:
            _record(
                REL_CONTRADICTS,
                "Potential contradiction requiring review: " + "; ".join(contradiction["reasons"]) + ". "
                "Both memories are preserved; no winner is chosen automatically.",
                {"metrics": public_metrics, **contradiction, "detector": "contradiction_heuristic"},
                STATUS_CANDIDATE,
                True,
            )
            continue

        if is_dup:
            _record(
                REL_DUPLICATE_OF,
                "Deterministic token metrics meet the Task 3 duplicate threshold "
                f"(jaccard={metrics['jaccard']}, new_information_ratio={metrics['new_information_ratio']}).",
                {"metrics": public_metrics, "detector": "token_duplicate_metric"},
                STATUS_CONFIRMED,
                False,
            )
            continue

        if has_supersede_marker and metrics["jaccard"] >= 0.3:
            _record(
                REL_SUPERSEDES,
                "New memory contains explicit supersession language and overlaps the "
                "existing memory; proposed supersession requires administrator approval.",
                {"metrics": public_metrics, "detector": "supersession_marker"},
                STATUS_CANDIDATE,
                True,
            )
            continue

        new_category = _category_of(memory_service.memory_to_dict(db, record))
        other_category = _category_of(candidate)
        if new_category in _RESOLUTION_CATEGORIES and other_category in _PROBLEM_CATEGORIES and metrics["jaccard"] >= 0.3:
            _record(
                REL_RESOLVES,
                "New memory is categorized as a resolution/lesson addressing an existing "
                "problem memory (candidate; review if uncertain).",
                {"metrics": public_metrics, "detector": "category_resolution"},
                STATUS_CANDIDATE,
                False,
            )
            continue

        if metrics["jaccard"] >= memory_service.RELATED_JACCARD_THRESHOLD and related_created < MAX_RELATED_PER_MEMORY:
            _, created = create_relationship(
                db,
                memory_id,
                other_id,
                REL_RELATED_TO,
                actor_agent_id=actor_agent_id,
                actor_kind=actor_kind,
                actor_label=actor_agent_id or "system",
                explanation=(
                    f"Existing memory is semantically and lexically related "
                    f"(jaccard={metrics['jaccard']}); relationship is informational, "
                    "not equivalence."
                ),
                evidence={"metrics": public_metrics, "detector": "related_metric"},
                status=STATUS_CONFIRMED,
                needs_review=False,
            )
            if created:
                related_created += 1
                result["created"].append(
                    relationship_to_dict(db, find_relationship(db, memory_id, other_id, REL_RELATED_TO))
                )
            else:
                result["existing"] += 1
    # creating facts: related/duplicate above refresh lifecycle via create_relationship
    refresh_lifecycle(db, memory_id)
    return result


def analyze_memory_best_effort(db: Session, memory_id: int, actor_agent_id: str | None, *, principal=None) -> dict:
    """Wrapper used by creation paths: never raises, never blocks the
    caller's completed work. Rolls back partial analysis state on error."""
    try:
        return analyze_new_memory(db, memory_id, actor_agent_id, principal=principal)
    except Exception as error:
        try:
            db.rollback()
        except Exception:
            pass
        print("RELATIONSHIP ANALYSIS SKIPPED:", type(error).__name__)
        return {"created": [], "existing": 0, "warnings": ["analysis_failed"]}


def declare_relationship(
    db: Session,
    source_memory_id: int,
    target_memory_id: int,
    rel_type: str,
    *,
    actor_agent_id: str | None,
    actor_kind: str,
    actor_label: str | None,
    explanation: str = "",
) -> tuple[MemoryRelationship, bool]:
    """Explicit agent/admin declaration. ``contradicts`` declarations are
    recorded as candidates needing review; explicit supersession is
    confirmed and applied (the submitting agent's statement is the
    evidence); other explicit types are confirmed."""
    source = memory_repository.get_by_id(db, source_memory_id, include_deleted=True)
    target = memory_repository.get_by_id(db, target_memory_id, include_deleted=True)
    if source is None or target is None:
        raise LookupError("Source or target memory not found.")
    if source.deleted_at is not None or target.deleted_at is not None:
        raise ValueError("Relationships cannot involve deleted memories.")
    if rel_type == REL_CONTRADICTS:
        status, needs_review = STATUS_CANDIDATE, True
    else:
        status, needs_review = STATUS_CONFIRMED, False
    return create_relationship(
        db,
        source_memory_id,
        target_memory_id,
        rel_type,
        actor_agent_id=actor_agent_id,
        actor_kind=actor_kind,
        actor_label=actor_label,
        explanation=explanation or f"Explicitly declared by {actor_label or actor_kind}.",
        evidence={"detector": "explicit_declaration"},
        status=status,
        needs_review=needs_review,
    )


def review_relationship(
    db: Session,
    relationship_id: int,
    decision: str,
    reviewer: str,
    reason: str | None = None,
) -> MemoryRelationship:
    """Administrator review. decision: approve | reject | resolve.

    Terminal decisions are claim-once under concurrency: the first
    reviewer wins via a conditional UPDATE on ``reviewed_at IS NULL``.
    Repeating the same decision is idempotent; a conflicting decision
    after a terminal decision raises ValueError instead of flipping it.
    """
    rel = get_relationship(db, relationship_id)
    if rel is None:
        raise RelationshipNotFoundError(f"Relationship {relationship_id} not found")
    _expected = {"approve": REVIEW_APPROVED, "reject": REVIEW_REJECTED, "resolve": REVIEW_RESOLVED}
    if decision not in _expected:
        raise ValueError(f"Unknown review decision: {decision}")
    if rel.reviewed_at is not None:
        if rel.review_status == _expected[decision]:
            return rel
        raise ValueError("Relationship has already been reviewed; conflicting terminal decisions are not allowed.")
    if decision == "approve" and rel.status == STATUS_REJECTED:
        raise ValueError("A rejected relationship cannot be approved; declare it anew.")
    claimed = db.execute(
        update(MemoryRelationship)
        .where(MemoryRelationship.id == relationship_id, MemoryRelationship.reviewed_at.is_(None))
        .values(reviewed_by=reviewer, reviewed_at=utcnow(), review_reason=reason)
    )
    if claimed.rowcount != 1:
        db.rollback()
        fresh = get_relationship(db, relationship_id)
        if fresh is not None and fresh.review_status == _expected[decision]:
            return fresh
        raise ValueError("Relationship has already been reviewed; conflicting terminal decisions are not allowed.")
    db.refresh(rel)
    if decision == "approve":
        rel.status = STATUS_CONFIRMED
        rel.review_status = REVIEW_APPROVED
        rel.needs_review = False
    elif decision == "reject":
        rel.status = STATUS_REJECTED
        rel.review_status = REVIEW_REJECTED
        rel.needs_review = False
        if rel.relationship_type == REL_SUPERSEDES and rel.target_memory_id:
            target = memory_repository.get_by_id(db, rel.target_memory_id, include_deleted=True)
            if target is not None and target.superseded_by_id == rel.source_memory_id:
                target.superseded_by_id = None
    elif decision == "resolve":
        rel.status = STATUS_RESOLVED
        rel.review_status = REVIEW_RESOLVED
        rel.needs_review = False
    else:
        raise ValueError(f"Unknown review decision: {decision}")
    rel.reviewed_by = reviewer
    rel.reviewed_at = utcnow()
    rel.review_reason = reason
    db.commit()
    db.refresh(rel)
    if rel.relationship_type == REL_SUPERSEDES and decision == "approve":
        _apply_supersession(db, rel)
    refresh_lifecycle_for_ids(db, [rel.source_memory_id, rel.target_memory_id])
    db.refresh(rel)
    return rel


def review_queue(db: Session, limit: int = 50) -> dict:
    pending = list(
        db.scalars(
            select(MemoryRelationship)
            .where(
                MemoryRelationship.needs_review.is_(True),
                MemoryRelationship.status == STATUS_CANDIDATE,
            )
            .order_by(MemoryRelationship.created_at.asc())
            .limit(limit)
        ).all()
    )
    return {"relationships": [relationship_to_dict(db, r) for r in pending], "total": len(pending)}


def annotations_for_memories(db: Session, memory_ids: list[int]) -> dict[int, dict]:
    """Batch lifecycle/relationship annotations for search/context results:
    superseded-by, conflict counterparties, related IDs, pending-review flags."""
    annotations: dict[int, dict] = {mid: {} for mid in memory_ids if mid}
    if not annotations:
        return annotations
    rows = list(
        db.scalars(
            select(MemoryRelationship).where(
                or_(
                    MemoryRelationship.source_memory_id.in_(list(annotations)),
                    MemoryRelationship.target_memory_id.in_(list(annotations)),
                )
            )
        ).all()
    )
    for rel in rows:
        if rel.status == STATUS_REJECTED:
            continue
        for owner, other in (
            (rel.source_memory_id, rel.target_memory_id),
            (rel.target_memory_id, rel.source_memory_id),
        ):
            if owner not in annotations:
                continue
            entry = annotations[owner]
            if rel.relationship_type == REL_CONTRADICTS and rel.status in (STATUS_CANDIDATE, STATUS_CONFIRMED):
                entry.setdefault("contradicts", []).append(other)
                entry["conflict_warning"] = (
                    f"Memory {owner} may contradict memory {other}; treat both with "
                    "caution until reviewed."
                )
            if rel.relationship_type == REL_RELATED_TO:
                entry.setdefault("related_memory_ids", []).append(other)
            if rel.relationship_type == REL_SUPERSEDES and rel.target_memory_id == owner:
                if rel.status == STATUS_CONFIRMED:
                    entry["superseded_by_id"] = rel.source_memory_id
                elif rel.status == STATUS_CANDIDATE:
                    entry.setdefault("supersession_candidates", []).append(rel.source_memory_id)
    # dedupe lists, keep order
    for entry in annotations.values():
        for key in ("contradicts", "related_memory_ids", "supersession_candidates"):
            if key in entry:
                entry[key] = list(dict.fromkeys(entry[key]))
    return annotations


def context_notes(db: Session, memories: list[dict]) -> list[str]:
    """Human/agent-readable guidance derived from lifecycle and pending
    relationships among the retrieved memories. Notes never assert a
    winner in unresolved conflicts."""
    notes: list[str] = []
    ids = [m.get("db_id") for m in memories if m.get("db_id")]
    if not ids:
        return notes
    by_id = {m.get("db_id"): m for m in memories if m.get("db_id")}
    for memory_id in ids:
        memory = by_id[memory_id]
        if memory.get("lifecycle_status") == LIFECYCLE_SUPERSEDED or memory.get("is_superseded"):
            notes.append(
                f"Memory {memory_id} is superseded"
                + (f" by memory {memory.get('superseded_by_id')}" if memory.get("superseded_by_id") else "")
                + "; prefer the superseding record over it (the original is preserved for history)."
            )
        if memory.get("conflict_warning"):
            notes.append(str(memory["conflict_warning"]) + " Both records are preserved unreviewed.")
        if memory.get("lifecycle_status") == LIFECYCLE_POTENTIALLY_OUTDATED:
            notes.append(f"Memory {memory_id} may be outdated; an update exists - check the linked newer memory.")
        if memory.get("lifecycle_status") == LIFECYCLE_UNDER_REVIEW:
            notes.append(f"Memory {memory_id} is under review (possible supersession pending); treat as not yet approved.")
    # Dedupe conflict warnings (both sides may restate the same pair).
    seen: set[str] = set()
    unique: list[str] = []
    for note in notes:
        if note not in seen:
            seen.add(note)
            unique.append(note)
    return unique


__all__ = [
    "MAX_CANDIDATES",
    "RelationshipNotFoundError",
    "analyze_memory_best_effort",
    "analyze_new_memory",
    "annotations_for_memories",
    "context_notes",
    "declare_relationship",
    "find_relationship",
    "get_relationship",
    "list_for_memory",
    "list_relationships",
    "refresh_lifecycle",
    "relationship_to_dict",
    "review_queue",
    "review_relationship",
]
