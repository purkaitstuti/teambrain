import os
from functools import lru_cache

import httpx
import jwt
from jwt import PyJWKClient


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
        raise SupabaseTokenError(f"Failed to verify token with Supabase: {type(exc).__name__}") from exc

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


def verify_supabase_token(token: str) -> dict:
    project_url = os.getenv("SUPABASE_URL", "").rstrip("/")
    if not project_url:
        raise SupabaseConfigError("SUPABASE_URL is not configured")

    try:
        header = jwt.get_unverified_header(token)
    except Exception as exc:
        raise SupabaseTokenError("Invalid Supabase access token") from exc

    alg = header.get("alg")
    issuer = f"{project_url}/auth/v1"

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
            )
            if not claims.get("sub"):
                raise SupabaseTokenError("Token has no user identity")
            return claims
        except jwt.ExpiredSignatureError as exc:
            raise SupabaseTokenError("Supabase access token expired") from exc
        except jwt.InvalidTokenError as exc:
            raise SupabaseTokenError("Invalid Supabase access token") from exc
        except SupabaseTokenError:
            raise
        except Exception:
            # JWKS fetch or key lookup may fail if the project uses symmetric HS256
            # or restricts JWKS; fall back to Supabase Auth /auth/v1/user validation.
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
                return claims
            except SupabaseTokenError:
                raise
            except Exception as exc:
                raise SupabaseTokenError("Invalid Supabase access token") from exc

    return _verify_via_supabase_user_api(project_url, token)
