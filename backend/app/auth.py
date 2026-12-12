"""Device auth: bearer token from pairing (stored hashed).
Caregiver/doctor auth: Supabase Auth JWT, verified against the project's JWKS."""

from functools import lru_cache

import jwt
from fastapi import Header, HTTPException

from app.config import settings
from app.repo import get_repo


def _bearer(authorization: str | None) -> str:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(401, "missing bearer token")
    return authorization[7:].strip()


def require_device(authorization: str | None = Header(None)) -> dict:
    device = get_repo().device_by_token(_bearer(authorization))
    if not device:
        raise HTTPException(401, "unknown or revoked device")
    return device


@lru_cache
def _jwks() -> jwt.PyJWKClient:
    if not settings.supabase_url:
        raise HTTPException(500, "SUPABASE_URL not configured")
    return jwt.PyJWKClient(f"{settings.supabase_url}/auth/v1/.well-known/jwks.json")


def require_user(authorization: str | None = Header(None)) -> dict:
    token = _bearer(authorization)
    try:
        key = _jwks().get_signing_key_from_jwt(token).key
        claims = jwt.decode(token, key, algorithms=["ES256", "RS256"], audience="authenticated")
    except jwt.PyJWTError as e:
        raise HTTPException(401, f"invalid token: {e}") from e
    if not claims.get("sub"):
        raise HTTPException(401, "invalid token: no subject")
    return {"user_id": claims["sub"], "email": claims.get("email")}
