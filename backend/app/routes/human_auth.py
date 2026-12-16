"""Human user authentication endpoints.

Human users register with email, name, and password. Passwords are PBKDF2-hashed.
Sessions are server-side tokens stored as SHA-256 hashes with 12-hour expiry.
"""

import secrets

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import or_, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.db.database import get_db
from app.models.agent import utcnow
from app.models.human_user import HumanSession, HumanUser
from app.models.oauth_identity import OAuthIdentity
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
from app.supabase_auth import SupabaseConfigError, SupabaseTokenError, verify_supabase_token

router = APIRouter(prefix="/api/auth", tags=["Auth"])


class HumanRegister(BaseModel):
    email: EmailStr = Field(max_length=255)
    name: str = Field(min_length=1, max_length=200)
    password: str = Field(min_length=8, max_length=1000)


class HumanLogin(BaseModel):
    email: EmailStr = Field(max_length=255)
    password: str = Field(min_length=1, max_length=1000)


class GoogleOAuthLogin(BaseModel):
    access_token: str = Field(min_length=1, max_length=16384)


def _human_auth_response(status: str, token: str, user: HumanUser) -> dict:
    return {
        "status": status,
        "access_token": token,
        "token_type": "bearer",
        "user": {"user_id": user.user_id, "email": user.email, "name": user.name},
    }


@router.post("/register")
def register(data: HumanRegister, db: Session = Depends(get_db)):
    # Check for existing user
    normalized_email = data.email.strip().lower()
    existing = db.scalar(select(HumanUser).where(HumanUser.email == normalized_email))
    if existing:
        raise HTTPException(status_code=409, detail="Email already registered.")

    user = HumanUser(
        user_id="usr_" + secrets.token_urlsafe(16),
        email=normalized_email,
        name=data.name,
        password_hash=hash_human_password(data.password),
    )
    db.add(user)
    db.commit()
    db.refresh(user)

    # Auto-login: create session
    token = create_human_session(db, user)
    return _human_auth_response("registered", token, user)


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
    return _human_auth_response("logged_in", token, user)


@router.post("/google")
def google_login(data: GoogleOAuthLogin, db: Session = Depends(get_db)):
    """Verify a Supabase Google OAuth access token and issue a TeamBrain human session."""
    try:
        claims = verify_supabase_token(data.access_token)
    except SupabaseConfigError as exc:
        raise HTTPException(
            status_code=503,
            detail="Google login is not configured on the server.",
        ) from exc
    except SupabaseTokenError as exc:
        raise HTTPException(
            status_code=401,
            detail="Invalid or expired Google authentication token.",
        ) from exc

    app_metadata = claims.get("app_metadata")
    if isinstance(app_metadata, dict):
        provider = app_metadata.get("provider")
        providers = app_metadata.get("providers") or []
        if (provider or providers) and provider != "google" and "google" not in providers:
            raise HTTPException(status_code=401, detail="Token is not a Google OAuth token.")

    user_metadata = claims.get("user_metadata")
    if not isinstance(user_metadata, dict):
        user_metadata = {}

    if claims.get("email_verified") is False or user_metadata.get("email_verified") is False:
        raise HTTPException(status_code=401, detail="Google email address is not verified.")

    raw_email = claims.get("email") or user_metadata.get("email")
    email = raw_email.strip().lower() if isinstance(raw_email, str) else ""
    if not email or "@" not in email:
        raise HTTPException(
            status_code=400,
            detail="Google account did not provide a valid email address.",
        )

    raw_name = (
        user_metadata.get("full_name")
        or user_metadata.get("name")
        or email.split("@", 1)[0]
    )
    name = str(raw_name).strip()[:200] or "User"
    provider_user_id = str(claims["sub"])

    try:
        oauth = db.scalar(
            select(OAuthIdentity).where(
                OAuthIdentity.provider == "google",
                OAuthIdentity.provider_user_id == provider_user_id,
            )
        )

        if oauth is not None:
            user = db.scalar(select(HumanUser).where(HumanUser.user_id == oauth.human_user_id))
            if user is None or not user.active:
                raise HTTPException(status_code=401, detail=GENERIC_AUTH_ERROR)
            oauth.last_login_at = utcnow()
            oauth.provider_email = email
        else:
            user = db.scalar(select(HumanUser).where(HumanUser.email == email))
            if user is not None:
                if not user.active:
                    raise HTTPException(status_code=401, detail=GENERIC_AUTH_ERROR)
            else:
                user = HumanUser(
                    user_id="usr_" + secrets.token_urlsafe(16),
                    email=email,
                    name=name,
                    password_hash=None,
                )
                db.add(user)
                db.flush()

            oauth = OAuthIdentity(
                human_user_id=user.user_id,
                provider="google",
                provider_user_id=provider_user_id,
                provider_email=email,
                last_login_at=utcnow(),
            )
            db.add(oauth)

        db.commit()
        db.refresh(user)
        token = create_human_session(db, user)
        return _human_auth_response("logged_in", token, user)
    except HTTPException:
        raise
    except SQLAlchemyError as exc:
        db.rollback()
        err_text = str(exc).lower()
        print("GOOGLE LOGIN DB ERROR:", type(exc).__name__, exc)
        if "no such table" in err_text or "does not exist" in err_text:
            detail = "Database tables are missing. Run 'alembic upgrade head' in backend/ and restart the server."
        elif "password authentication failed" in err_text or "connection" in err_text:
            detail = "Database connection failed. Check DATABASE_URL in .env and restart the backend server."
        else:
            detail = "Database error during Google login. Check backend logs for details."
        raise HTTPException(status_code=503, detail=detail) from exc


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


@router.get("/users/search")
def search_users(
    query: str = Query(min_length=1, max_length=200),
    workspace_id: str | None = Query(default=None),
    limit: int = Query(default=10, ge=1, le=25),
    principal: Principal = Depends(require_human),
    db: Session = Depends(get_db),
):
    """Search active human user profiles on TeamBrain by name or email."""
    term = query.strip()
    if not term:
        return {"users": []}

    escaped = term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    pattern = f"%{escaped}%"

    users = db.scalars(
        select(HumanUser)
        .where(
            HumanUser.active.is_(True),
            HumanUser.user_id != principal.human.user_id,
            or_(
                HumanUser.name.ilike(pattern, escape="\\"),
                HumanUser.email.ilike(pattern, escape="\\"),
            ),
        )
        .order_by(HumanUser.name.asc())
        .limit(limit)
    ).all()

    member_user_ids: set[str] = set()
    invited_user_ids: set[str] = set()
    if workspace_id:
        from app.models.workspace import WorkspaceInvite, WorkspaceMembership
        from app.services.workspace_service import get_membership, get_workspace_by_id

        ws = get_workspace_by_id(db, workspace_id)
        if ws is not None and get_membership(db, ws.id, human_user_id=principal.human.user_id) is not None:
            member_user_ids = {
                uid
                for uid in db.scalars(
                    select(WorkspaceMembership.human_user_id).where(
                        WorkspaceMembership.workspace_id == ws.id,
                        WorkspaceMembership.human_user_id.is_not(None),
                    )
                ).all()
                if uid
            }
            invited_user_ids = set(
                db.scalars(
                    select(WorkspaceInvite.invited_human_user_id).where(
                        WorkspaceInvite.workspace_id == ws.id,
                        WorkspaceInvite.status == "pending",
                    )
                ).all()
            )

    return {
        "users": [
            {
                "user_id": u.user_id,
                "name": u.name,
                "email": u.email,
                "already_member": u.user_id in member_user_ids,
                "already_invited": u.user_id in invited_user_ids,
            }
            for u in users
        ]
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
