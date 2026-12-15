from fastapi import APIRouter, HTTPException, Query
from fastapi.encoders import jsonable_encoder
from pydantic import BaseModel, Field
import os

from app.services.geniffy_service import (
    save_memory,
    get_context,
    search_memories,
    list_memories,
    get_memory,
    correct_memory,
    delete_memory,
)
from app.services.agent_service import get_agent_labels

router = APIRouter(prefix="/api/memories", tags=["Memories"])


class MemoryCreate(BaseModel):
    text: str = Field(min_length=1, max_length=2000000)
    title: str | None = None
    agent_id: str | None = None


class MemoryCorrect(BaseModel):
    text: str = Field(min_length=1, max_length=2000000)


def safe_error(error):
    message = str(error)
    key = os.getenv("GENIFFY_API_KEY", "")
    if key:
        message = message.replace(key, "[REDACTED]")
    return f"{type(error).__name__}: {message}"


def _get_agent_labels(agent_id: str | None) -> dict[str, str] | None:
    if not agent_id:
        return None
    return get_agent_labels(agent_id)


@router.post("/")
def create_memory(data: MemoryCreate):
    try:
        agent_labels = _get_agent_labels(data.agent_id)
        source = save_memory(data.text, data.title, agent_labels)
        return {
            "status": "saved",
            "source_id": source.get("source_id") if isinstance(source, dict) else getattr(source, "id", None),
            "message": "Memory successfully sent to Geniffy.",
            "agent_id": data.agent_id,
        }
    except Exception as error:
        print("GENIFFY SAVE ERROR:", safe_error(error))
        raise HTTPException(
            status_code=502,
            detail="Could not save memory to Geniffy. Check backend terminal."
        )


@router.get("/search")
def search(
    query: str = Query(min_length=1, max_length=2000),
    limit: int = Query(default=5, ge=1, le=50),
    agent_id: str | None = Query(default=None, description="Filter by agent ID"),
):
    try:
        agent_labels = _get_agent_labels(agent_id) if agent_id else None
        results = search_memories(query, limit, agent_labels)
        return {"results": jsonable_encoder(results), "agent_id": agent_id}
    except Exception as error:
        print("GENIFFY SEARCH ERROR:", safe_error(error))
        raise HTTPException(status_code=502, detail="Geniffy search failed.")


@router.get("/context")
def context(
    question: str = Query(min_length=1, max_length=2000),
    agent_id: str | None = Query(default=None, description="Requesting agent ID"),
):
    try:
        agent_labels = _get_agent_labels(agent_id) if agent_id else None
        result = get_context(question, agent_labels=agent_labels)
        return {"context": result, "agent_id": agent_id}
    except Exception as error:
        print("GENIFFY CONTEXT ERROR:", safe_error(error))
        raise HTTPException(status_code=502, detail="Geniffy context retrieval failed.")


@router.get("/")
def list_all(
    kind: str | None = Query(default=None, pattern="^(all|people|plan|pref|detail)$"),
    limit: int = Query(default=50, ge=1, le=100),
    cursor: int = Query(default=0, ge=0),
    agent_id: str | None = Query(default=None, description="Filter by agent ID"),
):
    try:
        agent_labels = _get_agent_labels(agent_id) if agent_id else None
        page = list_memories(kind=kind, limit=limit, cursor=cursor, agent_labels=agent_labels)
        return {
            "memories": jsonable_encoder(page.memories),
            "counts": page.counts,
            "total": page.total,
            "next_cursor": page.next,
            "agent_id": agent_id,
        }
    except Exception as error:
        print("GENIFFY LIST ERROR:", safe_error(error))
        raise HTTPException(status_code=502, detail="Geniffy list failed.")


@router.get("/{memory_id}")
def get_one(memory_id: int):
    try:
        detail = get_memory(memory_id)
        return jsonable_encoder(detail)
    except Exception as error:
        error_str = str(error)
        if "not found" in error_str.lower() or "404" in error_str:
            raise HTTPException(status_code=404, detail="Memory not found.")
        print("GENIFFY GET ERROR:", safe_error(error))
        raise HTTPException(status_code=502, detail="Geniffy get failed.")