import asyncio
import os
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from app.db.database import check_database, get_db
from app.observability import get_correlation_id, log_event, new_correlation_id, set_correlation_id, setup_logging
from app.routes.collaboration import router as collaboration_router
from app.routes.admin import router as admin_router
from app.routes.agent_integration import router as agent_integration_router
from app.routes.agent_tasks import router as agent_tasks_router
from app.routes.human_auth import router as human_auth_router
from app.routes.memory_intelligence import router as memory_intelligence_router
from app.routes.geniffy import router as geniffy_router
from app.routes.agents import router as agents_router
from app.routes.reliability import router as reliability_router
from app.routes.workspaces import router as workspaces_router
from app.routes.workspace_tasks import router as workspace_tasks_router
from app.routes.discussions import router as discussions_router
from app.routes.notifications import router as notifications_router
from app.routes.orchestration import router as orchestration_router
from app.mcp_server import router as mcp_router
from app.mcp_oauth import router as mcp_oauth_router
from app.security import Principal, admin_configured, auth_mode, require_admin, unauthenticated_dev_enabled
from app.services.workspace_service import WorkspaceNotFoundError, WorkspacePermissionError

setup_logging()

if unauthenticated_dev_enabled():
    print(
        "WARNING: TEAMBRAIN_ALLOW_UNAUTHENTICATED_DEV=1 - authentication is "
        "DISABLED for requests without credentials. Local development only; "
        "never enable this in production."
    )

class CorrelationIdMiddleware:
    """Pure-ASGI middleware assigning a correlation ID per request.

    Honors inbound ``X-Correlation-ID``/``X-Request-ID``, always echoes
    ``X-Correlation-ID`` on the response, and stores the ID in a
    contextvar so service-layer logs can be traced to the request.
    """

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope.get("type") != "http":
            await self.app(scope, receive, send)
            return
        headers = {k.decode().lower(): v.decode() for k, v in scope.get("headers", [])}
        cid = headers.get("x-correlation-id") or headers.get("x-request-id") or new_correlation_id()
        set_correlation_id(cid)

        async def sender(message):
            if message.get("type") == "http.response.start":
                hdrs = [(k, v) for k, v in message.get("headers", []) if k.lower() != b"x-correlation-id"]
                hdrs.append((b"x-correlation-id", cid.encode()))
                message["headers"] = hdrs
            await send(message)

        await self.app(scope, receive, sender)


@asynccontextmanager
async def lifespan(app: FastAPI):
    worker_task = None
    if os.getenv("TEAMBRAIN_DISABLE_JOB_WORKER", "") != "1":
        from app.services.job_service import run_worker_loop

        worker_task = asyncio.create_task(run_worker_loop())
    try:
        yield
    finally:
        if worker_task is not None:
            worker_task.cancel()
            try:
                await worker_task
            except asyncio.CancelledError:
                pass
    log_event("app.shutdown")


app = FastAPI(
    title="TeamBrain API",
    description="Shared memory for AI coding agents",
    version="1.0.0",
    lifespan=lifespan,
)


@app.exception_handler(WorkspaceNotFoundError)
async def workspace_not_found_handler(request, exc: WorkspaceNotFoundError):
    return JSONResponse(status_code=404, content={"detail": str(exc)})


@app.exception_handler(WorkspacePermissionError)
async def workspace_permission_handler(request, exc: WorkspacePermissionError):
    return JSONResponse(status_code=403, content={"detail": str(exc)})

def _allowed_origins() -> list[str]:
    origins = [
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "https://teambrain-alpha.vercel.app",
    ]
    frontend_url = os.getenv("FRONTEND_URL", "").strip().rstrip("/")
    if frontend_url and frontend_url not in origins:
        origins.append(frontend_url)
    extra = os.getenv("CORS_ORIGINS", "")
    for item in extra.split(","):
        origin = item.strip().rstrip("/")
        if origin and origin not in origins:
            origins.append(origin)
    return origins


app.add_middleware(CorrelationIdMiddleware)
app.add_middleware(
    CORSMiddleware,
    allow_origins=_allowed_origins(),
    allow_origin_regex=os.getenv("CORS_ORIGIN_REGEX", "").strip() or None,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(geniffy_router)
app.include_router(agents_router)
app.include_router(agent_integration_router)
app.include_router(agent_tasks_router)
app.include_router(memory_intelligence_router)
app.include_router(collaboration_router)
app.include_router(admin_router)
app.include_router(human_auth_router)
app.include_router(workspaces_router)
app.include_router(workspace_tasks_router)
app.include_router(discussions_router)
app.include_router(notifications_router)
app.include_router(orchestration_router)
app.include_router(reliability_router)
app.include_router(mcp_router)
app.include_router(mcp_oauth_router)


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


@app.get("/health/live")
def health_live():
    """Liveness: the process is up. Never touches dependencies."""
    return {"status": "alive"}


@app.get("/health/ready")
def health_ready():
    """Readiness: DB reachable. 503 (not a crash) when it is not."""
    database = check_database()
    body = {
        "status": "ready" if database == "ok" else "not_ready",
        "database": database,
        "auth_mode": auth_mode(),
        "admin_configured": admin_configured(),
    }
    if database != "ok":
        return JSONResponse(status_code=503, content=body)
    return body


@app.get("/health/deps")
def health_deps(
    principal: Principal = Depends(require_admin),
    db: Session = Depends(get_db),
):
    """Dependency diagnostics (administrator-only): DB, Geniffy config,
    sync backlog and background-job counts. No secrets, no probing of
    Geniffy (that would be an expensive/external call on every poll)."""
    from app.routes.reliability import _geniffy_configured, reliability_summary

    summary = reliability_summary(db)
    return {
        "database": summary["database"],
        "geniffy": summary["geniffy"],
        "memory_sync": summary["memory_sync"],
        "jobs": summary["jobs"],
    }