"""Automatic knowledge capture from explicit agent reports.

This service turns structured findings supplied through the task
lifecycle API (progress checkpoints, completion/failure/cancellation
reports) into shared memories via the existing ``memory_service`` -
including its Task 3 duplicate detection and honest sync reporting.

Policies enforced here, before anything is persisted:

- Capture can be disabled per task or per request (``skipped``).
- Entries that look like secrets are never persisted and never echoed
  back (``skipped`` / ``secret_filtered``). Detection is heuristic
  regexes for well-known credential shapes; it cannot catch every
  possible secret - agents must still avoid submitting credentials.
- Empty or meaningless entries (no substantive tokens) are skipped.
- Duplicates (per Task 3 token metrics) are reported with the original
  record and its author attribution; nothing is copied or overwritten.
- Geniffy sync failures keep the locally persisted memory and are
  reported as ``failed`` with the memory id, so the existing retry-sync
  mechanism can repair them later.
"""

from __future__ import annotations

import re

from sqlalchemy.orm import Session

from app.services import memory_service

ALLOWED_KINDS = {"people", "plan", "pref", "detail"}

_SECRET_PATTERNS = [
    # Private key blocks
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
    # TeamBrain agent keys
    re.compile(r"tb_agent_[A-Za-z0-9_\-]+"),
    # Provider token shapes
    re.compile(r"\bAKIA[0-9A-Z]{16}\b"),  # AWS access key id
    re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}\b"),  # GitHub classic tokens
    re.compile(r"\bgithub_pat_[A-Za-z0-9_]{20,}\b"),
    re.compile(r"\bxox[baprs]-[A-Za-z0-9\-]{10,}\b"),  # Slack tokens
    re.compile(r"\bsk-[A-Za-z0-9_\-]{16,}\b"),  # OpenAI-style keys
    # JWTs
    re.compile(r"\beyJ[A-Za-z0-9_\-]+\.[A-Za-z0-9_\-]+\.[A-Za-z0-9_\-]+\b"),
    # Bearer tokens
    re.compile(r"\bBearer\s+[A-Za-z0-9_\-\.=]{10,}", re.IGNORECASE),
    # key = value credential assignments (api_key, password, secret, token...)
    re.compile(
        r"\b(?:api[_-]?key|access[_-]?token|auth[_-]?token|password|passwd|secret|private[_-]?key)\b"
        r"\s*[:=]\s*\S+",
        re.IGNORECASE,
    ),
    # Connection strings with embedded passwords
    re.compile(r"\b[a-z][a-z0-9+.-]*://[^/\s:]+:[^/\s@]+@", re.IGNORECASE),
]


def contains_secret(text: str | None) -> bool:
    if not text:
        return False
    return any(pattern.search(text) for pattern in _SECRET_PATTERNS)


_TOKEN_RE = re.compile(r"[a-z0-9]+")
_STOPWORDS = {
    "a", "an", "and", "are", "as", "at", "be", "done", "ok", "okay", "the",
    "to", "wip", "working", "progress", "in", "on", "it", "this", "that",
}


def is_meaningful(content: str | None) -> bool:
    """True when the entry carries substantive information worth keeping
    as permanent shared knowledge (not just a status chirp like 'done')."""
    if not content or not content.strip():
        return False
    tokens = set(_TOKEN_RE.findall(content.lower())) - _STOPWORDS
    return len(tokens) >= 3


def normalize_entry(raw, default_category: str | None = None) -> dict | None:
    """Accept a plain string or a structured entry dict; return a uniform
    dict or None when there is no usable content text."""
    if raw is None:
        return None
    if isinstance(raw, str):
        return {
            "content": raw,
            "title": None,
            "category": default_category,
            "metadata": {},
            "allow_duplicate": False,
        }
    if isinstance(raw, dict):
        content = raw.get("content") or raw.get("text")
        if content is None:
            return None
        category = raw.get("category") or default_category
        return {
            "content": str(content),
            "title": raw.get("title"),
            "category": category.strip().lower() if isinstance(category, str) and category.strip() else category,
            "metadata": dict(raw.get("metadata") or {}),
            "allow_duplicate": bool(raw.get("allow_duplicate", False)),
        }
    return None


def _result(status: str, entry: dict, **extra) -> dict:
    result = {"status": status, "category": entry.get("category")}
    if entry.get("title"):
        result["title"] = entry["title"]
    result.update(extra)
    return result


def capture_entries(
    db: Session,
    agent_id: str,
    task,
    raw_entries: list,
    *,
    source: str,
    capture_enabled: bool | None = None,
    default_category: str | None = None,
) -> list[dict]:
    """Process explicit findings into shared memories.

    ``raw_entries`` items are strings or ``{content, title, category,
    metadata, allow_duplicate}`` dicts. Returns one honest result per
    supplied entry: ``saved | related | duplicate | skipped | failed``.
    Secret-tainted entries are reported without echoing their content.
    """
    effective_capture = task.capture_enabled if capture_enabled is None else capture_enabled
    results: list[dict] = []

    for raw in raw_entries:
        entry = normalize_entry(raw, default_category)
        if entry is None:
            results.append({"status": "skipped", "category": default_category, "reason": "empty_or_meaningless"})
            continue
        content = entry["content"]
        title = entry["title"]

        if not effective_capture:
            results.append(_result("skipped", entry, reason="capture_disabled"))
            continue
        if contains_secret(content) or contains_secret(title or ""):
            # Never persist, never echo the secret-bearing text back.
            results.append({"status": "skipped", "category": entry.get("category"), "reason": "secret_filtered"})
            continue
        if not is_meaningful(content):
            results.append(_result("skipped", entry, reason="empty_or_meaningless"))
            continue

        duplicate_outcome = "skipped"
        similarity = None
        related = []
        if not entry["allow_duplicate"]:
            try:
                check = memory_service.check_duplicate(db, content, title, agent_id)
            except ValueError:
                raise
            except Exception as error:  # check unavailable: still save, honestly
                print("CAPTURE DUPLICATE CHECK UNAVAILABLE:", type(error).__name__)
                duplicate_outcome = "unavailable"
                check = {"outcome": "unavailable"}
            else:
                duplicate_outcome = check["outcome"]
                similarity = check.get("metrics") or None
                related = check.get("related") or []
            if check["outcome"] == "duplicate":
                existing = check["existing"]
                results.append(
                    _result(
                        "duplicate",
                        entry,
                        reason="duplicate",
                        existing_memory_id=existing.get("db_id") or existing.get("id"),
                        existing_agent_id=existing.get("agent_id"),
                        existing_agent_name=existing.get("agent_name"),
                        similarity=similarity,
                        duplicate_check="duplicate",
                    )
                )
                continue

        category = entry.get("category")
        kind = category if category in ALLOWED_KINDS else None
        metadata = dict(entry["metadata"])
        if category:
            metadata.setdefault("category", category)
        metadata.setdefault("task_ref", task.task_ref)
        metadata.setdefault("task_title", task.title)
        metadata.setdefault("capture_source", source)
        try:
            memory = memory_service.create_memory(
                db, content, title, agent_id, kind=kind, metadata=metadata
            )
        except ValueError:
            raise
        except Exception as error:
            print("CAPTURE STORAGE ERROR:", type(error).__name__)
            results.append(_result("failed", entry, reason="storage_error"))
            continue

        # Task 6: best-effort relationship intelligence. Optional
        # processing must never block or roll back captured knowledge.
        try:
            from app.services import relationship_service

            analysis = relationship_service.analyze_memory_best_effort(
                db, memory["id"], agent_id
            )
            entry_relationships = analysis.get("created") or []
        except Exception as error:
            print("CAPTURE INTELLIGENCE SKIPPED:", type(error).__name__)
            entry_relationships = []

        if memory["sync_status"] != "synced":
            results.append(
                _result(
                    "failed",
                    entry,
                    reason="sync_failed_locally_persisted",
                    memory_id=memory["id"],
                    db_id=memory["db_id"],
                    sync_status=memory["sync_status"],
                    duplicate_check=duplicate_outcome,
                )
            )
        elif duplicate_outcome == "related":
            results.append(
                _result(
                    "related",
                    entry,
                    memory_id=memory["id"],
                    db_id=memory["db_id"],
                    source_id=memory["geniffy_source_id"],
                    sync_status=memory["sync_status"],
                    duplicate_check="related",
                    similarity=similarity,
                    related_memories=[
                        {
                            "db_id": m.get("db_id"),
                            "agent_id": m.get("agent_id"),
                            "agent_name": m.get("agent_name"),
                            "title": m.get("title"),
                        }
                        for m in related
                    ],
                )
            )
        else:
            results.append(
                _result(
                    "saved",
                    entry,
                    memory_id=memory["id"],
                    db_id=memory["db_id"],
                    source_id=memory["geniffy_source_id"],
                    sync_status=memory["sync_status"],
                    duplicate_check=duplicate_outcome,
                )
            )
    return results


def apply_results_to_counters(task, results: list[dict]) -> None:
    for result in results:
        status = result.get("status")
        if status in ("saved", "related"):
            task.captured_count += 1
        elif status == "duplicate":
            task.duplicate_count += 1
        elif status == "failed":
            task.failed_count += 1
        elif status == "skipped":
            task.skipped_count += 1


__all__ = [
    "ALLOWED_KINDS",
    "apply_results_to_counters",
    "capture_entries",
    "contains_secret",
    "is_meaningful",
    "normalize_entry",
]
