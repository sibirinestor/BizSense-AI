import hashlib
from datetime import datetime, timedelta, timezone
from typing import Any
from uuid import uuid4

import bcrypt
import jwt

from app.core.config import get_settings

JWT_ALGORITHM = "HS256"
MAX_ACCESS_TOKEN_EXPIRE_MINUTES = 60 * 24
MIN_ACCESS_TOKEN_EXPIRE_MINUTES = 1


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


def _access_token_expire_minutes(value: int | None) -> int:
    """Durée entre 1 minute et 24 h, sans configuration indéfinie."""
    try:
        minutes = int(value) if value is not None else get_settings().auth_access_token_expire_minutes
    except (TypeError, ValueError):
        minutes = get_settings().auth_access_token_expire_minutes
    return max(MIN_ACCESS_TOKEN_EXPIRE_MINUTES, min(int(minutes), MAX_ACCESS_TOKEN_EXPIRE_MINUTES))


def create_access_token(
    *,
    subject: str,
    expires_minutes: int | None = None,
    hashed_password: str | None = None,
    version: int = 0,
) -> tuple[str, int]:
    settings = get_settings()
    expires = _access_token_expire_minutes(expires_minutes)
    now = datetime.now(timezone.utc)
    expire = now + timedelta(minutes=expires)
    payload: dict[str, Any] = {
        "sub": subject,
        "iat": int(now.timestamp()),
        "exp": int(expire.timestamp()),
        "type": "access",
        "ver": max(0, int(version)),
        "jti": uuid4().hex,
    }
    if hashed_password is not None:
        payload["pwd"] = password_fingerprint(hashed_password)
    token = jwt.encode(payload, settings.auth_secret_key, algorithm=settings.auth_algorithm or JWT_ALGORITHM)
    return token, expires * 60


def create_admin_access_token(
    *,
    subject: str,
    version: int,
    hashed_password: str | None = None,
    expires_minutes: int | None = None,
) -> tuple[str, int]:
    """Jetons de l’espace administration : type dédié et version de session.

    Un token commerçant (type `access`) n’est jamais accepté sur une route admin,
    et réciproquement. La version est comparée à `users.admin_token_version`
    pour révoquer toutes les sessions existantes en une seule écriture.
    """
    settings = get_settings()
    configured = (
        settings.admin_access_token_expire_minutes
        if expires_minutes is None
        else expires_minutes
    )
    expires = _access_token_expire_minutes(configured)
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
    token = jwt.encode(payload, settings.auth_secret_key, algorithm=settings.auth_algorithm or JWT_ALGORITHM)
    return token, expires * 60


def _create_restricted_admin_token(subject: str, token_type: str, minutes: int) -> str:
    settings = get_settings()
    now = datetime.now(timezone.utc)
    payload = {
        "sub": subject,
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(minutes=max(1, int(minutes)))).timestamp()),
        "type": token_type,
        "jti": uuid4().hex,
    }
    return jwt.encode(payload, settings.auth_secret_key, algorithm=settings.auth_algorithm or JWT_ALGORITHM)


def create_admin_enrollment_token(subject: str) -> tuple[str, int]:
    """Jeton restreint délivré après mot de passe valide, avant l'enrôlement MFA.

    Il ne donne accès qu'à la configuration MFA : jamais aux routes
    d'administration. Sa durée de vie est courte et il n'est pas révocable
    individuellement, d'où l'usage unique implicite par l'activation.
    """
    settings = get_settings()
    minutes = max(1, int(settings.admin_mfa_enrollment_ttl_minutes))
    return _create_restricted_admin_token(subject, "admin_mfa_enrollment", minutes), minutes * 60


def create_admin_mfa_activation_token(subject: str) -> tuple[str, int]:
    """Jeton de finalisation d'une configuration/rotation MFA."""
    settings = get_settings()
    minutes = max(1, int(settings.admin_mfa_activation_ttl_minutes))
    return _create_restricted_admin_token(subject, "admin_mfa_activation", minutes), minutes * 60


def _decode_restricted_admin_token(token: str, expected_type: str) -> dict[str, Any]:
    settings = get_settings()
    try:
        payload = jwt.decode(
            token,
            settings.auth_secret_key,
            algorithms=[settings.auth_algorithm or JWT_ALGORITHM],
            options={"require": ["sub", "exp", "iat", "type", "jti"]},
        )
    except jwt.ExpiredSignatureError as exc:
        raise AuthError("Token expired") from exc
    except jwt.InvalidTokenError as exc:
        raise AuthError("Invalid token") from exc
    if payload.get("type") != expected_type:
        raise AuthError("Invalid token type")
    sub = payload.get("sub")
    if not isinstance(sub, str) or not sub:
        raise AuthError("Invalid token subject")
    if not isinstance(payload.get("jti"), str) or not payload["jti"]:
        raise AuthError("Invalid token identifier")
    return payload


def decode_admin_enrollment_token(token: str) -> dict[str, Any]:
    return _decode_restricted_admin_token(token, "admin_mfa_enrollment")


def decode_admin_mfa_activation_token(token: str) -> dict[str, Any]:
    return _decode_restricted_admin_token(token, "admin_mfa_activation")


def decode_admin_access_token(token: str) -> dict[str, Any]:
    settings = get_settings()
    try:
        payload = jwt.decode(
            token,
            settings.auth_secret_key,
            algorithms=[settings.auth_algorithm or JWT_ALGORITHM],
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
            algorithms=[settings.auth_algorithm or JWT_ALGORITHM],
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
