#!/usr/bin/env python3
"""Create a TeamBrain database backup (Task 8).

Usage:
    python scripts/backup_db.py [--out backups/teambrain-20261216.db]
                                [--source path/to/teambrain_dev.db]

SQLite (development): online backup API copy + JSON sidecar with record
counts and Alembic version (no secrets in the sidecar). The backup file
itself contains application data (including password hashes) — store it
privately, never in a public/web-accessible directory.

PostgreSQL (when DATABASE_URL is a postgres URL): shells out to pg_dump
(custom format). See docs/reliability.md for restore/verification.
"""

import argparse
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1] / "backend"
sys.path.insert(0, str(BACKEND_DIR))

from app.services.backup_service import (  # noqa: E402
    backup_postgres,
    backup_sqlite,
    database_url_kind,
)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", default=None, help="Backup file path (default: backups/teambrain-<timestamp>.db)")
    parser.add_argument("--source", default=None, help="SQLite source path (default: DATABASE_URL sqlite file)")
    args = parser.parse_args()

    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    database_url = os.getenv("DATABASE_URL", "")
    # Fall back to the development SQLite file when DATABASE_URL is unset.
    if args.source:
        kind, src = "sqlite", args.source
    elif database_url.startswith("sqlite"):
        kind, src = "sqlite", database_url.split("sqlite:///", 1)[-1]
    elif database_url:
        kind, src = database_url_kind(database_url), database_url
    else:
        kind, src = "sqlite", str(BACKEND_DIR / "teambrain_dev.db")

    out = args.out or str(Path(__file__).resolve().parents[1] / "backups" / f"teambrain-{stamp}.db")
    if kind == "sqlite":
        meta = backup_sqlite(src, out)
    elif kind == "postgresql":
        meta = backup_postgres(src, out)
    else:
        print(f"Unsupported DATABASE_URL kind: {kind}", file=sys.stderr)
        return 2
    print(json.dumps(meta, indent=2))
    print(f"Backup written: {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
