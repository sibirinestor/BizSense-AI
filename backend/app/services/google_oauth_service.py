"""Connexion Google via OAuth2 Authorization Code + PKCE.

Le frontend obtient un code d'autorisation, le backend l'échange contre un
jeton d'accès puis lit le profil via l'endpoint userinfo de Google. Aucun
script Google n'est chargé dans la page et le client secret reste côté serveur.

Le code, le verifier PKCE, les jetons et l'e-mail ne sont jamais journalisés.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass

import httpx

from app.core.config import Settings, get_settings

logger = logging.getLogger(__name__)


class GoogleOAuthError(RuntimeError):
    """Échec de connexion Google, sans secret ni donnée personnelle."""

    def __init__(self, message: str = "Google authentication failed.", *, reason: str = "provider_error"):
        super().__init__(message)
        self.reason = reason


@dataclass(frozen=True)
class GoogleIdentity:
    email: str
    email_verified: bool
    name: str
    subject: str


def google_oauth_configured(settings: Settings | None = None) -> bool:
    """Vrai seulement si les trois réglages indispensables sont présents."""
    cfg = settings or get_settings()
    return all(
        (getattr(cfg, name, "") or "").strip()
        for name in (
            "google_oauth_client_id",
            "google_oauth_client_secret",
            "google_oauth_redirect_uri",
        )
    )


def _error_code(response: httpx.Response) -> str:
    """Code d'erreur court, sans description fournisseur ni secret."""
    try:
        payload = response.json()
    except ValueError:
        return ""
    if not isinstance(payload, dict):
        return ""
    error = payload.get("error")
    if isinstance(error, str):
        return error[:64]
    if isinstance(error, dict):
        status = error.get("status") or error.get("code")
        return str(status)[:64] if status is not None else ""
    return ""


def _email_verified(value) -> bool:
    if value is True:
        return True
    return str(value).strip().lower() == "true"


def exchange_code_for_identity(
    *,
    code: str,
    code_verifier: str,
    redirect_uri: str,
    settings: Settings | None = None,
) -> GoogleIdentity:
    """Échange le code OAuth puis retourne l'identité Google vérifiée.

    Lève ``GoogleOAuthError`` avec un motif court (``token_rejected``,
    ``email_not_verified``, etc.) pour que l'appelant puisse auditer sans
    exposer de secret.
    """
    cfg = settings or get_settings()
    if not google_oauth_configured(cfg):
        raise GoogleOAuthError(reason="not_configured")

    timeout = float(getattr(cfg, "google_oauth_timeout_seconds", 10.0) or 10.0)
    token_url = (
        getattr(cfg, "google_oauth_token_url", "") or "https://oauth2.googleapis.com/token"
    ).strip()
    userinfo_url = (
        getattr(cfg, "google_oauth_userinfo_url", "")
        or "https://www.googleapis.com/oauth2/v3/userinfo"
    ).strip()

    try:
        token_response = httpx.post(
            token_url,
            data={
                "client_id": cfg.google_oauth_client_id.strip(),
                "client_secret": cfg.google_oauth_client_secret.strip(),
                "code": code,
                "code_verifier": code_verifier,
                "redirect_uri": redirect_uri,
                "grant_type": "authorization_code",
            },
            headers={"Content-Type": "application/x-www-form-urlencoded"},
            timeout=timeout,
            follow_redirects=False,
        )
    except httpx.HTTPError as exc:
        logger.warning("Google token request failed (error_type=%s).", type(exc).__name__)
        raise GoogleOAuthError(reason="network_error") from exc

    if not 200 <= token_response.status_code < 300:
        logger.warning(
            "Google token request rejected (status=%s, error=%s).",
            token_response.status_code,
            _error_code(token_response) or "unknown",
        )
        raise GoogleOAuthError(reason="token_rejected")

    try:
        token_payload = token_response.json()
    except ValueError:
        token_payload = None
    access_token = (
        token_payload.get("access_token") if isinstance(token_payload, dict) else None
    )
    if not access_token:
        logger.warning("Google token response did not contain an access token.")
        raise GoogleOAuthError(reason="missing_access_token")

    try:
        userinfo_response = httpx.get(
            userinfo_url,
            headers={"Authorization": f"Bearer {access_token}"},
            timeout=timeout,
            follow_redirects=False,
        )
    except httpx.HTTPError as exc:
        logger.warning("Google userinfo request failed (error_type=%s).", type(exc).__name__)
        raise GoogleOAuthError(reason="network_error") from exc

    if not 200 <= userinfo_response.status_code < 300:
        logger.warning(
            "Google userinfo request rejected (status=%s, error=%s).",
            userinfo_response.status_code,
            _error_code(userinfo_response) or "unknown",
        )
        raise GoogleOAuthError(reason="userinfo_rejected")

    try:
        userinfo = userinfo_response.json()
    except ValueError:
        userinfo = None
    if not isinstance(userinfo, dict):
        raise GoogleOAuthError(reason="invalid_userinfo")

    email = (userinfo.get("email") or "").strip().lower()
    subject = str(userinfo.get("sub") or "").strip()
    name = (userinfo.get("name") or "").strip()[:120]
    if not email or "@" not in email or email.startswith("@") or email.endswith("@") or not subject:
        raise GoogleOAuthError(reason="invalid_userinfo")
    if not _email_verified(userinfo.get("email_verified")):
        logger.warning("Google account email is not verified.")
        raise GoogleOAuthError(reason="email_not_verified")

    return GoogleIdentity(
        email=email,
        email_verified=True,
        name=name,
        subject=subject,
    )
