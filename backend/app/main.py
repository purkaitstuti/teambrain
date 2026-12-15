from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.db.database import check_database
from app.routes.admin import router as admin_router
from app.routes.agent_integration import router as agent_integration_router
from app.routes.agent_tasks import router as agent_tasks_router
from app.routes.human_auth import router as human_auth_router
from app.routes.memory_intelligence import router as memory_intelligence_router
from app.routes.geniffy import router as geniffy_router
from app.routes.agents import router as agents_router
from app.routes.workspaces import router as workspaces_router
from app.routes.workspace_tasks import router as workspace_tasks_router
from app.routes.discussions import router as discussions_router
from app.routes.notifications import router as notifications_router
from app.security import admin_configured, auth_mode, unauthenticated_dev_enabled

if unauthenticated_dev_enabled():
    print(
        "WARNING: TEAMBRAIN_ALLOW_UNAUTHENTICATED_DEV=1 - authentication is "
        "DISABLED for requests without credentials. Local development only; "
        "never enable this in production."
    )

app = FastAPI(
    title="TeamBrain API",
    description="Shared memory for AI coding agents",
    version="1.0.0"
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(geniffy_router)
app.include_router(agents_router)
app.include_router(agent_integration_router)
app.include_router(agent_tasks_router)
app.include_router(memory_intelligence_router)
app.include_router(admin_router)
app.include_router(human_auth_router)
app.include_router(workspaces_router)
app.include_router(workspace_tasks_router)
app.include_router(discussions_router)
app.include_router(notifications_router)


@app.get("/")
def home():
    return {
        "project": "TeamBrain",
        "status": "running",
        "message": "Welcome to TeamBrain API"
    }


@app.get("/health")
def health():
    return {
        "status": "healthy",
        "database": check_database(),
        "auth_mode": auth_mode(),
        "admin_configured": admin_configured(),
    }