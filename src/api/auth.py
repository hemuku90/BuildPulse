"""JWT authentication and RBAC for the API."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import bcrypt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jose import JWTError, jwt

from src.config import settings
from src.models.schemas import TokenPayload, User

ALGORITHM = "HS256"

security = HTTPBearer(auto_error=False)


def _hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode()


# In production, replace with database-backed user store
_USERS_DB: dict[str, dict] = {
    "admin": {
        "username": "admin",
        "hashed_password": _hash_password("changeme"),
        "email": "admin@example.com",
        "full_name": "Admin User",
        "scopes": ["read", "write", "admin"],
        "disabled": False,
    },
}


def create_access_token(
    subject: str, scopes: list[str], expires_delta: timedelta | None = None
) -> str:
    expire = datetime.now(timezone.utc) + (
        expires_delta or timedelta(minutes=settings.api.access_token_expire_minutes)
    )
    payload = {"sub": subject, "exp": expire, "scopes": scopes}
    return jwt.encode(payload, settings.api.secret_key, algorithm=ALGORITHM)


def verify_password(plain_password: str, hashed_password: str) -> bool:
    return bcrypt.checkpw(plain_password.encode(), hashed_password.encode())


def authenticate_user(username: str, password: str) -> User | None:
    user_data = _USERS_DB.get(username)
    if not user_data:
        return None
    if not verify_password(password, user_data["hashed_password"]):
        return None
    return User(
        username=user_data["username"],
        email=user_data["email"],
        full_name=user_data["full_name"],
        scopes=user_data["scopes"],
        disabled=user_data["disabled"],
    )


async def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(security),
) -> User:
    if credentials is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Not authenticated",
            headers={"WWW-Authenticate": "Bearer"},
        )

    try:
        payload = jwt.decode(
            credentials.credentials,
            settings.api.secret_key,
            algorithms=[ALGORITHM],
        )
        token_data = TokenPayload(
            sub=payload["sub"],
            exp=datetime.fromtimestamp(payload["exp"], tz=timezone.utc),
            scopes=payload.get("scopes", []),
        )
    except JWTError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid token",
        )

    user_data = _USERS_DB.get(token_data.sub)
    if not user_data:
        raise HTTPException(status_code=404, detail="User not found")

    return User(**{k: v for k, v in user_data.items() if k != "hashed_password"})


def require_scope(required: str):
    """Dependency factory for RBAC scope checks."""

    async def check_scope(user: User = Depends(get_current_user)) -> User:
        if required not in user.scopes:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Scope '{required}' required",
            )
        return user

    return check_scope
