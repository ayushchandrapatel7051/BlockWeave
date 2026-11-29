"""
Authentication and authorization dependency for FastAPI routes.

Uses the repository's configured JWT settings (`SECRET_KEY`, `ALGORITHM`) and
`User` model. When `settings.AUTH_REQUIRED` is False (the current MVP default
used by `/api/v1/analyze` and `/api/v1/cases`), requests without a Bearer token
run as the default analyst context, while any supplied Bearer token is still
strictly verified. When `settings.AUTH_REQUIRED` is True, a valid JWT Bearer
token is mandatory.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jose import JWTError, jwt

from src.utils.config import settings

_bearer_scheme = HTTPBearer(auto_error=False)


@dataclass
class AuthContext:
    username: str
    role: str
    authenticated: bool


async def get_auth_context(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(_bearer_scheme),
) -> AuthContext:
    """Validate optional/required Bearer JWT token using application settings."""
    if credentials is None or not credentials.credentials:
        if settings.AUTH_REQUIRED:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Authentication credentials required.",
                headers={"WWW-Authenticate": "Bearer"},
            )
        return AuthContext(username="analyst", role="analyst", authenticated=False)

    token = credentials.credentials
    try:
        payload = jwt.decode(
            token, settings.SECRET_KEY, algorithms=[settings.ALGORITHM]
        )
        subject = payload.get("sub")
        role = payload.get("role", "analyst")
        if not subject:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid authentication token payload.",
                headers={"WWW-Authenticate": "Bearer"},
            )
        return AuthContext(username=str(subject), role=str(role), authenticated=True)
    except JWTError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=f"Invalid or expired authentication token: {exc}",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc
