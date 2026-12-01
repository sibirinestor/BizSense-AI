"""Cookies de session HttpOnly et protection CSRF double soumission.

Le navigateur ne manipule plus de jeton : la session vit dans un cookie
``HttpOnly``. Un cookie CSRF lisible, non secret, accompagne chaque session et
doit être recopié dans l'en-tête ``X-CSRF-Token`` pour toute requête mutante
authentifiée par cookie. Un client API peut continuer à utiliser ``Bearer``.
"""

from __future__ import annotations

import hmac
import secrets

from fastapi import Request, Response

from app.core.config import LOCAL_ENVS, get_settings

SESSION_COOKIE = "bizsense_session"
ADMIN_SESSION_COOKIE = "bizsense_admin_session"
CSRF_COOKIE = "bizsense_csrf"
ADMIN_CSRF_COOKIE = "bizsense_admin_csrf"
SESSION_PRESENCE_COOKIE = "bizsense_session_present"
ADMIN_SESSION_PRESENCE_COOKIE = "bizsense_admin_session_present"
CSRF_HEADER = "X-CSRF-Token"
COOKIE_MODE_HEADER = "X-BizSense-Session-Mode"
SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS", "TRACE"})


def cookie_mode(request: Request | None) -> bool:
    if request is None:
        return False
    return request.headers.get(COOKIE_MODE_HEADER, "").strip().lower() == "cookie"


def session_cookie_name(admin: bool) -> str:
    return ADMIN_SESSION_COOKIE if admin else SESSION_COOKIE


def csrf_cookie_name(admin: bool) -> str:
    return ADMIN_CSRF_COOKIE if admin else CSRF_COOKIE


def presence_cookie_name(admin: bool) -> str:
    return ADMIN_SESSION_PRESENCE_COOKIE if admin else SESSION_PRESENCE_COOKIE


def _secure_cookies() -> bool:
    env = (get_settings().app_env or "").strip().lower()
    return env not in LOCAL_ENVS


def set_session_cookies(
    response: Response,
    *,
    token: str,
    expires_in: int,
    admin: bool = False,
) -> str:
    """Pose le cookie de session et retourne le jeton CSRF associé."""
    max_age = max(1, int(expires_in))
    secure = _secure_cookies()
    csrf_token = secrets.token_urlsafe(32)
    response.set_cookie(
        session_cookie_name(admin),
        token,
        max_age=max_age,
        httponly=True,
        secure=secure,
        samesite="lax",
        path="/",
    )
    response.set_cookie(
        csrf_cookie_name(admin),
        csrf_token,
        max_age=max_age,
        httponly=False,
        secure=secure,
        samesite="lax",
        path="/",
    )
    response.set_cookie(
        presence_cookie_name(admin),
        "1",
        max_age=max_age,
        httponly=False,
        secure=secure,
        samesite="lax",
        path="/",
    )
    return csrf_token


def clear_session_cookies(response: Response, *, admin: bool = False) -> None:
    for name in (
        session_cookie_name(admin),
        csrf_cookie_name(admin),
        presence_cookie_name(admin),
    ):
        response.delete_cookie(
            name, path="/", samesite="lax", httponly=True, secure=_secure_cookies()
        )


def csrf_is_valid(request: Request, *, admin: bool = False) -> bool:
    """Vérifie la double soumission, sans exposer le cookie CSRF en clair."""
    cookie_value = request.cookies.get(csrf_cookie_name(admin)) or ""
    header_value = request.headers.get(CSRF_HEADER) or ""
    if not cookie_value or not header_value:
        return False
    return hmac.compare_digest(cookie_value, header_value)
