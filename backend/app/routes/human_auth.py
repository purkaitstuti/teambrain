"""Human user authentication endpoints.

Human users register with email, name, and password. Passwords are PBKDF2-hashed.
Sessions are server-side tokens stored as SHA-256 hashes with 12-hour expiry.
"""

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.database import get_db
from app.models.human_user import HumanUser
from app.security import (
    GENERIC_AUTH_ERROR,
    Principal,
    clear_login_failures,
    create_human_session,
    hash_human_password,
    login_rate_limited,
    record_login_failure,
    require_human,
    revoke_human_session,
    verify_human_password,
)

router = APIRouter(prefix="/api/auth", tags=["Auth"])


class HumanRegister(BaseModel):
    email: EmailStr = Field(max_length=255)
    name: str = Field(min_length=1, max_length=200)
    password: str = Field(min_length=8, max_length=1000)


class HumanLogin(BaseModel):
    email: EmailStr = Field(max_length=255)
    password: str = Field(min_length=1, max_length=1000)


@router.post("/register")
def register(data: HumanRegister, db: Session = Depends(get_db)):
    # Check for existing user
    existing = db.scalar(select(HumanUser).where(HumanUser.email == data.email.strip().lower()))
    if existing:
        raise HTTPException(status_code=409, detail="Email already registered.")

    user = HumanUser(
        user_id="usr_" + __import__("secrets").token_urlsafe(16),
        email=data.email.strip().lower(),
        name=data.name,
        password_hash=hash_human_password(data.password),
    )
    db.add(user)
    db.commit()
    db.refresh(user)

    # Auto-login: create session
    token = create_human_session(db, user)
    return {
        "status": "registered",
        "access_token": token,
        "token_type": "bearer",
        "user": {"user_id": user.user_id, "email": user.email, "name": user.name},
    }


@router.post("/login")
def login(data: HumanLogin, db: Session = Depends(get_db)):
    email = data.email.lower().strip()

    if login_rate_limited(email):
        raise HTTPException(
            status_code=429, detail="Too many failed login attempts. Try again later."
        )

    user = db.scalar(select(HumanUser).where(HumanUser.email == email))
    if user is None or not user.active or not verify_human_password(data.password, user.password_hash):
        record_login_failure(email)
        raise HTTPException(status_code=401, detail=GENERIC_AUTH_ERROR)

    clear_login_failures(email)
    token = create_human_session(db, user)
    return {
        "status": "logged_in",
        "access_token": token,
        "token_type": "bearer",
        "user": {"user_id": user.user_id, "email": user.email, "name": user.name},
    }


@router.post("/logout")
def logout(
    principal: Principal = Depends(require_human), db: Session = Depends(get_db)
):
    if principal.session is not None:
        revoke_human_session(db, principal.session)
    return {"status": "logged_out"}


@router.get("/me")
def me(principal: Principal = Depends(require_human)):
    return {
        "user": {
            "user_id": principal.human.user_id,
            "email": principal.human.email,
            "name": principal.human.name,
        },
        "kind": "human",
    }


@router.post("/deactivate")
def deactivate(
    principal: Principal = Depends(require_human), db: Session = Depends(get_db)
):
    """Deactivate the current user's account. Revokes all sessions."""
    user = principal.human
    user.active = False
    # Revoke all sessions
    from app.models.human_user import HumanSession

    for session in db.scalars(
        select(HumanSession).where(HumanSession.user_id == user.user_id)
    ).all():
        if session.revoked_at is None:
            session.revoked_at = __import__("app.models.agent", fromlist=["utcnow"]).utcnow()
    db.commit()
    return {"status": "deactivated"}
