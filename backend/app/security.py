"""Authentication and authorization for TeamBrain.

Three kinds of bearer credentials, all stored only as hashes:

- Agent API keys (``tb_agent_...``), issued by an administrator when an
  agent is registered (and on rotation). The plaintext is shown exactly
  once, at issuance; only its hash lives in the ``agents`` table.
- Administrator session tokens for the dashboard/API administration,
  issued by ``POST /api/admin/login`` against the single env-configured
  administrator (``TEAMBRAIN_ADMIN_USERNAME`` plus a PBKDF2 hash in
  ``TEAMBRAIN_ADMIN_PASSWORD_HASH``, or a plaintext
  ``TEAMBRAIN_ADMIN_PASSWORD`` for local dev). Session tokens are stored
  hashed in ``admin_sessions`` and expire after 12 hours.
- Human user session tokens, issued by ``POST /api/auth/login`` after
  verifying email and PBKDF2 password. Session tokens are stored hashed
  in ``human_sessions`` and expire after 12 hours.

Failures are deliberately generic: a missing, malformed, unknown,
revoked, inactive or expired credential all produce the same 401 so the
API never reveals which agent IDs, user emails, or keys exist.

Local-development escape hatch: when (and only when)
``TEAMBRAIN_ALLOW_UNAUTHENTICATED_DEV`` is exactly ``1``, requests with
no ``Authorization`` header are treated as an anonymous local principal
that may do anything (the pre-auth behaviour). A warning is logged at
startup in that mode and ``/health`` reports it. Never enable it outside
local development. Presenting an *invalid* token still fails with 401
even in dev mode.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import os
import secrets
import time
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from fastapi import Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.database import get_db
from app.models.admin_session import AdminSession
from app.models.agent import Agent, utcnow
from app.models.human_user import HumanSession, HumanUser
from app.repositories import agent_repository

GENERIC_AUTH_ERROR = "Invalid or missing authentication."
ADMIN_REQUIRED_ERROR = "Administrator authentication required."
SESSION_TTL = timedelta(hours=12)
PBKDF2_ITERATIONS = 600_000

LOGIN_MAX_FAILURES = 5
LOGIN_WINDOW_SECONDS = 300

_login_failures: dict[str, list[float]] = {}


def unauthenticated_dev_enabled() -> bool:
    return os.getenv("TEAMBRAIN_ALLOW_UNAUTHENTICATED_DEV") == "1"


def auth_mode() -> str:
    return "dev_unauthenticated" if unauthenticated_dev_enabled() else "required"


# -- token hashing / generation -------------------------------------------


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def generate_agent_api_key() -> str:
    return "tb_agent_" + secrets.token_urlsafe(32)


def generate_admin_token() -> str:
    return secrets.token_urlsafe(32)


# -- administrator password (PBKDF2, stdlib only) --------------------------


def hash_admin_password(password: str, iterations: int = PBKDF2_ITERATIONS) -> str:
    """Hash an admin password for ``TEAMBRAIN_ADMIN_PASSWORD_HASH``.

    Format: ``pbkdf2_sha256$<iterations>$<salt_b64>$<digest_b64>``.
    """
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations)
    return "pbkdf2_sha256${}${}${}".format(
        iterations,
        base64.b64encode(salt).decode("ascii"),
        base64.b64encode(digest).decode("ascii"),
    )


def verify_admin_password(password: str, stored_hash: str) -> bool:
    try:
        scheme, iterations, salt_b64, digest_b64 = stored_hash.split("$", 3)
        if scheme != "pbkdf2_sha256":
            return False
        salt = base64.b64decode(salt_b64.encode("ascii"))
        expected = base64.b64decode(digest_b64.encode("ascii"))
        candidate = hashlib.pbkdf2_hmac(
            "sha256", password.encode("utf-8"), salt, int(iterations)
        )
    except Exception:
        return False
    return hmac.compare_digest(candidate, expected)


# -- human user password (PBKDF2, stdlib only) -------------------------------


def hash_human_password(password: str, iterations: int = PBKDF2_ITERATIONS) -> str:
    """Hash a human user password.

    Format: ``pbkdf2_sha256$<iterations>$<salt_b64>$<digest_b64>``.
    """
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations)
    return "pbkdf2_sha256${}${}${}".format(
        iterations,
        base64.b64encode(salt).decode("ascii"),
        base64.b64encode(digest).decode("ascii"),
    )


def verify_human_password(password: str, stored_hash: str | None) -> bool:
    if not stored_hash:
        return False
    try:
        scheme, iterations, salt_b64, digest_b64 = stored_hash.split("$", 3)
        if scheme != "pbkdf2_sha256":
            return False
        salt = base64.b64decode(salt_b64.encode("ascii"))
        expected = base64.b64decode(digest_b64.encode("ascii"))
        candidate = hashlib.pbkdf2_hmac(
            "sha256", password.encode("utf-8"), salt, int(iterations)
        )
    except Exception:
        return False
    return hmac.compare_digest(candidate, expected)


def get_admin_username() -> str | None:
    username = os.getenv("TEAMBRAIN_ADMIN_USERNAME", "").strip()
    return username or None


def admin_configured() -> bool:
    if not get_admin_username():
        return False
    return bool(
        os.getenv("TEAMBRAIN_ADMIN_PASSWORD_HASH", "").strip()
        or os.getenv("TEAMBRAIN_ADMIN_PASSWORD", "")
    )


def verify_admin_credentials(username: str, password: str) -> bool:
    configured_username = get_admin_username()
    if not configured_username or not admin_configured():
        return False
    if not hmac.compare_digest(username, configured_username):
        return False
    stored_hash = os.getenv("TEAMBRAIN_ADMIN_PASSWORD_HASH", "").strip()
    if stored_hash:
        return verify_admin_password(password, stored_hash)
    return hmac.compare_digest(password, os.getenv("TEAMBRAIN_ADMIN_PASSWORD", ""))


# -- login rate limiting (in-memory, single process) ------------------------
#
# NOTE: this limiter is per-process memory. It protects a single-process
# deployment; with multiple workers/replicas each process keeps its own
# counters. Documented limitation - put a real limiter/IdP in front if
# you scale out or expose the service publicly.


def _recent_failures(username: str, now: float) -> list[float]:
    failures = [t for t in _login_failures.get(username, []) if now - t < LOGIN_WINDOW_SECONDS]
    if failures:
        _login_failures[username] = failures
    else:
        _login_failures.pop(username, None)
    return failures


def login_rate_limited(username: str) -> bool:
    return len(_recent_failures(username, time.time())) >= LOGIN_MAX_FAILURES


def record_login_failure(username: str) -> None:
    now = time.time()
    failures = _recent_failures(username, now)
    failures.append(now)
    _login_failures[username] = failures


def clear_login_failures(username: str) -> None:
    _login_failures.pop(username, None)


def reset_login_rate_limit() -> None:
    _login_failures.clear()


# -- admin sessions --------------------------------------------------------


def create_admin_session(db: Session, username: str) -> str:
    """Create a session and return the plaintext token (shown once)."""
    token = generate_admin_token()
    db.add(
        AdminSession(
            token_hash=hash_token(token),
            username=username,
            expires_at=utcnow() + SESSION_TTL,
        )
    )
    db.commit()
    return token


def revoke_admin_session(db: Session, session: AdminSession) -> None:
    if session.revoked_at is None:
        session.revoked_at = utcnow()
        db.commit()


def _as_aware(value: datetime) -> datetime:
    return value if value.tzinfo is not None else value.replace(tzinfo=timezone.utc)


def _get_valid_admin_session(db: Session, token: str) -> AdminSession | None:
    session = db.scalar(
        select(AdminSession).where(AdminSession.token_hash == hash_token(token))
    )
    if session is None or session.revoked_at is not None:
        return None
    if _as_aware(session.expires_at) <= utcnow():
        return None
    return session


# -- human user sessions -----------------------------------------------------


def create_human_session(db: Session, user: HumanUser) -> str:
    """Create a session and return the plaintext token (shown once)."""
    token = generate_admin_token()  # same format, 32 bytes url-safe
    db.add(
        HumanSession(
            token_hash=hash_token(token),
            user_id=user.user_id,
            expires_at=utcnow() + SESSION_TTL,
        )
    )
    db.commit()
    return token


def revoke_human_session(db: Session, session: HumanSession) -> None:
    if session.revoked_at is None:
        session.revoked_at = utcnow()
        db.commit()


def _get_valid_human_session(db: Session, token: str) -> HumanSession | None:
    session = db.scalar(
        select(HumanSession).where(HumanSession.token_hash == hash_token(token))
    )
    if session is None or session.revoked_at is not None:
        return None
    if _as_aware(session.expires_at) <= utcnow():
        return None
    return session


# -- principal -------------------------------------------------------------


@dataclass
class Principal:
    kind: str  # "admin" | "agent" | "human" | "anonymous" (dev unauthenticated only)
    username: str | None = None
    agent: Agent | None = None
    human: HumanUser | None = None
    session: AdminSession | HumanSession | None = None
    mcp_token_id: int | None = None

    @property
    def is_admin(self) -> bool:
        return self.kind == "admin"

    @property
    def is_agent(self) -> bool:
        return self.kind == "agent"

    @property
    def is_human(self) -> bool:
        return self.kind == "human"

    @property
    def can_administer(self) -> bool:
        # The dev anonymous principal keeps pre-auth local behaviour.
        return self.kind in ("admin", "anonymous")

    @property
    def agent_id(self) -> str | None:
        return self.agent.agent_id if self.agent is not None else None

    @property
    def human_user_id(self) -> str | None:
        return self.human.user_id if self.human is not None else None

    def describe(self) -> dict:
        if self.kind == "admin":
            return {"kind": "admin", "username": self.username}
        if self.kind == "agent":
            return {"kind": "agent", "agent_id": self.agent_id}
        if self.kind == "human":
            return {"kind": "human", "user_id": self.human_user_id, "name": self.human.name if self.human else None}
        return {"kind": "anonymous", "username": None}


def get_principal(request: Request, db: Session = Depends(get_db)) -> Principal:
    header = request.headers.get("Authorization", "").strip()
    if not header:
        if unauthenticated_dev_enabled():
            return Principal(kind="anonymous")
        raise HTTPException(status_code=401, detail=GENERIC_AUTH_ERROR)

    parts = header.split(None, 1)
    if len(parts) != 2 or parts[0].lower() != "bearer" or not parts[1].strip():
        raise HTTPException(status_code=401, detail=GENERIC_AUTH_ERROR)
    token = parts[1].strip()

    session = _get_valid_admin_session(db, token)
    if session is not None:
        return Principal(kind="admin", username=session.username, session=session)

    human_session = _get_valid_human_session(db, token)
    if human_session is not None:
        user = db.scalar(select(HumanUser).where(HumanUser.user_id == human_session.user_id))
        if user is not None and user.active:
            return Principal(kind="human", human=user, session=human_session)

    agent = agent_repository.get_by_api_key_hash(db, hash_token(token))
    if (
        agent is not None
        and agent.active
        and agent.api_key_hash is not None
        and agent.api_key_revoked_at is None
    ):
        return Principal(kind="agent", agent=agent)

    from app.models.mcp_oauth import McpOAuthToken

    mcp_tok = db.scalar(
        select(McpOAuthToken).where(McpOAuthToken.token_hash == hash_token(token))
    )
    if (
        mcp_tok is not None
        and mcp_tok.revoked_at is None
        and _as_aware(mcp_tok.expires_at) > utcnow()
    ):
        bound_agent = agent_repository.get_by_agent_id(db, mcp_tok.agent_id)
        if (
            bound_agent is not None
            and bound_agent.active
            and bound_agent.api_key_hash == mcp_tok.agent_key_hash
            and bound_agent.api_key_revoked_at is None
        ):
            return Principal(kind="agent", agent=bound_agent, mcp_token_id=mcp_tok.id)

    raise HTTPException(status_code=401, detail=GENERIC_AUTH_ERROR)


def require_admin(principal: Principal = Depends(get_principal)) -> Principal:
    if not principal.can_administer:
        raise HTTPException(status_code=403, detail=ADMIN_REQUIRED_ERROR)
    return principal


def require_human(principal: Principal = Depends(get_principal)) -> Principal:
    if not principal.is_human:
        raise HTTPException(status_code=403, detail="Human authentication required.")
    return principal


def effective_agent_id(principal: Principal, supplied_agent_id: str | None) -> str | None:
    """Resolve the acting agent identity for a request.

    Agent credentials are authoritative: a supplied ``agent_id`` that
    differs from the credential's agent is a 403, and a missing one
    defaults to the credential's agent. Administrators (and the dev
    anonymous principal) act on behalf of whatever ``agent_id`` they
    supply (validated downstream); supplying none stays unattributed.
    """
    if principal.is_agent:
        if supplied_agent_id is not None and supplied_agent_id != principal.agent_id:
            raise HTTPException(
                status_code=403,
                detail="agent_id does not match the authenticated agent.",
            )
        return principal.agent_id
    return supplied_agent_id


def require_memory_author(
    principal: Principal,
    memory_agent_id: str | None,
    memory_human_user_id: str | None = None,
) -> None:
    """Corrections are recorded under the caller's identity (enforced by
    ``effective_agent_id``); deletion and sync-retry are restricted to the
    original authoring agent, original authoring human user, or an
    administrator.
    """
    if principal.can_administer:
        return
    if principal.is_agent and memory_agent_id == principal.agent_id:
        return
    if (
        principal.is_human
        and memory_human_user_id is not None
        and memory_human_user_id == principal.human_user_id
    ):
        return
    raise HTTPException(
        status_code=403,
        detail="Only the original authoring agent, author, or an administrator may perform this operation.",
    )


__all__ = [
    "GENERIC_AUTH_ERROR",
    "ADMIN_REQUIRED_ERROR",
    "Principal",
    "admin_configured",
    "auth_mode",
    "clear_login_failures",
    "create_admin_session",
    "effective_agent_id",
    "generate_admin_token",
    "generate_agent_api_key",
    "get_admin_username",
    "get_principal",
    "hash_admin_password",
    "hash_token",
    "login_rate_limited",
    "record_login_failure",
    "require_admin",
    "require_memory_author",
    "reset_login_rate_limit",
    "revoke_admin_session",
    "unauthenticated_dev_enabled",
    "verify_admin_credentials",
    "verify_admin_password",
]
