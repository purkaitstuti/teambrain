from pathlib import Path
import os

from dotenv import load_dotenv
from geniffy import Geniffy

ROOT_DIR = Path(__file__).resolve().parents[3]

_memory_space = None


def _get_memory_space():
    global _memory_space
    if _memory_space is None:
        load_dotenv(ROOT_DIR / ".env")
        if not os.getenv("GENIFFY_API_KEY"):
            raise RuntimeError("GENIFFY_API_KEY is missing.")
        client = Geniffy()
        _memory_space = client.space("teambrain_project")
    return _memory_space


import uuid


def submit_source(text, title, agent_labels, external_id):
    return _get_memory_space().memories.add(text, title=title, labels=agent_labels, external_id=external_id)


def save_memory(text: str, title: str | None = None, agent_labels: dict[str, str] | None = None, external_id: str | None = None):
    if external_id is None:
        external_id = str(uuid.uuid4())
    source = submit_source(text, title, agent_labels, external_id)
    receipt = _get_memory_space().sources.wait(source.id)
    return {
        "source_id": source.id,
        "status": receipt.status,
        "external_id": external_id,
    }


def get_context(question: str, limit: int = 12, agent_labels: dict[str, str] | None = None):
    return _get_memory_space().context(question, limit=limit, labels=agent_labels)


def search_memories(query: str, limit: int = 5, agent_labels: dict[str, str] | None = None):
    return _get_memory_space().search(query, limit=limit, labels=agent_labels)


def list_memories(kind: str | None = None, limit: int = 50, cursor: int = 0, agent_labels: dict[str, str] | None = None):
    """List memories with pagination. Returns a MemoryPage object."""
    return _get_memory_space().memories.list(kind=kind, limit=limit, cursor=cursor, labels=agent_labels)


def get_memory(memory_id: int):
    """Get a single memory by ID with its history."""
    return _get_memory_space().memories.get(memory_id)


def get_source_by_external_id(external_id: str):
    return _get_memory_space().sources.get(external_id=external_id)


def get_source(source_id: str):
    return _get_memory_space().sources.get(source_id)


def get_source_text(source_id: str):
    return _get_memory_space().sources.text(source_id)


def delete_source(source_id: str):
    """Remove this source and the facts learned exclusively from it."""
    _get_memory_space().sources.delete(source_id)


def correct_memory(memory_id: int, text: str):
    """Correct a memory: marks the old one as wrong and adds a new corrected version."""
    return _get_memory_space().memories.correct(memory_id, text)


def delete_memory(memory_id: int):
    """Permanently delete a memory."""
    _get_memory_space().memories.delete(memory_id)
    return {"status": "deleted", "memory_id": memory_id}
