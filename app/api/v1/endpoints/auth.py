from datetime import datetime, timezone
from typing import Annotated

import jwt
from fastapi import APIRouter, Depends, HTTPException, Security, status
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.dependencies import CurrentPrincipal, get_current_principal
from app.database import get_session
from app.exceptions import ConflictError
from app.models import APIKey, User
from app.schemas.auth import (
    APIKeyCreate,
    APIKeyCreated,
    APIKeyRead,
    RefreshRequest,
    RoleUpdate,
    TokenResponse,
    UserRead,
    UserRegister,
)
from app.security import (
    ACCESS_TOKEN_MINUTES,
    ROLE_SCOPES,
    create_api_key,
    create_token_pair,
    decode_token,
    hash_api_key,
    hash_password,
    hash_token,
    verify_token_hash,
    verify_password,
)

router = APIRouter(prefix="/auth", tags=["authentication"])


def _invalid_credentials() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Invalid username or password",
        headers={"WWW-Authenticate": "Bearer"},
    )


def _token_response(access_token: str, refresh_token: str) -> TokenResponse:
    return TokenResponse(
        access_token=access_token,
        refresh_token=refresh_token,
        expires_in=ACCESS_TOKEN_MINUTES * 60,
    )


@router.post("/register", status_code=status.HTTP_201_CREATED, response_model=UserRead)
def register_user(
    registration: UserRegister,
    session: Annotated[Session, Depends(get_session)],
):
    with session.begin():
        existing_user = session.scalar(
            select(User).where(User.username == registration.username)
        )
        if existing_user is not None:
            raise ConflictError("Username is already registered")

        user = User(
            username=registration.username,
            hashed_password=hash_password(registration.password),
        )
        session.add(user)
        session.flush()
        response = UserRead.model_validate(user)

    return response


@router.post("/token", response_model=TokenResponse)
def login(
    form: Annotated[OAuth2PasswordRequestForm, Depends()],
    session: Annotated[Session, Depends(get_session)],
):
    with session.begin():
        user = session.scalar(select(User).where(User.username == form.username))
        if (
            user is None
            or not user.is_active
            or not verify_password(form.password, user.hashed_password)
        ):
            raise _invalid_credentials()

        available_scopes = ROLE_SCOPES.get(user.role)
        if available_scopes is None:
            raise _invalid_credentials()

        requested_scopes = set(form.scopes) if form.scopes else set(available_scopes)
        if not requested_scopes.issubset(available_scopes):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Requested scopes are not available to this role",
            )

        access_token, refresh_token = create_token_pair(user.id, requested_scopes)
        user.refresh_token_hash = hash_token(refresh_token)

    return _token_response(access_token, refresh_token)


@router.post("/refresh", response_model=TokenResponse)
def refresh_tokens(
    request: RefreshRequest,
    session: Annotated[Session, Depends(get_session)],
):
    try:
        claims = decode_token(request.refresh_token)
        if claims.get("type") != "refresh":
            raise jwt.InvalidTokenError("Not a refresh token")
        user_id = int(claims["sub"])
        refresh_scopes = claims.get("scopes", [])
        if not isinstance(refresh_scopes, list) or not all(
            isinstance(scope, str) for scope in refresh_scopes
        ):
            raise jwt.InvalidTokenError("Invalid scopes")
    except (jwt.InvalidTokenError, KeyError, TypeError, ValueError):
        raise _invalid_credentials() from None

    with session.begin():
        user = session.get(User, user_id)
        if (
            user is None
            or not user.is_active
            or user.refresh_token_hash is None
            or not verify_token_hash(request.refresh_token, user.refresh_token_hash)
        ):
            raise _invalid_credentials()

        role_scopes = ROLE_SCOPES.get(user.role, frozenset())
        scopes = set(refresh_scopes) & role_scopes
        access_token, new_refresh_token = create_token_pair(user.id, scopes)
        user.refresh_token_hash = hash_token(new_refresh_token)

    return _token_response(access_token, new_refresh_token)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(
    request: RefreshRequest,
    session: Annotated[Session, Depends(get_session)],
):
    try:
        claims = decode_token(request.refresh_token)
        if claims.get("type") != "refresh":
            raise jwt.InvalidTokenError("Not a refresh token")
        user_id = int(claims["sub"])
    except (jwt.InvalidTokenError, KeyError, TypeError, ValueError):
        raise _invalid_credentials() from None

    with session.begin():
        user = session.get(User, user_id)
        if (
            user is None
            or user.refresh_token_hash is None
            or not verify_token_hash(request.refresh_token, user.refresh_token_hash)
        ):
            raise _invalid_credentials()
        user.refresh_token_hash = None


@router.get("/me", response_model=UserRead)
def get_me(
    principal: Annotated[CurrentPrincipal, Security(get_current_principal)],
):
    return principal.user


@router.post("/api-keys", status_code=status.HTTP_201_CREATED, response_model=APIKeyCreated)
def create_user_api_key(
    request: APIKeyCreate,
    principal: Annotated[CurrentPrincipal, Security(get_current_principal)],
    session: Annotated[Session, Depends(get_session)],
):
    if not set(request.scopes).issubset(principal.scopes):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="API key scopes must be within your current scopes",
        )

    raw_key = create_api_key()
    api_key = APIKey(
        user_id=principal.user.id,
        name=request.name,
        key_hash=hash_api_key(raw_key),
        scopes=request.scopes,
        expires_at=request.expires_at,
    )
    session.add(api_key)
    session.flush()
    response_data = APIKeyRead.model_validate(api_key).model_dump()
    response = APIKeyCreated(**response_data, api_key=raw_key)
    session.commit()
    return response


@router.get("/api-keys", response_model=list[APIKeyRead])
def list_user_api_keys(
    principal: Annotated[CurrentPrincipal, Security(get_current_principal)],
    session: Annotated[Session, Depends(get_session)],
):
    return session.scalars(
        select(APIKey)
        .where(APIKey.user_id == principal.user.id)
        .order_by(APIKey.id)
    ).all()


@router.delete("/api-keys/{key_id}", status_code=status.HTTP_204_NO_CONTENT)
def revoke_user_api_key(
    key_id: int,
    principal: Annotated[CurrentPrincipal, Security(get_current_principal)],
    session: Annotated[Session, Depends(get_session)],
):
    api_key = session.scalar(
        select(APIKey).where(
            APIKey.id == key_id,
            APIKey.user_id == principal.user.id,
        )
    )
    if api_key is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="API key not found",
        )

    api_key.revoked_at = datetime.now(timezone.utc)
    session.commit()


@router.patch(
    "/users/{user_id}/role",
    response_model=UserRead,
    dependencies=[
        Security(get_current_principal, scopes=["users:manage"]),
    ],
)
def update_user_role(
    user_id: int,
    request: RoleUpdate,
    session: Annotated[Session, Depends(get_session)],
):
    user = session.get(User, user_id)
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="User not found",
        )

    user.role = request.role
    session.commit()
    return user
