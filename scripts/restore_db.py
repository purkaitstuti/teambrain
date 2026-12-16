#!/usr/bin/env python3
"""Restore a TeamBrain backup into an isolated target database (Task 8).

Usage:
    python scripts/restore_db.py --backup backups/teambrain-....db \
        --target /path/to/isolated_restore.db

Safety rules:
- The target must be a NEW path (or --overwrite an existing disposable
  file). It refuses to restore over the backup itself or over the live
  development database path.
- After copying, SQLite integrity_check runs and record counts are
  compared with the backup sidecar; mismatches are reported loudly.
- PostgreSQL targets require psql/pg_restore on PATH; see
  docs/reliability.md for the manual procedure. Never point this at a
  production database during testing.
"""

import argparse
import json
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1] / "backend"
sys.path.insert(0, str(BACKEND_DIR))

from app.services.backup_service import restore_sqlite  # noqa: E402

DEV_DB = (BACKEND_DIR / "teambrain_dev.db").resolve()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--backup", required=True, help="Backup .db file (with .meta.json sidecar)")
    parser.add_argument("--target", required=True, help="Isolated restore target path (must not be the live dev DB)")
    parser.add_argument("--overwrite", action="store_true", help="Allow replacing an existing disposable target file")
    args = parser.parse_args()

    target = Path(args.target).resolve()
    if target == DEV_DB:
        print("Refusing to restore over the live development database. Choose an isolated target path.", file=sys.stderr)
        return 2
    result = restore_sqlite(args.backup, str(target), overwrite=args.overwrite)
    print(json.dumps(result, indent=2))
    expected, actual = result.get("expected_counts") or {}, result.get("counts") or {}
    mismatches = {k: (expected.get(k), actual.get(k)) for k in expected if expected.get(k) != actual.get(k)}
    if mismatches:
        print(f"WARNING count mismatches (expected vs restored): {mismatches}", file=sys.stderr)
        return 1
    print("Restore verified: integrity ok, record counts match backup sidecar.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
