from pydantic import BaseModel, Field


class MemoryCreate(BaseModel):
    text: str = Field(min_length=1, max_length=2000000)
    title: str | None = None
    agent_id: str | None = None
    workspace_id: int | None = None


class MemoryCorrect(BaseModel):
    text: str = Field(min_length=1, max_length=2000000)
    agent_id: str | None = None
