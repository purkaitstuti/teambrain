"""Idempotency-Key support (Task 8).

Clients may send ``Idempotency-Key`` on retryable POST endpoints. The
first successful response is stored scoped to (scope, key, actor):

- same key + same payload  -> stored response returned, no duplicate work;
- same key + other payload -> 409 conflict (clear client error);
- no header               -> legacy behavior, nothing stored.

The unique constraint on (scope, key, actor_id) is the race guard:
concurrent first-submits collide there and the loser re-reads the
winner's record instead of creating a second resource.
"""

import hashlib
import json

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.background_job import IdempotencyKey

HEADER_NAME = "Idempotency-Key"


def payload_hash(payload) -> str:
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(canonical.encode()).hexdigest()


def find_record(db: Session, scope: str, key: str, actor_id: str) -> IdempotencyKey | None:
    return db.scalar(
        select(IdempotencyKey).where(
            IdempotencyKey.scope == scope,
            IdempotencyKey.key == key,
            IdempotencyKey.actor_id == actor_id,
        )
    )


def lookup(db: Session, scope: str, key: str | None, actor_id: str, payload) -> tuple[dict | None, bool]:
    """Returns (stored_response_body, conflict). (None, False) = proceed."""
    if not key:
        return None, False
    record = find_record(db, scope, key, actor_id)
    if record is None:
        return None, False
    if record.request_hash != payload_hash(payload):
        return None, True
    return dict(record.response_body or {}), False


def store(
    db: Session,
    scope: str,
    key: str,
    actor_id: str,
    payload,
    response_status: int,
    response_body: dict,
    resource_id: str | None = None,
) -> IdempotencyKey | None:
    existing = find_record(db, scope, key, actor_id)
    if existing is not None:
        return existing
    record = IdempotencyKey(
        scope=scope,
        key=key,
        actor_id=actor_id,
        request_hash=payload_hash(payload),
        response_status=response_status,
        response_body=dict(response_body or {}),
        resource_id=str(resource_id) if resource_id is not None else None,
    )
    db.add(record)
    try:
        db.commit()
    except Exception:
        db.rollback()
        return find_record(db, scope, key, actor_id)
    db.refresh(record)
    return record
