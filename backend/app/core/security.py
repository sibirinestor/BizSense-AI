import hashlib
from datetime import datetime, timedelta, timezone
from typing import Any
from uuid import uuid4

import bcrypt
import jwt

from app.core.config import get_settings


class AuthError(Exception):
    """Raised when a token is invalid or expired."""


def hash_password(password: str) -> str:
    password_bytes = password.encode("utf-8")
    salt = bcrypt.gensalt()
    return bcrypt.hashpw(password_bytes, salt).decode("utf-8")


def verify_password(password: str, hashed_password: str) -> bool:
    try:
        return bcrypt.checkpw(password.encode("utf-8"), hashed_password.encode("utf-8"))
    except Exception:
        return False


def password_fingerprint(hashed_password: str | None) -> str:
    """Empreinte non réversible utilisée pour révoquer les jetons après reset."""
    return hashlib.sha256((hashed_password or "").encode("utf-8")).hexdigest()[:16]


def create_access_token(
    *,
    subject: str,
    expires_minutes: int | None = None,
    hashed_password: str | None = None,
) -> tuple[str, int]:
    settings = get_settings()
    expires = expires_minutes if expires_minutes is not None else settings.auth_access_token_expire_minutes
    now = datetime.now(timezone.utc)
    expire = now + timedelta(minutes=expires)
    payload: dict[str, Any] = {
        "sub": subject,
        "iat": int(now.timestamp()),
        "exp": int(expire.timestamp()),
        "type": "access",
    }
    if hashed_password is not None:
        payload["pwd"] = password_fingerprint(hashed_password)
    token = jwt.encode(payload, settings.auth_secret_key, algorithm=settings.auth_algorithm)
    return token, expires * 60


def create_admin_access_token(
    *,
    subject: str,
    version: int,
    hashed_password: str | None = None,
) -> tuple[str, int]:
    """Jetons de l’espace administration : type dédié et version de session.

    Un token commerçant (type `access`) n’est jamais accepté sur une route admin,
    et réciproquement. La version est comparée à `users.admin_token_version`
    pour révoquer toutes les sessions existantes en une seule écriture.
    """
    settings = get_settings()
    expires = settings.auth_access_token_expire_minutes
    now = datetime.now(timezone.utc)
    expire = now + timedelta(minutes=expires)
    payload: dict[str, Any] = {
        "sub": subject,
        "iat": int(now.timestamp()),
        "exp": int(expire.timestamp()),
        "type": "admin_access",
        "ver": int(version),
        "jti": uuid4().hex,
    }
    if hashed_password is not None:
        payload["pwd"] = password_fingerprint(hashed_password)
    token = jwt.encode(payload, settings.auth_secret_key, algorithm=settings.auth_algorithm)
    return token, expires * 60


def decode_admin_access_token(token: str) -> dict[str, Any]:
    settings = get_settings()
    try:
        payload = jwt.decode(
            token,
            settings.auth_secret_key,
            algorithms=[settings.auth_algorithm],
            options={"require": ["sub", "exp", "iat", "type", "ver", "jti"]},
        )
    except jwt.ExpiredSignatureError as exc:
        raise AuthError("Token expired") from exc
    except jwt.InvalidTokenError as exc:
        raise AuthError("Invalid token") from exc
    if payload.get("type") != "admin_access":
        raise AuthError("Invalid token type")
    version = payload.get("ver")
    if not isinstance(version, int) or isinstance(version, bool):
        raise AuthError("Invalid token version")
    if not isinstance(payload.get("jti"), str) or not payload["jti"]:
        raise AuthError("Invalid token identifier")
    sub = payload.get("sub")
    if not isinstance(sub, str) or not sub:
        raise AuthError("Invalid token subject")
    return payload


def decode_access_token(token: str) -> dict[str, Any]:
    settings = get_settings()
    try:
        payload = jwt.decode(
            token,
            settings.auth_secret_key,
            algorithms=[settings.auth_algorithm],
            options={"require": ["sub", "exp", "iat", "type"]},
        )
    except jwt.ExpiredSignatureError as exc:
        raise AuthError("Token expired") from exc
    except jwt.InvalidTokenError as exc:
        raise AuthError("Invalid token") from exc
    if payload.get("type") != "access":
        raise AuthError("Invalid token type")
    sub = payload.get("sub")
    if not isinstance(sub, str) or not sub:
        raise AuthError("Invalid token subject")
    return payload
