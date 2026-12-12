from fastapi import APIRouter, HTTPException, Query
from fastapi.encoders import jsonable_encoder
from pydantic import BaseModel, Field
import os

from app.services.geniffy_service import (
    save_memory,
    get_context,
    search_memories,
)

router = APIRouter(prefix="/api/memories", tags=["Memories"])


class MemoryCreate(BaseModel):
    text: str = Field(min_length=1, max_length=2000000)
    title: str | None = None


def safe_error(error):
    message = str(error)
    key = os.getenv("GENIFFY_API_KEY", "")
    if key:
        message = message.replace(key, "[REDACTED]")
    return f"{type(error).__name__}: {message}"


@router.post("/")
def create_memory(data: MemoryCreate):
    try:
        source = save_memory(data.text, data.title)
        return {
            "status": "saved",
            "source_id": source.get("source_id") if isinstance(source, dict) else getattr(source, "id", None),
            "message": "Memory successfully sent to Geniffy."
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
    limit: int = Query(default=5, ge=1, le=50)
):
    try:
        results = search_memories(query, limit)
        return {"results": jsonable_encoder(results)}
    except Exception as error:
        print("GENIFFY SEARCH ERROR:", safe_error(error))
        raise HTTPException(status_code=502, detail="Geniffy search failed.")


@router.get("/context")
def context(
    question: str = Query(min_length=1, max_length=2000)
):
    try:
        result = get_context(question)
        return {"context": result}
    except Exception as error:
        print("GENIFFY CONTEXT ERROR:", safe_error(error))
        raise HTTPException(status_code=502, detail="Geniffy context retrieval failed.")


