from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Annotated

import jwt
from fastapi import Depends, HTTPException, Security, status
from fastapi.security import APIKeyHeader, OAuth2PasswordBearer, SecurityScopes
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_session
from app.models import APIKey, User
from app.security import (
    OAUTH_SCOPES,
    ROLE_SCOPES,
    decode_token,
    hash_api_key,
)

oauth2_scheme = OAuth2PasswordBearer(
    tokenUrl="/api/v1/auth/token",
    scopes=OAUTH_SCOPES,
    auto_error=False,
)
api_key_scheme = APIKeyHeader(name="X-API-Key", auto_error=False)


@dataclass
class CurrentPrincipal:
    user: User
    scopes: frozenset[str]


def get_current_principal(
    security_scopes: SecurityScopes,
    token: Annotated[str | None, Depends(oauth2_scheme)],
    api_key: Annotated[str | None, Security(api_key_scheme)],
    session: Annotated[Session, Depends(get_session)],
) -> CurrentPrincipal:
    if token is None and api_key is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required",
            headers={"WWW-Authenticate": "Bearer"},
        )
    if token is not None and api_key is not None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Send either a bearer token or an API key, not both",
        )

    if token is not None:
        try:
            claims = decode_token(token)
            if claims.get("type") != "access":
                raise jwt.InvalidTokenError("Not an access token")
            user_id = int(claims["sub"])
            token_scopes = claims.get("scopes", [])
            if not isinstance(token_scopes, list) or not all(
                isinstance(scope, str) for scope in token_scopes
            ):
                raise jwt.InvalidTokenError("Invalid scopes")
        except (jwt.InvalidTokenError, KeyError, TypeError, ValueError):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid or expired access token",
                headers={"WWW-Authenticate": "Bearer"},
            ) from None

        user = session.get(User, user_id)
        granted_scopes = set(token_scopes)
    else:
        api_key_record = session.scalar(
            select(APIKey).where(APIKey.key_hash == hash_api_key(api_key))
        )
        if (
            api_key_record is None
            or api_key_record.revoked_at is not None
            or (
                api_key_record.expires_at is not None
                and (
                    api_key_record.expires_at.replace(tzinfo=timezone.utc)
                    if api_key_record.expires_at.tzinfo is None
                    else api_key_record.expires_at
                )
                <= datetime.now(timezone.utc)
            )
        ):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid, expired, or revoked API key",
                headers={"WWW-Authenticate": "Bearer"},
            )
        user = session.get(User, api_key_record.user_id)
        granted_scopes = set(api_key_record.scopes)

    if user is None or not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User is unavailable",
            headers={"WWW-Authenticate": "Bearer"},
        )

    role_scopes = ROLE_SCOPES.get(user.role)
    if role_scopes is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="User role is not recognized",
        )

    effective_scopes = frozenset(granted_scopes & role_scopes)
    missing_scopes = set(security_scopes.scopes) - effective_scopes
    if missing_scopes:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Missing required scope(s): {', '.join(sorted(missing_scopes))}",
        )

    return CurrentPrincipal(user=user, scopes=effective_scopes)
