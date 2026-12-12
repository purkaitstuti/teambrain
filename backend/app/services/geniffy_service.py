from pathlib import Path
import os

from dotenv import load_dotenv
from geniffy import Geniffy

ROOT_DIR = Path(__file__).resolve().parents[3]
load_dotenv(ROOT_DIR / ".env")

if not os.getenv("GENIFFY_API_KEY"):
    raise RuntimeError("GENIFFY_API_KEY is missing.")

client = Geniffy()
memory = client.space("teambrain_project")


def save_memory(text: str, title: str | None = None):
    source = memory.memories.add(text, title=title)
    memory.sources.wait(source.id)
    return {
        "source_id": source.id,
        "status": "learned"
    }


def get_context(question: str, limit: int = 12):
    return memory.context(question, limit=limit)


def search_memories(query: str, limit: int = 5):
    return memory.search(query, limit=limit)
