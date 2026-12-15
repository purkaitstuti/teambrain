"""Administrator authentication endpoints.

The single administrator is configured by environment variables (see
``app/security.py``); ``POST /api/admin/login`` verifies the credentials
and issues a server-side session token (stored hashed, 12-hour expiry).
Failures are generic, and repeated failures are rate-limited in memory
per username (single-process limitation - see ``app/security.py``).
"""

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.db.database import get_db
from app.security import (
    GENERIC_AUTH_ERROR,
    Principal,
    clear_login_failures,
    create_admin_session,
    get_admin_username,
    login_rate_limited,
    record_login_failure,
    require_admin,
    revoke_admin_session,
    unauthenticated_dev_enabled,
    verify_admin_credentials,
)

router = APIRouter(prefix="/api/admin", tags=["Admin"])


class AdminLogin(BaseModel):
    username: str = Field(min_length=1, max_length=200)
    password: str = Field(min_length=1, max_length=1000)


def _me_payload(principal: Principal) -> dict:
    return {
        "admin": {"username": principal.username},
        "kind": principal.kind,
        "dev_unauthenticated": unauthenticated_dev_enabled(),
    }


@router.post("/login")
def login(data: AdminLogin, db: Session = Depends(get_db)):
    if login_rate_limited(data.username):
        raise HTTPException(
            status_code=429, detail="Too many failed login attempts. Try again later."
        )
    if not verify_admin_credentials(data.username, data.password):
        record_login_failure(data.username)
        raise HTTPException(status_code=401, detail=GENERIC_AUTH_ERROR)
    clear_login_failures(data.username)
    token = create_admin_session(db, data.username)
    return {
        "status": "logged_in",
        "access_token": token,
        "token_type": "bearer",
        "admin": {"username": data.username},
    }


@router.post("/logout")
def logout(
    principal: Principal = Depends(require_admin), db: Session = Depends(get_db)
):
    if principal.session is not None:
        revoke_admin_session(db, principal.session)
    return {"status": "logged_out"}


@router.get("/me")
def me(principal: Principal = Depends(require_admin)):
    username = principal.username or get_admin_username() or "dev"
    payload = _me_payload(principal)
    payload["admin"] = {"username": username}
    return payload
