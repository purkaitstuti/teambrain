"""Bounded Geniffy inventory and migration. Run from backend with python -m scripts.migrate_memories."""
import argparse
import json
import uuid
from collections import Counter

from fastapi.encoders import jsonable_encoder
from geniffy import NotFoundError
from sqlalchemy import func, select, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm.attributes import flag_modified

from app.db.database import get_session_factory
from app.models.agent import utcnow
from app.models.memory import Memory, SYNC_FAILED, SYNC_PENDING, SYNC_SYNCED
from app.services import geniffy_service as provider, memory_service as memories
from app.services.agent_service import get_agent_labels

CHECKPOINT = "_geniffy_migration"


def _save_progress(db, row, state, *, external=None, source=None):
    """Keep the application edit time unchanged, including across interrupted runs."""
    metadata = dict(row.extra_metadata)
    if external:
        metadata["external_id"] = external
    if state == "verified":
        metadata.pop(CHECKPOINT, None)
        row.geniffy_source_id = source
        if row.sync_status != SYNC_SYNCED or row.last_sync_at is None:
            row.last_sync_at = utcnow()
        row.sync_status = SYNC_SYNCED
        row.sync_error = None
    else:
        metadata[CHECKPOINT] = {"state": state, "source_id": source}
    row.extra_metadata = metadata
    flag_modified(row, "updated_at")
    db.commit()


def _inspect(db, row, apply, report):
    meta = row.extra_metadata
    if row.deleted_at is not None:
        return "deleted", "deleted"
    if meta.get("deletion_pending"):
        return "deletion_pending", "deletion_pending"
    if meta.get("correction_pending"):
        return "reconcile", "correction_pending"
    if row.lifecycle_status == "superseded":
        return "superseded", "superseded"
    if not memories._retrievable(row) or not row.content.strip():
        return "reconcile", "untrusted_or_empty"

    progress = meta.get(CHECKPOINT, {})
    if not isinstance(progress, dict) or (progress and progress.get("state") not in (
        "prepared", "accepted", "failed", "awaiting_indexing", "reconcile"
    )):
        return "reconcile", "invalid_checkpoint"
    external = meta.get("external_id")
    sid = row.geniffy_source_id or progress.get("source_id")
    if external is not None and (not isinstance(external, str) or not external.strip()):
        return "reconcile", "invalid_external_id"
    if sid is not None and (not isinstance(sid, str) or not sid.strip()):
        return "reconcile", "invalid_source_id"
    if memories.association_conflict(db, row.id, external_id=external, source_id=sid):
        return "reconcile", "ambiguous_owner"

    # Integer IDs identify individual facts. A ranked hit never establishes ownership.
    if row.geniffy_id is not None:
        detail = jsonable_encoder(provider.get_memory(row.geniffy_id))
        fact = detail.get("memory", detail)
        fact_sid = (fact.get("source") or {}).get("id")
        matched = next(memories._matched_hits(db, [fact]), None)
        if (not matched or matched[0].id != row.id or fact.get("id") != row.geniffy_id
                or not fact_sid or (sid and sid != fact_sid)):
            return "reconcile", "integer_source_mismatch"
        sid = fact_sid

    previously_synced = row.last_sync_at is not None or row.sync_status == SYNC_SYNCED
    if not external and not sid:
        if (previously_synced or row.sync_attempts or row.sync_error
                or row.sync_status not in (SYNC_PENDING, "unsynced", "local")):
            return "reconcile", "missing_prior_identity"
        if not apply:
            return "needs_migration", "local_only"
        # Persist the key before any write to Geniffy. Recheck under the same
        # lock as saves/corrections/deletions after the commit releases it.
        _save_progress(db, row, "prepared", external=str(uuid.uuid4()))
        return "reload", "prepared"

    try:
        source = jsonable_encoder(provider.get_source_by_external_id(external) if external
                                  else provider.get_source(sid))
    except NotFoundError:
        if progress.get("source_id") and progress.get("state") in ("accepted", "awaiting_indexing"):
            return "awaiting_indexing", "receipt_not_visible"
        if (sid or previously_synced or progress.get("state") in ("awaiting_indexing", "reconcile")
                or row.sync_status not in (SYNC_PENDING, SYNC_FAILED, "unsynced", "local")):
            return "reconcile", "missing_remote_source"
        if not apply:
            return "needs_migration", "external_not_found"
        labels = get_agent_labels(db, row.agent_id) if row.agent_id else None
        accepted = jsonable_encoder(provider.submit_source(row.content, row.title, labels, external))
        report["accepted"] += 1
        sid = accepted.get("id")
        if not sid or accepted.get("external_id") not in (None, external):
            return "reconcile", "invalid_upload_receipt"
        # Persist the receipt independently of indexing and read-back.
        _save_progress(db, row, "accepted", source=sid)
        return "reload", "accepted"

    if not source.get("id") or (sid and sid != source["id"]):
        return "reconcile", "source_mismatch"
    sid = source["id"]
    remote_key = source.get("external_id")
    if not remote_key or (external and external != remote_key):
        return "reconcile", "external_id_mismatch"
    if not external:
        # A source-only legacy row can recover its key from a trusted source.
        reverse = jsonable_encoder(provider.get_source_by_external_id(remote_key))
        if reverse.get("id") != sid or reverse.get("external_id") != remote_key:
            return "reconcile", "reverse_lookup_mismatch"
        external = remote_key
    if memories.association_conflict(db, row.id, external_id=external, source_id=sid):
        return "reconcile", "ambiguous_owner"
    # Pin a discovered source even if its text isn't readable yet. A later
    # lookup failure must not turn an existing remote source into a new upload.
    if apply and not row.geniffy_source_id and not progress.get("source_id"):
        _save_progress(db, row, "accepted", source=sid)
        return "reload", "source_found"
    if source.get("status") in ("reading", "waiting"):
        return "awaiting_indexing", "provider_processing"
    if source.get("status") != "learned":
        return "failed", "source_not_learned"

    # Use the same direct read as TeamBrain. For integer detail we already
    # checked the exact fact above, but still need to verify the full source.
    if row.geniffy_source_id and row.geniffy_id is None:
        result = memories._retrieval_record(db, row)
        if result["content_source"] != "geniffy":
            return "failed", "readback_unavailable"
        content = result["content"]
    else:
        content = provider.get_source_text(sid)
    if not content:
        return "awaiting_indexing", "text_unavailable"
    if content != row.content:
        return "reconcile", "content_differs"
    needs_link = not row.geniffy_source_id or not meta.get("external_id") or row.sync_status != SYNC_SYNCED
    if needs_link and not apply:
        return "needs_migration", "link_only"
    if apply and (needs_link or progress):
        _save_progress(db, row, "verified", external=external, source=sid)
    return "verified", "link_recovered" if needs_link else "matched"


def _process(db, memory_id, apply, report):
    while True:
        row = memories._lock_memory(db, memory_id) if apply else db.get(Memory, memory_id)
        if row is None:
            return "reconcile", "row_missing"
        try:
            state, reason = _inspect(db, row, apply, report)
        except NotFoundError:
            state, reason = "reconcile", "identifier_not_found"
        except SQLAlchemyError:
            raise
        except Exception as error:
            # Never include provider bodies, connection strings or memory text.
            state, reason = "failed", type(error).__name__
        if state == "reload":
            continue
        if (apply and state in ("failed", "awaiting_indexing", "reconcile")
                and row.sync_status != SYNC_SYNCED and memories._retrievable(row)):
            checkpoint = row.extra_metadata.get(CHECKPOINT, {})
            if reason != "invalid_checkpoint" and isinstance(checkpoint, dict) and checkpoint.get("state") != state:
                _save_progress(db, row, state, source=checkpoint.get("source_id"))
        return state, reason


def run_migration(factory, *, apply=False, after_id=0, limit=25, through_id=None):
    if not 1 <= limit <= 100 or after_id < 0:
        raise ValueError("Use a limit of 1 to 100 and a non-negative cursor.")
    counts = Counter()
    report = {"mode": "apply" if apply else "dry_run", "accepted": 0, "records": []}
    with factory() as db:
        if not apply and db.get_bind().dialect.name == "postgresql":
            db.execute(text("SET TRANSACTION READ ONLY"))
        total, highest = db.execute(select(func.count(Memory.id), func.max(Memory.id))).one()
        upper = through_id if through_id is not None else highest or 0
        report.update(total=total, through_id=upper)
        rows = db.execute(select(Memory.id, Memory.sync_status).where(
            Memory.id > after_id, Memory.id <= upper
        ).order_by(Memory.id).limit(limit + 1)).all()
        report["next_after_id"] = rows[limit - 1].id if len(rows) > limit else None
        for memory_id, sync_status in rows[:limit]:
            state, reason = _process(db, memory_id, apply, report)
            if apply:
                db.rollback()  # Release unchanged rows without writing lock-only updates.
            counts[state] += 1
            report["records"].append(dict(id=memory_id, sync_status=sync_status, state=state, reason=reason))
    report["counts"] = {key: counts[key] for key in (
        "verified", "needs_migration", "reconcile", "awaiting_indexing", "failed",
        "deleted", "deletion_pending", "superseded",
    )}
    report["pending_or_failed_sync"] = sum(r["sync_status"] in (SYNC_PENDING, SYNC_FAILED) for r in report["records"])
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true", help="Read only (default)")
    mode.add_argument("--apply", action="store_true", help="Migrate one approved batch")
    parser.add_argument("--after-id", type=int, default=0)
    parser.add_argument("--through-id", type=int)
    parser.add_argument("--limit", type=int, default=25)
    args = parser.parse_args()
    try:
        result = run_migration(get_session_factory(), apply=args.apply, after_id=args.after_id,
                               through_id=args.through_id, limit=args.limit)
    except Exception as exc:
        parser.exit(1, f"Migration stopped ({type(exc).__name__}). Repeat the same batch to resume.\n")
    print(json.dumps(result, indent=2))
