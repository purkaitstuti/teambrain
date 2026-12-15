from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.db.database import get_db
from app.schemas import MemoryCorrect, MemoryCreate
from app.services import memory_service
from app.services.memory_service import GeniffySyncError, MemoryNotFoundError

router = APIRouter(prefix="/api/memories", tags=["Memories"])


@router.post("/")
def create_memory(data: MemoryCreate, db: Session = Depends(get_db)):
    try:
        memory = memory_service.create_memory(db, data.text, data.title, data.agent_id)
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error
    synced = memory["sync_status"] == "synced"
    return {
        "status": "saved" if synced else "sync_failed",
        "id": memory["id"],
        "db_id": memory["db_id"],
        "source_id": memory["geniffy_source_id"],
        "sync_status": memory["sync_status"],
        "sync_error": memory["sync_error"],
        "message": (
            "Memory successfully sent to Geniffy."
            if synced
            else "Memory stored locally; Geniffy synchronization failed and can be retried."
        ),
        "agent_id": data.agent_id,
        "memory": memory,
    }


@router.get("/search")
def search(
    query: str = Query(min_length=1, max_length=2000),
    limit: int = Query(default=5, ge=1, le=50),
    agent_id: str | None = Query(default=None, description="Filter by agent ID"),
    db: Session = Depends(get_db),
):
    try:
        results = memory_service.search_memories(db, query, limit, agent_id)
        return {"results": results, "agent_id": agent_id}
    except Exception as error:
        print("GENIFFY SEARCH ERROR:", type(error).__name__)
        raise HTTPException(status_code=502, detail="Geniffy search failed.") from error


@router.get("/context")
def context(
    question: str = Query(min_length=1, max_length=2000),
    agent_id: str | None = Query(default=None, description="Requesting agent ID"),
    db: Session = Depends(get_db),
):
    try:
        result = memory_service.get_context(db, question, agent_id)
        return {"context": result, "agent_id": agent_id}
    except Exception as error:
        print("GENIFFY CONTEXT ERROR:", type(error).__name__)
        raise HTTPException(status_code=502, detail="Geniffy context retrieval failed.") from error


@router.get("/")
def list_all(
    kind: str | None = Query(default=None, pattern="^(all|people|plan|pref|detail)$"),
    limit: int = Query(default=50, ge=1, le=100),
    cursor: int = Query(default=0, ge=0),
    agent_id: str | None = Query(default=None, description="Filter by agent ID"),
    sync_status: str | None = Query(
        default=None, pattern="^(pending|synced|failed)$", description="Filter by sync status"
    ),
    db: Session = Depends(get_db),
):
    return memory_service.list_memories(
        db, kind=kind, limit=limit, cursor=cursor, agent_id=agent_id, sync_status=sync_status
    )


@router.get("/{memory_id}")
def get_one(memory_id: int, db: Session = Depends(get_db)):
    try:
        return memory_service.get_memory_detail(db, memory_id)
    except MemoryNotFoundError as error:
        raise HTTPException(status_code=404, detail="Memory not found.") from error
    except GeniffySyncError as error:
        raise HTTPException(status_code=502, detail="Geniffy get failed.") from error


@router.patch("/{memory_id}")
def correct(memory_id: int, data: MemoryCorrect, db: Session = Depends(get_db)):
    try:
        return memory_service.correct_memory(db, memory_id, data.text, data.agent_id)
    except MemoryNotFoundError as error:
        raise HTTPException(status_code=404, detail="Memory not found.") from error
    except GeniffySyncError as error:
        raise HTTPException(status_code=502, detail="Geniffy correction failed.") from error


@router.delete("/{memory_id}")
def delete(memory_id: int, db: Session = Depends(get_db)):
    try:
        return memory_service.delete_memory(db, memory_id)
    except MemoryNotFoundError as error:
        raise HTTPException(status_code=404, detail="Memory not found.") from error
    except GeniffySyncError as error:
        raise HTTPException(status_code=502, detail=str(error)) from error


@router.post("/{memory_id}/retry-sync")
def retry_sync(memory_id: int, db: Session = Depends(get_db)):
    try:
        memory = memory_service.retry_sync(db, memory_id)
        return {
            "status": "saved" if memory["sync_status"] == "synced" else "sync_failed",
            "memory": memory,
            "sync_status": memory["sync_status"],
            "sync_error": memory["sync_error"],
        }
    except MemoryNotFoundError as error:
        raise HTTPException(status_code=404, detail="Memory not found.") from error
    except GeniffySyncError as error:
        raise HTTPException(status_code=502, detail="Geniffy synchronization failed.") from error
