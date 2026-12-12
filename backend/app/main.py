from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.routes.geniffy import router as geniffy_router

app = FastAPI(
    title="TeamBrain API",
    description="Shared memory for AI coding agents",
    version="1.0.0"
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(geniffy_router)


@app.get("/")
def home():
    return {
        "project": "TeamBrain",
        "status": "running",
        "message": "Welcome to TeamBrain API"
    }


@app.get("/health")
def health():
    return {"status": "healthy"}
