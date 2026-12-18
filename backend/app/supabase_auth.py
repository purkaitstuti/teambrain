import os
from datetime import datetime, timezone
from functools import lru_cache

import httpx
import jwt
from jwt import PyJWKClient


# Small leeway (seconds) to tolerate clock skew between Supabase token issuance
# and backend verification time. Applies only to exp/nbf/iat validation.
# Signature, issuer, and audience validation are unaffected.
JWT_LEEWAY_SECONDS = 60


class SupabaseTokenError(Exception):
    pass


class SupabaseConfigError(SupabaseTokenError):
    pass


@lru_cache(maxsize=4)
def _jwks_client_for_url(project_url: str) -> PyJWKClient:
    return PyJWKClient(
        f"{project_url}/auth/v1/.well-known/jwks.json",
        cache_keys=True,
    )


def get_jwks_client() -> PyJWKClient:
    project_url = os.getenv("SUPABASE_URL", "").rstrip("/")

    if not project_url:
        raise SupabaseConfigError("SUPABASE_URL is not configured")

    return _jwks_client_for_url(project_url)


def _get_supabase_api_key() -> str:
    return (
        os.getenv("SUPABASE_PUBLISHABLE_KEY", "").strip()
        or os.getenv("SUPABASE_ANON_KEY", "").strip()
        or os.getenv("VITE_SUPABASE_PUBLISHABLE_KEY", "").strip()
    )


def _verify_via_supabase_user_api(project_url: str, token: str) -> dict:
    api_key = _get_supabase_api_key()
    if not api_key:
        raise SupabaseTokenError("Supabase API key is not configured for token verification")

    try:
        response = httpx.get(
            f"{project_url}/auth/v1/user",
            headers={
                "Authorization": f"Bearer {token}",
                "apikey": api_key,
            },
            timeout=10.0,
        )
    except Exception as exc:
        print(f"[supabase_auth] /auth/v1/user request failed: {type(exc).__name__}")
        raise SupabaseTokenError(f"Failed to verify token with Supabase: {type(exc).__name__}") from exc

    print(f"[supabase_auth] /auth/v1/user status: {response.status_code}")

    if response.status_code != 200:
        raise SupabaseTokenError("Invalid or expired Supabase access token")

    try:
        user_data = response.json()
    except Exception as exc:
        raise SupabaseTokenError("Malformed response from Supabase Auth") from exc

    user_id = user_data.get("id")
    if not user_id:
        raise SupabaseTokenError("Token has no user identity")

    user_metadata = user_data.get("user_metadata")
    if not isinstance(user_metadata, dict):
        user_metadata = {}

    app_metadata = user_data.get("app_metadata")
    if not isinstance(app_metadata, dict):
        app_metadata = {}

    return {
        "sub": user_id,
        "email": user_data.get("email"),
        "email_verified": bool(user_data.get("email_confirmed_at"))
        or bool(user_metadata.get("email_verified")),
        "app_metadata": app_metadata,
        "user_metadata": user_metadata,
    }


def _log_claims_timing(claims: dict, backend_now: float) -> None:
    iat = claims.get("iat")
    nbf = claims.get("nbf")
    exp = claims.get("exp")
    now_iso = datetime.now(timezone.utc).isoformat()
    lines = [f"[supabase_auth] backend UTC now={now_iso} ({int(backend_now)})"]
    if iat is not None:
        lines.append(f"[supabase_auth] token iat={iat} ({int(backend_now - iat)}s ago)")
    if nbf is not None:
        lines.append(f"[supabase_auth] token nbf={nbf} ({int(backend_now - nbf)}s from now)")
    if exp is not None:
        lines.append(f"[supabase_auth] token exp={exp} ({int(exp - backend_now)}s until expiry)")
    print(" | ".join(lines))


def verify_supabase_token(token: str) -> dict:
    project_url = os.getenv("SUPABASE_URL", "").rstrip("/")
    if not project_url:
        raise SupabaseConfigError("SUPABASE_URL is not configured")

    try:
        header = jwt.get_unverified_header(token)
    except Exception as exc:
        print(f"[supabase_auth] JWT header parse failed: {type(exc).__name__}")
        raise SupabaseTokenError("Invalid Supabase access token") from exc

    alg = header.get("alg")
    issuer = f"{project_url}/auth/v1"
    print(f"[supabase_auth] JWT alg={alg}, issuer configured={issuer}")

    if alg in ("ES256", "RS256"):
        try:
            signing_key = _jwks_client_for_url(project_url).get_signing_key_from_jwt(token)
            claims = jwt.decode(
                token,
                signing_key.key,
                algorithms=["ES256", "RS256"],
                audience="authenticated",
                options={"require": ["exp", "iat", "sub", "iss", "aud"]},
                issuer=issuer,
                leeway=JWT_LEEWAY_SECONDS,
            )
            if not claims.get("sub"):
                raise SupabaseTokenError("Token has no user identity")
            backend_now = datetime.now(timezone.utc).timestamp()
            _log_claims_timing(claims, backend_now)
            print("[supabase_auth] JWKS verification succeeded")
            return claims
        except jwt.ImmatureSignatureError as exc:
            backend_now = datetime.now(timezone.utc).timestamp()
            try:
                unverified_claims = jwt.decode(
                    token, options={"verify_signature": False}
                )
                _log_claims_timing(unverified_claims, backend_now)
            except Exception:
                print(f"[supabase_auth] backend UTC now={datetime.now(timezone.utc).isoformat()} ({int(backend_now)})")
            print(f"[supabase_auth] JWKS verification: token not yet valid (ImmatureSignatureError)")
            raise SupabaseTokenError("Supabase access token not yet valid") from exc
        except jwt.ExpiredSignatureError as exc:
            print("[supabase_auth] JWKS verification: token expired")
            raise SupabaseTokenError("Supabase access token expired") from exc
        except jwt.InvalidTokenError as exc:
            print(f"[supabase_auth] JWKS verification: invalid token ({type(exc).__name__})")
            raise SupabaseTokenError("Invalid Supabase access token") from exc
        except SupabaseTokenError:
            raise
        except Exception:
            print(f"[supabase_auth] JWKS verification failed, falling back to /auth/v1/user")
            return _verify_via_supabase_user_api(project_url, token)

    if alg == "HS256":
        jwt_secret = os.getenv("SUPABASE_JWT_SECRET", "").strip()
        if jwt_secret:
            try:
                claims = jwt.decode(
                    token,
                    jwt_secret,
                    algorithms=["HS256"],
                    audience="authenticated",
                    options={"require": ["exp", "iat", "sub", "iss", "aud"]},
                    issuer=issuer,
                    leeway=JWT_LEEWAY_SECONDS,
                )
                if not claims.get("sub"):
                    raise SupabaseTokenError("Token has no user identity")
                backend_now = datetime.now(timezone.utc).timestamp()
                _log_claims_timing(claims, backend_now)
                print("[supabase_auth] HS256 verification succeeded")
                return claims
            except SupabaseTokenError:
                raise
            except Exception as exc:
                print(f"[supabase_auth] HS256 verification failed: {type(exc).__name__}")
                raise SupabaseTokenError("Invalid Supabase access token") from exc

    print(f"[supabase_auth] Falling back to /auth/v1/user for alg={alg}")
    return _verify_via_supabase_user_api(project_url, token)

    if alg == "HS256":
        jwt_secret = os.getenv("SUPABASE_JWT_SECRET", "").strip()
        if jwt_secret:
            try:
                claims = jwt.decode(
                    token,
                    jwt_secret,
                    algorithms=["HS256"],
                    audience="authenticated",
                    options={"require": ["exp", "iat", "sub", "iss", "aud"]},
                    issuer=issuer,
                )
                if not claims.get("sub"):
                    raise SupabaseTokenError("Token has no user identity")
                print("[supabase_auth] HS256 verification succeeded")
                return claims
            except SupabaseTokenError:
                raise
            except Exception as exc:
                print(f"[supabase_auth] HS256 verification failed: {type(exc).__name__}")
                raise SupabaseTokenError("Invalid Supabase access token") from exc

    print(f"[supabase_auth] Falling back to /auth/v1/user for alg={alg}")
    return _verify_via_supabase_user_api(project_url, token)
