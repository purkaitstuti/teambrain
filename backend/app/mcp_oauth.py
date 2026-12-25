"""OAuth 2.1 + PKCE + RFC 9728/8414/7591 discovery endpoints for TeamBrain MCP.

Enables ChatGPT ("Add custom MCP server" -> OAuth) and Claude.ai custom
connectors to authenticate cleanly using a TeamBrain Agent API Key on the
consent form without exposing the API key in URLs or client configs.
"""

from __future__ import annotations

import base64
from datetime import timedelta
import hashlib
import html
import os
import secrets
from urllib.parse import parse_qs, parse_qsl, urlencode, urlparse, urlunparse

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.database import get_db
from app.models.agent import Agent, utcnow
from app.models.mcp_oauth import McpOAuthCode, McpOAuthToken
from app.repositories import agent_repository
from app.security import _as_aware, hash_token

router = APIRouter(tags=["MCP OAuth"])

AUTH_CODE_TTL = timedelta(minutes=5)
ACCESS_TOKEN_TTL = timedelta(hours=12)


def external_origin(request: Request) -> str:
    """Resolve external scheme+host, honoring tunnel/proxy headers."""
    if os.getenv("VERCEL") or request.url.hostname == "teambrain-phi.vercel.app":
        return "https://teambrain-phi.vercel.app"
    host = (
        request.headers.get("x-forwarded-host")
        or request.headers.get("host")
        or request.url.netloc
    ).split(",")[0].strip()
    proto = (request.headers.get("x-forwarded-proto") or "").split(",")[0].strip().lower()
    if not proto:
        if any(marker in host for marker in (".lhr.life", ".trycloudflare.com", ".ngrok")):
            proto = "https"
        else:
            proto = request.url.scheme or "http"
    return f"{proto}://{host}"


def _valid_redirect_uri(uri: str) -> bool:
    try:
        parsed = urlparse(uri)
    except Exception:
        return False
    if parsed.scheme == "https" and parsed.netloc:
        return True
    if parsed.scheme == "http" and parsed.hostname in ("localhost", "127.0.0.1"):
        return True
    return False


def _append_query(url: str, params: dict[str, str]) -> str:
    parsed = urlparse(url)
    existing = dict(parse_qsl(parsed.query))
    existing.update({k: v for k, v in params.items() if v is not None})
    return urlunparse(parsed._replace(query=urlencode(existing)))


@router.get("/.well-known/oauth-protected-resource")
@router.get("/.well-known/oauth-protected-resource/api/mcp")
def oauth_protected_resource(request: Request):
    origin = external_origin(request)
    return {
        "resource": f"{origin}/api/mcp",
        "authorization_servers": [origin],
        "bearer_methods_supported": ["header"],
        "scopes_supported": ["mcp:tools"],
    }


@router.get("/.well-known/oauth-authorization-server")
@router.get("/.well-known/oauth-authorization-server/api/mcp")
def oauth_authorization_server(request: Request):
    origin = external_origin(request)
    return {
        "issuer": origin,
        "authorization_endpoint": f"{origin}/api/mcp/oauth/authorize",
        "token_endpoint": f"{origin}/api/mcp/oauth/token",
        "registration_endpoint": f"{origin}/api/mcp/oauth/register",
        "response_types_supported": ["code"],
        "grant_types_supported": ["authorization_code"],
        "code_challenge_methods_supported": ["S256"],
        "token_endpoint_auth_methods_supported": ["none", "client_secret_post", "client_secret_basic"],
        "scopes_supported": ["mcp:tools"],
    }


@router.post("/api/mcp/oauth/register")
async def oauth_register_client(request: Request):
    """RFC 7591 Dynamic Client Registration for MCP connectors."""
    try:
        body = await request.json()
    except Exception:
        body = {}
    redirect_uris = body.get("redirect_uris") or []
    if not isinstance(redirect_uris, list) or not redirect_uris or not all(
        isinstance(u, str) and _valid_redirect_uri(u) for u in redirect_uris
    ):
        raise HTTPException(status_code=400, detail="Valid https or localhost redirect_uris are required.")
    client_id = body.get("client_id") or f"mcp_client_{secrets.token_urlsafe(12)}"
    return JSONResponse(
        status_code=201,
        content={
            "client_id": client_id,
            "client_id_issued_at": int(utcnow().timestamp()),
            "client_name": body.get("client_name") or "MCP Client",
            "redirect_uris": redirect_uris,
            "token_endpoint_auth_method": body.get("token_endpoint_auth_method") or "none",
            "grant_types": ["authorization_code"],
            "response_types": ["code"],
            "scope": "mcp:tools",
        },
    )


def _consent_html(
    *,
    client_id: str,
    redirect_uri: str,
    state: str,
    code_challenge: str,
    code_challenge_method: str,
    scope: str,
    error_message: str | None = None,
) -> str:
    err_block = (
        f'<div class="err">{html.escape(error_message)}</div>' if error_message else ""
    )
    return f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width,initial-scale=1" />
  <title>Authorize TeamBrain MCP Access</title>
  <style>
    body {{ margin: 0; font-family: system-ui, -apple-system, sans-serif; background: #090e1a; color: #f1f5f9; display: flex; min-height: 100vh; align-items: center; justify-content: center; padding: 20px; }}
    .card {{ width: 100%; max-width: 460px; background: #111827; border: 1px solid #25324c; border-radius: 16px; padding: 28px; box-shadow: 0 20px 50px rgba(0,0,0,0.45); }}
    h1 {{ margin: 0 0 8px; font-size: 20px; }}
    p {{ margin: 0 0 18px; color: #94a3b8; font-size: 14px; line-height: 1.5; }}
    label {{ display: block; font-size: 13px; font-weight: 600; margin-bottom: 6px; }}
    input[type="password"] {{ width: 100%; box-sizing: border-box; padding: 11px 12px; border-radius: 10px; border: 1px solid #334155; background: #090e1a; color: #f8fafc; font-size: 14px; margin-bottom: 16px; }}
    button {{ width: 100%; padding: 12px; border: 0; border-radius: 10px; background: #6c63ff; color: #fff; font-weight: 600; font-size: 14px; cursor: pointer; }}
    button:hover {{ background: #5a52e0; }}
    .err {{ background: #3d1a24; border: 1px solid #7f1d1d; color: #fecdd3; padding: 10px 12px; border-radius: 8px; margin-bottom: 14px; font-size: 13px; }}
    .meta {{ font-size: 12px; color: #64748b; margin-top: 14px; word-break: break-all; }}
  </style>
</head>
<body>
  <div class="card">
    <h1>Connect to TeamBrain Shared Memory</h1>
    <p>Enter your TeamBrain Agent API Key (<code>tb_agent_...</code>) from <strong>Agent Activity</strong> to authorize this AI client to read and write shared project memory.</p>
    {err_block}
    <form method="post" action="/api/mcp/oauth/authorize">
      <input type="hidden" name="client_id" value="{html.escape(client_id)}" />
      <input type="hidden" name="redirect_uri" value="{html.escape(redirect_uri)}" />
      <input type="hidden" name="state" value="{html.escape(state)}" />
      <input type="hidden" name="code_challenge" value="{html.escape(code_challenge)}" />
      <input type="hidden" name="code_challenge_method" value="{html.escape(code_challenge_method)}" />
      <input type="hidden" name="scope" value="{html.escape(scope)}" />
      <label for="api_key">Agent API Key</label>
      <input id="api_key" name="api_key" type="password" placeholder="tb_agent_..." required autofocus />
      <button type="submit">Authorize MCP Connection</button>
    </form>
    <div class="meta">Client: <code>{html.escape(client_id)}</code></div>
  </div>
</body>
</html>"""


@router.get("/api/mcp/oauth/authorize", response_class=HTMLResponse)
def oauth_authorize_form(
    redirect_uri: str = Query(...),
    client_id: str = Query(default="mcp-client"),
    state: str = Query(default=""),
    code_challenge: str = Query(default=""),
    code_challenge_method: str = Query(default="S256"),
    scope: str = Query(default="mcp:tools"),
):
    if not _valid_redirect_uri(redirect_uri):
        raise HTTPException(status_code=400, detail="Invalid redirect_uri.")
    return HTMLResponse(
        _consent_html(
            client_id=client_id,
            redirect_uri=redirect_uri,
            state=state,
            code_challenge=code_challenge,
            code_challenge_method=code_challenge_method,
            scope=scope,
        )
    )


def _parse_urlencoded(raw_bytes: bytes) -> dict[str, str]:
    parsed = parse_qs(raw_bytes.decode("utf-8"), keep_blank_values=True)
    return {k: v[0] if v else "" for k, v in parsed.items()}


@router.post("/api/mcp/oauth/authorize")
async def oauth_authorize_submit(
    request: Request,
    db: Session = Depends(get_db),
):
    content_type = (request.headers.get("content-type") or "").lower()
    if "application/json" in content_type:
        form_data = await request.json()
    else:
        form_data = _parse_urlencoded(await request.body())

    api_key = (form_data.get("api_key") or "").strip()
    redirect_uri = (form_data.get("redirect_uri") or "").strip()
    client_id = (form_data.get("client_id") or "mcp-client").strip() or "mcp-client"
    state = (form_data.get("state") or "").strip()
    code_challenge = (form_data.get("code_challenge") or "").strip()
    code_challenge_method = (form_data.get("code_challenge_method") or "S256").strip() or "S256"
    scope = (form_data.get("scope") or "mcp:tools").strip() or "mcp:tools"

    if not redirect_uri or not _valid_redirect_uri(redirect_uri):
        raise HTTPException(status_code=400, detail="Invalid redirect_uri.")

    if not code_challenge or code_challenge_method != "S256":
        raise HTTPException(status_code=400, detail="S256 PKCE is required.")
    key_hash = hash_token(api_key.strip())
    agent = agent_repository.get_by_api_key_hash(db, key_hash)
    if (
        agent is None
        or not agent.active
        or agent.api_key_hash is None
        or agent.api_key_revoked_at is not None
    ):
        return HTMLResponse(
            _consent_html(
                client_id=client_id,
                redirect_uri=redirect_uri,
                state=state,
                code_challenge=code_challenge,
                code_challenge_method=code_challenge_method,
                scope=scope,
                error_message="Invalid or revoked Agent API Key. Copy an active key from Agent Activity in TeamBrain.",
            ),
            status_code=401,
        )

    raw_code = f"tb_code_{secrets.token_urlsafe(32)}"
    db.add(
        McpOAuthCode(
            code_hash=hash_token(raw_code),
            agent_id=agent.agent_id,
            agent_key_hash=agent.api_key_hash,
            client_id=client_id,
            redirect_uri=redirect_uri,
            code_challenge=code_challenge or None,
            code_challenge_method=(code_challenge_method or "S256") if code_challenge else None,
            scope=scope or "mcp:tools",
            expires_at=utcnow() + AUTH_CODE_TTL,
        )
    )
    db.commit()

    target = _append_query(redirect_uri, {"code": raw_code, "state": state or None})
    return RedirectResponse(url=target, status_code=302)


@router.post("/api/mcp/oauth/token")
async def oauth_token_exchange(
    request: Request,
    db: Session = Depends(get_db),
):
    content_type = (request.headers.get("content-type") or "").lower()
    if "application/json" in content_type:
        params = await request.json()
    else:
        params = _parse_urlencoded(await request.body())

    # Also honor HTTP Basic client credentials if sent via client_secret_basic.
    auth_hdr = (request.headers.get("authorization") or "").strip()
    if auth_hdr.lower().startswith("basic ") and not params.get("client_id"):
        try:
            decoded = base64.b64decode(auth_hdr.split(None, 1)[1]).decode("utf-8")
            cid, _sec = decoded.split(":", 1)
            params["client_id"] = cid
        except Exception:
            pass

    grant_type = params.get("grant_type")
    if grant_type != "authorization_code":
        return JSONResponse(status_code=400, content={"error": "unsupported_grant_type"})

    raw_code = (params.get("code") or "").strip()
    if not raw_code:
        return JSONResponse(status_code=400, content={"error": "invalid_request", "error_description": "Missing code"})

    record = db.scalar(
        select(McpOAuthCode).where(McpOAuthCode.code_hash == hash_token(raw_code))
    )
    if record is None or record.used_at is not None or _as_aware(record.expires_at) <= utcnow():
        return JSONResponse(status_code=400, content={"error": "invalid_grant"})

    redirect_uri = (params.get("redirect_uri") or "").strip()
    if redirect_uri != record.redirect_uri or params.get("client_id") != record.client_id:
        return JSONResponse(status_code=400, content={"error": "invalid_grant"})

    if record.code_challenge:
        verifier = (params.get("code_verifier") or "").strip()
        if not verifier:
            return JSONResponse(status_code=400, content={"error": "invalid_grant", "error_description": "Missing code_verifier"})
        method = (record.code_challenge_method or "S256").upper()
        if method == "S256":
            digest = hashlib.sha256(verifier.encode("ascii")).digest()
            computed = base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")
        else:
            computed = verifier
        if not secrets.compare_digest(computed, record.code_challenge):
            return JSONResponse(status_code=400, content={"error": "invalid_grant", "error_description": "PKCE check failed"})

    agent = agent_repository.get_by_agent_id(db, record.agent_id)
    if (
        agent is None
        or not agent.active
        or agent.api_key_revoked_at is not None
        or agent.api_key_hash != record.agent_key_hash
    ):
        return JSONResponse(status_code=400, content={"error": "invalid_grant"})

    record.used_at = utcnow()
    access_token = f"tb_mcp_{secrets.token_urlsafe(32)}"
    db.add(
        McpOAuthToken(
            token_hash=hash_token(access_token),
            agent_id=agent.agent_id,
            agent_key_hash=agent.api_key_hash,
            client_id=record.client_id,
            scope=record.scope,
            expires_at=utcnow() + ACCESS_TOKEN_TTL,
        )
    )
    db.commit()

    return {
        "access_token": access_token,
        "token_type": "Bearer",
        "expires_in": int(ACCESS_TOKEN_TTL.total_seconds()),
        "scope": record.scope,
    }
