from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Annotated

import jwt
from fastapi import Depends, Header

from app.core.config import Settings, get_settings
from app.core.exceptions import ServiceNotConfiguredError, UnauthorizedError

logger = logging.getLogger(__name__)

# Deterministic local-development user UUID used only when auth is explicitly disabled
DEV_DEFAULT_USER_ID = "00000000-0000-0000-0000-000000000001"


@dataclass(frozen=True)
class AuthenticatedUser:
    user_id: str
    email: str | None = None
    role: str = "authenticated"
    is_dev_bypass: bool = False


async def get_current_user(
    settings: Annotated[Settings, Depends(get_settings)],
    authorization: Annotated[str | None, Header()] = None,
) -> AuthenticatedUser:
    """Validate Supabase JWT Bearer tokens.

    In local dev (`SUPABASE_AUTH_REQUIRED=false`) when no token is provided,
    returns a clearly flagged dev user so local tests can run without Supabase.
    In production or when `SUPABASE_AUTH_REQUIRED=true`, a valid JWT is mandatory.
    """
    if not authorization:
        if settings.supabase_auth_required or settings.app_env == "production":
            raise UnauthorizedError("Missing Authorization Bearer token")
        return AuthenticatedUser(
            user_id=DEV_DEFAULT_USER_ID,
            email="dev@skiptraffic.local",
            role="authenticated",
            is_dev_bypass=True,
        )

    parts = authorization.split()
    if len(parts) != 2 or parts[0].lower() != "bearer":
        raise UnauthorizedError("Invalid Authorization header format. Expected 'Bearer <token>'.")

    token = parts[1]
    if not settings.is_supabase_auth_configured:
        raise ServiceNotConfiguredError("supabase_auth", ["SUPABASE_JWT_SECRET"])

    try:
        payload = jwt.decode(
            token,
            settings.supabase_jwt_secret,
            algorithms=["HS256"],
            audience=settings.supabase_jwt_audience,
        )
    except jwt.ExpiredSignatureError as exc:
        raise UnauthorizedError("Authentication token has expired") from exc
    except jwt.InvalidTokenError as exc:
        logger.warning("JWT validation failed: %s", exc)
        raise UnauthorizedError("Invalid authentication token") from exc

    sub = payload.get("sub")
    if not sub:
        raise UnauthorizedError("Token missing subject claim")

    return AuthenticatedUser(
        user_id=str(sub),
        email=payload.get("email"),
        role=payload.get("role", "authenticated"),
        is_dev_bypass=False,
    )
