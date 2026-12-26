import hashlib
import hmac
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any, Literal

import jwt
from pwdlib import PasswordHash

from app.local_settings import JWT_SECRET_KEY

_password_hasher = PasswordHash.recommended()

Scope = Literal[
    "products:read",
    "products:write",
    "products:delete",
    "users:manage",
]

OAUTH_SCOPES = {
    "products:read": "Read products",
    "products:write": "Create and update products",
    "products:delete": "Delete products",
    "users:manage": "Manage user roles",
}

ROLE_SCOPES = {
    "user": frozenset({"products:read", "products:write"}),
    "admin": frozenset(OAUTH_SCOPES),
}

ACCESS_TOKEN_MINUTES = 15
REFRESH_TOKEN_DAYS = 7


def hash_password(password: str) -> str:
    return _password_hasher.hash(password)


def verify_password(password: str, hashed_password: str) -> bool:
    return _password_hasher.verify(password, hashed_password)


def create_token(
    user_id: int,
    token_type: str,
    lifetime: timedelta,
    scopes: set[str] | frozenset[str] = frozenset(),
) -> str:
    now = datetime.now(timezone.utc)
    claims = {
        "sub": str(user_id),
        "type": token_type,
        "iat": now,
        "exp": now + lifetime,
        "jti": secrets.token_urlsafe(16),
        "scopes": sorted(scopes),
    }
    return jwt.encode(claims, JWT_SECRET_KEY, algorithm="HS256")


def decode_token(token: str) -> dict[str, Any]:
    return jwt.decode(token, JWT_SECRET_KEY, algorithms=["HS256"])


def create_token_pair(
    user_id: int,
    scopes: set[str] | frozenset[str],
) -> tuple[str, str]:
    access_token = create_token(
        user_id,
        "access",
        timedelta(minutes=ACCESS_TOKEN_MINUTES),
        scopes,
    )
    refresh_token = create_token(
        user_id,
        "refresh",
        timedelta(days=REFRESH_TOKEN_DAYS),
        scopes,
    )
    return access_token, refresh_token


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def verify_token_hash(token: str, expected_hash: str) -> bool:
    return hmac.compare_digest(hash_token(token), expected_hash)


def create_api_key() -> str:
    return f"pk_{secrets.token_urlsafe(32)}"


def hash_api_key(api_key: str) -> str:
    return hash_token(api_key)
