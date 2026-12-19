import os
from pathlib import Path

from dotenv import load_dotenv
from fastapi import HTTPException
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import NullPool

ROOT_DIR = Path(__file__).resolve().parents[3]
BACKEND_DIR = Path(__file__).resolve().parents[2]
load_dotenv(ROOT_DIR / ".env")

NOT_CONFIGURED_MESSAGE = (
    "DATABASE_URL is not set. Configure a PostgreSQL connection string "
    "in the environment (see .env.example) before using database-backed endpoints."
)


class DatabaseNotConfigured(RuntimeError):
    pass


_engine: Engine | None = None
_engine_url: str | None = None
_session_factory: sessionmaker[Session] | None = None


def get_database_url() -> str | None:
    url = os.getenv("DATABASE_URL", "").strip()
    if not url:
        return None
    if url.startswith("postgres://"):
        url = "postgresql+psycopg://" + url[len("postgres://"):]
    elif url.startswith("postgresql://"):
        url = "postgresql+psycopg://" + url[len("postgresql://"):]
    elif url.startswith("sqlite:///./"):
        rel_path = url[len("sqlite:///./"):]
        url = f"sqlite:///{(BACKEND_DIR / rel_path).as_posix()}"
    return url


def get_engine() -> Engine:
    global _engine, _engine_url, _session_factory
    url = get_database_url()
    if not url:
        raise DatabaseNotConfigured(NOT_CONFIGURED_MESSAGE)
    if _engine is None or _engine_url != url:
        is_sqlite = url.startswith("sqlite")
        connect_args = {"check_same_thread": False} if is_sqlite else {}
        engine_kwargs = {"future": True}
        if not is_sqlite:
            # Serverless functions / Supavisor transaction pooler (:6543) must not hold
            # persistent QueuePool connections or server-side prepared statements.
            if ":6543" in url:
                connect_args["prepare_threshold"] = None
            if os.getenv("VERCEL") or ":6543" in url:
                engine_kwargs["poolclass"] = NullPool
            else:
                engine_kwargs["pool_pre_ping"] = True
        _engine = create_engine(url, connect_args=connect_args, **engine_kwargs)
        _engine_url = url
        _session_factory = sessionmaker(bind=_engine, autoflush=False, expire_on_commit=False)
    return _engine


def get_session_factory() -> sessionmaker[Session]:
    get_engine()
    assert _session_factory is not None
    return _session_factory


def get_db():
    try:
        factory = get_session_factory()
    except DatabaseNotConfigured as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    session = factory()
    try:
        yield session
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def check_database() -> str:
    if not get_database_url():
        return "unconfigured"
    try:
        engine = get_engine()
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
        return "ok"
    except Exception as error:
        print(f"DATABASE HEALTH CHECK FAILED: {type(error).__name__}")
        return "unreachable"
