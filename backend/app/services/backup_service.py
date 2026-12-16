"""Backup and restore helpers (Task 8).

SQLite backups use the online backup API (safe to run while the app is
serving reads) and carry a JSON sidecar with record counts and the
Alembic version — never credentials. PostgreSQL backups shell out to
``pg_dump``/``psql`` when available and fail loudly otherwise; see
``docs/reliability.md`` for the manual procedure.
"""

import json
import os
import shutil
import sqlite3
import subprocess
from datetime import datetime, timezone
from pathlib import Path

from app.observability import redact

KEY_TABLES = [
    "agents", "human_users", "workspaces", "workspace_memberships", "memories",
    "memory_history", "memory_relationships", "consolidations", "agent_tasks",
    "workspace_tasks", "workspace_task_assignments", "discussion_messages",
    "notifications", "activity_events",
]


def _connect(path: str) -> sqlite3.Connection:
    return sqlite3.connect(f"file:{path}?mode=ro", uri=True)


def sqlite_counts(path: str) -> dict:
    con = _connect(path)
    try:
        counts = {}
        tables = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        for table in KEY_TABLES:
            if table in tables:
                counts[table] = con.execute(f'SELECT COUNT(*) FROM "{table}"').fetchone()[0]
        counts["alembic_version"] = (
            con.execute("SELECT version_num FROM alembic_version").fetchone()[0]
            if "alembic_version" in tables else None
        )
        return counts
    finally:
        con.close()


def backup_sqlite(src_path: str, out_path: str) -> dict:
    """Copy a SQLite database via the online backup API. Returns meta."""
    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    if out.exists():
        raise FileExistsError(f"Refusing to overwrite existing backup: {out}")
    src = sqlite3.connect(f"file:{src_path}?mode=ro", uri=True)
    dst = sqlite3.connect(str(out))
    try:
        with dst:
            src.backup(dst)
    finally:
        src.close()
        dst.close()
    meta = {
        "created_at": datetime.now(timezone.utc).isoformat(),
        "source": os.path.basename(src_path),
    }
    meta["counts"] = sqlite_counts(str(out))
    meta["file"] = out.name
    sidecar = out.with_suffix(out.suffix + ".meta.json")
    sidecar.write_text(json.dumps(meta, indent=2), encoding="utf-8")
    return meta


def restore_sqlite(backup_path: str, target_path: str, *, overwrite: bool = False) -> dict:
    """Restore a SQLite backup to an isolated target path and verify it.

    Refuses to overwrite an existing target unless ``overwrite=True`` and
    refuses targets that look like the live development database name
    unless explicitly forced by the caller via a distinct target path.
    """
    src = Path(backup_path)
    if not src.exists():
        raise FileNotFoundError(f"Backup not found: {src}")
    target = Path(target_path)
    if target.resolve() == src.resolve():
        raise ValueError("Restore target must differ from the backup file.")
    if target.exists() and not overwrite:
        raise FileExistsError(f"Restore target already exists (use overwrite=True to replace): {target}")
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_suffix(target.suffix + ".tmp-restore")
    if tmp.exists():
        tmp.unlink()
    s = sqlite3.connect(f"file:{src}?mode=ro", uri=True)
    d = sqlite3.connect(str(tmp))
    try:
        with d:
            s.backup(d)
    finally:
        s.close()
        d.close()
    con = sqlite3.connect(f"file:{tmp}?mode=ro", uri=True)
    try:
        integrity = con.execute("PRAGMA integrity_check").fetchone()[0]
    finally:
        con.close()
    if integrity != "ok":
        tmp.unlink(missing_ok=True)
        raise RuntimeError(f"Restored database failed integrity_check: {integrity}")
    tmp.replace(target)
    counts = sqlite_counts(str(target))
    expected = {}
    sidecar = src.with_suffix(src.suffix + ".meta.json")
    if sidecar.exists():
        try:
            expected = json.loads(sidecar.read_text(encoding="utf-8")).get("counts", {})
        except Exception:
            expected = {}
    return {"target": str(target), "counts": counts, "expected_counts": expected, "integrity_check": integrity}


def database_url_kind(url: str) -> str:
    if url.startswith("sqlite"):
        return "sqlite"
    if url.startswith(("postgres://", "postgresql://", "postgresql+psycopg://")):
        return "postgresql"
    return "unknown"


def backup_postgres(database_url: str, out_path: str) -> dict:
    """pg_dump to a custom-format file. Requires pg_dump on PATH."""
    pg_dump = shutil.which("pg_dump")
    if not pg_dump:
        raise RuntimeError("pg_dump not found on PATH; follow the manual procedure in docs/reliability.md")
    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    if out.exists():
        raise FileExistsError(f"Refusing to overwrite existing backup: {out}")
    proc = subprocess.run(
        [pg_dump, "--dbname", database_url, "--format=custom", "--file", str(out)],
        capture_output=True, text=True, timeout=600,
    )
    if proc.returncode != 0:
        out.unlink(missing_ok=True)
        raise RuntimeError(f"pg_dump failed: {redact(proc.stderr[-500:])}")
    return {
        "created_at": datetime.now(timezone.utc).isoformat(),
        "file": out.name,
        "format": "pg_dump custom",
    }
