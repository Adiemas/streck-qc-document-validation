"""Auth middleware / dependency.

V1: dev-mode bypass when `AZURE_AD_AUTHORITY` is empty. Returns a static
user identifier so routes work without an IDP wired up. This is
intentional for the POC — real JWT validation (Azure AD / Entra ID) lands
when the production deployment target is finalized.

V2 (future): swap `get_current_user` to validate the Bearer token's
`iss`, `aud`, `exp` against the configured authority + audience.
"""
from __future__ import annotations

from fastapi import Depends, Header, HTTPException, status

from app.config import settings


def get_current_user(
    authorization: str | None = Header(default=None),
) -> str:
    """Resolve the current user from the Bearer token, or fall through to
    a dev-mode static user if auth isn't configured (V1 POC)."""
    if not settings.azure_ad_authority:
        # Dev-mode bypass — return a deterministic placeholder user
        return "dev@streck.local"

    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing or malformed Authorization header",
            headers={"WWW-Authenticate": "Bearer"},
        )

    # V2: validate the JWT here. For V1, we treat the token as opaque and
    # reject only if it's empty.
    token = authorization[len("Bearer ") :].strip()
    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Empty Bearer token",
            headers={"WWW-Authenticate": "Bearer"},
        )
    # In V2 this would be the JWT subject claim
    return token


# Dependency callable suitable for use as: `Depends(require_user)`
def require_user(user: str = Depends(get_current_user)) -> str:
    return user
