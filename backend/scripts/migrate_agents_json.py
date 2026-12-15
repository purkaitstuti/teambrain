import argparse
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.db.database import get_session_factory
from app.models.agent import Agent
from app.repositories import agent_repository

AGENT_ID_PATTERN = re.compile(r"^[a-zA-Z0-9_-]+$")
VALID_TYPES = {"ai", "human", "other"}
DEFAULT_FILE = Path(__file__).resolve().parents[1] / "app" / "services" / "data" / "agents.json"


def _to_datetime(value) -> datetime | None:
    if value is None:
        return None
    if isinstance(value, (int, float)):
        return datetime.fromtimestamp(value, tz=timezone.utc)
    if isinstance(value, str):
        try:
            parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            return None
        return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)
    return None


def run_migration(session_factory, agents_file: Path) -> dict:
    summary = {"imported": 0, "skipped_duplicates": 0, "rejected": [], "total_records": 0}
    if not agents_file.exists():
        summary["rejected"].append({"agent_id": None, "reason": f"File not found: {agents_file}"})
        return summary

    data = json.loads(agents_file.read_text(encoding="utf-8"))
    if isinstance(data, dict):
        records = data.get("agents", data)
        if isinstance(records, dict):
            records = list(records.values())
    else:
        records = data
    if not isinstance(records, list):
        summary["rejected"].append({"agent_id": None, "reason": "Unexpected agents.json structure"})
        return summary

    summary["total_records"] = len(records)
    db = session_factory()
    try:
        for record in records:
            if not isinstance(record, dict):
                summary["rejected"].append({"agent_id": None, "reason": "Record is not an object"})
                continue
            agent_id = record.get("agent_id")
            name = record.get("name")
            agent_type = record.get("type", "ai")
            if not agent_id or not isinstance(agent_id, str) or not AGENT_ID_PATTERN.match(agent_id):
                summary["rejected"].append({"agent_id": agent_id, "reason": "Invalid agent_id"})
                continue
            if not name or not isinstance(name, str):
                summary["rejected"].append({"agent_id": agent_id, "reason": "Missing name"})
                continue
            if agent_type not in VALID_TYPES:
                summary["rejected"].append({"agent_id": agent_id, "reason": f"Invalid type: {agent_type!r}"})
                continue
            if agent_repository.get_by_agent_id(db, agent_id) is not None:
                summary["skipped_duplicates"] += 1
                continue
            created_at = _to_datetime(record.get("created_at")) or datetime.now(timezone.utc)
            updated_at = _to_datetime(record.get("updated_at")) or created_at
            agent = Agent(
                agent_id=agent_id,
                name=name,
                type=agent_type,
                description=record.get("description") or "",
                active=bool(record.get("active", True)),
                created_at=created_at,
                updated_at=updated_at,
            )
            db.add(agent)
            try:
                db.commit()
                summary["imported"] += 1
            except Exception as error:
                db.rollback()
                summary["rejected"].append(
                    {"agent_id": agent_id, "reason": f"Database error: {type(error).__name__}"}
                )
    finally:
        db.close()
    return summary


def main() -> None:
    parser = argparse.ArgumentParser(description="Import legacy agents.json data into the database (idempotent).")
    parser.add_argument("--file", type=Path, default=DEFAULT_FILE)
    args = parser.parse_args()
    summary = run_migration(get_session_factory(), args.file)
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
