"""Génère un refresh token Gmail OAuth2 pour ``EMAIL_PROVIDER=gmail``.

Outil **local uniquement**. Le refresh token affiché est un secret durable :
il ne doit jamais être commité, journalisé en production, ni partagé.

Prérequis dans Google Cloud Console :

1. Activer la Gmail API sur le projet.
2. Configurer l'écran de consentement OAuth (type externe), déclarer le scope
   ``https://www.googleapis.com/auth/gmail.send`` et ajouter le compte Gmail
   utilisé comme testeur.
3. Créer un client OAuth de type « Desktop app ».
4. Exporter ``GMAIL_CLIENT_ID`` et ``GMAIL_CLIENT_SECRET`` dans le shell.

Utilisation :

    python -m scripts.gmail_oauth_setup
    python -m scripts.gmail_oauth_setup --port 8765

Le script ouvre un serveur loopback sur ``127.0.0.1``, affiche une URL
d'autorisation, puis échange le code contre un refresh token. Seul le refresh
token est affiché : ni le client secret, ni le code d'autorisation.
"""

from __future__ import annotations

import argparse
import os
import secrets
import sys
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, urlencode, urlparse

import httpx

AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
SCOPE = "https://www.googleapis.com/auth/gmail.send"


class _CallbackHandler(BaseHTTPRequestHandler):
    params: dict[str, list[str]] = {}

    def do_GET(self) -> None:  # noqa: N802 - API imposée par BaseHTTPRequestHandler
        parsed = urlparse(self.path)
        type(self).params = parse_qs(parsed.query)
        body = (
            "<html><body><h1>Autorisation reçue</h1>"
            "<p>Vous pouvez fermer cet onglet et revenir au terminal.</p>"
            "</body></html>"
        ).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args) -> None:
        # Ne pas journaliser l'URL de callback : elle contient le code.
        return


def _build_auth_url(*, client_id: str, redirect_uri: str, state: str) -> str:
    query = urlencode(
        {
            "client_id": client_id,
            "redirect_uri": redirect_uri,
            "response_type": "code",
            "scope": SCOPE,
            "access_type": "offline",
            "prompt": "consent",
            "include_granted_scopes": "true",
            "state": state,
        }
    )
    return f"{AUTH_URL}?{query}"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--timeout", type=int, default=300)
    args = parser.parse_args()

    client_id = (os.environ.get("GMAIL_CLIENT_ID") or "").strip()
    client_secret = (os.environ.get("GMAIL_CLIENT_SECRET") or "").strip()
    if not client_id or not client_secret:
        print(
            "GMAIL_CLIENT_ID et GMAIL_CLIENT_SECRET doivent être définis dans "
            "l'environnement.",
            file=sys.stderr,
        )
        return 2

    redirect_uri = f"http://127.0.0.1:{args.port}/"
    state = secrets.token_urlsafe(32)

    server = HTTPServer(("127.0.0.1", args.port), _CallbackHandler)
    server.timeout = args.timeout

    print("1. Ouvrez cette URL dans le navigateur du compte Gmail concerné :\n")
    print(_build_auth_url(client_id=client_id, redirect_uri=redirect_uri, state=state))
    print("\n2. Autorisez l'accès, puis revenez ici.\n")

    server.handle_request()
    server.server_close()

    params = _CallbackHandler.params
    if params.get("error"):
        print(f"Autorisation refusée : {params['error'][0]}", file=sys.stderr)
        return 1
    if not params.get("state") or not secrets.compare_digest(params["state"][0], state):
        print("État OAuth invalide : requête ignorée.", file=sys.stderr)
        return 1
    code = (params.get("code") or [""])[0]
    if not code:
        print("Aucun code d'autorisation reçu.", file=sys.stderr)
        return 1

    try:
        response = httpx.post(
            TOKEN_URL,
            data={
                "client_id": client_id,
                "client_secret": client_secret,
                "code": code,
                "grant_type": "authorization_code",
                "redirect_uri": redirect_uri,
            },
            headers={"Content-Type": "application/x-www-form-urlencoded"},
            timeout=15.0,
            follow_redirects=False,
        )
    except httpx.HTTPError as exc:
        print(f"Échec réseau : {type(exc).__name__}", file=sys.stderr)
        return 1

    if not 200 <= response.status_code < 300:
        try:
            error = response.json().get("error", "unknown")
        except ValueError:
            error = "unknown"
        print(
            f"Google a refusé l'échange (status={response.status_code}, error={error}).",
            file=sys.stderr,
        )
        return 1

    try:
        payload = response.json()
    except ValueError:
        payload = {}
    refresh_token = payload.get("refresh_token") if isinstance(payload, dict) else None
    if not refresh_token:
        print(
            "Aucun refresh_token retourné. Révoquez l'accès de l'application puis "
            "relancez avec prompt=consent.",
            file=sys.stderr,
        )
        return 1

    print("3. Refresh token obtenu. Collez-le dans GMAIL_REFRESH_TOKEN sur Render.")
    print("   Ne le commitez jamais et ne le partagez pas.\n")
    print(refresh_token)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
