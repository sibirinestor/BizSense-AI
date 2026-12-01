"""Observabilité minimale : request ID, logs d'accès, erreurs tracées.

Trois briques, sans dépendance externe :

1. ``RequestObservabilityMiddleware`` génère (ou accepte) un ``X-Request-ID``,
   le place dans un ContextVar, journalise chaque requête en JSON et renvoie
   l'identifiant dans la réponse.
2. Un gestionnaire d'exceptions non gérées répond avec un message générique
   et le ``request_id``, sans jamais exposer la trace au client.
3. Un gestionnaire de validation retire les valeurs refusées (``input``) et le
   contexte d'erreur, qui pouvaient recopier un mot de passe ou un jeton.
"""

from __future__ import annotations

import logging
import re
import time
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.core.request_context import (
    REQUEST_ID_HEADER,
    get_request_id,
    reset_request_id,
    sanitize_request_id,
    set_request_id,
)

logger = logging.getLogger("bizsense.access")

_UUID_RE = re.compile(
    r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}"
)
_LONG_TOKEN_RE = re.compile(r"[A-Za-z0-9._-]{16,}")


def _fallback_route(path: str) -> str:
    """Route normalisée quand aucun template n'est disponible (404, 405...).

    Les identifiants variables sont remplacés pour éviter d'écrire un UUID, un
    jeton ou un numéro dans les logs, et pour garder une cardinalité stable.
    """
    normalized = _UUID_RE.sub("{id}", path)
    normalized = _LONG_TOKEN_RE.sub("{id}", normalized)
    return normalized[:120]


def _route_template(scope: Scope) -> str:
    route = scope.get("route")
    template = getattr(route, "path", None)
    if isinstance(template, str) and template:
        return template
    raw_path = scope.get("path") or ""
    return _fallback_route(raw_path)


class RequestObservabilityMiddleware:
    """Middleware ASGI pur : request ID, log d'accès et erreur non gérée."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        headers = dict(scope.get("headers") or [])
        inbound = headers.get(REQUEST_ID_HEADER.lower().encode("latin-1"))
        request_id = sanitize_request_id(
            inbound.decode("latin-1") if inbound else None
        )
        token = set_request_id(request_id)
        started = time.perf_counter()
        status_holder = {"status": 500}

        async def send_with_request_id(message: Message) -> None:
            if message["type"] == "http.response.start":
                status_holder["status"] = message["status"]
                raw_headers = list(message.get("headers") or [])
                raw_headers.append(
                    (REQUEST_ID_HEADER.lower().encode("latin-1"), request_id.encode("latin-1"))
                )
                message = {**message, "headers": raw_headers}
            await send(message)

        try:
            await self.app(scope, receive, send_with_request_id)
        except Exception as exc:  # noqa: BLE001 - filet de sécurité global
            duration_ms = round((time.perf_counter() - started) * 1000, 2)
            route = _route_template(scope)
            logger.error(
                "Unhandled exception",
                exc_info=exc,
                extra={
                    "event": "http_error",
                    "method": scope.get("method"),
                    "route": route,
                    "status": 500,
                    "duration_ms": duration_ms,
                    "error_type": type(exc).__name__,
                    "request_id": request_id,
                },
            )
            response = JSONResponse(
                status_code=500,
                content={
                    "detail": "Internal server error",
                    "request_id": request_id,
                },
                headers={REQUEST_ID_HEADER: request_id},
            )
            await response(scope, receive, send)
        else:
            duration_ms = round((time.perf_counter() - started) * 1000, 2)
            status = status_holder["status"]
            level = (
                logging.ERROR
                if status >= 500
                else logging.WARNING
                if status >= 400
                else logging.INFO
            )
            logger.log(
                level,
                "HTTP request",
                extra={
                    "event": "http_request",
                    "method": scope.get("method"),
                    "route": _route_template(scope),
                    "status": status,
                    "duration_ms": duration_ms,
                    "request_id": request_id,
                },
            )
        finally:
            reset_request_id(token)


def install_observability(app: FastAPI) -> None:
    """Branche le middleware et les gestionnaires d'erreurs globaux."""
    app.add_middleware(RequestObservabilityMiddleware)

    @app.exception_handler(RequestValidationError)
    async def _validation_error_handler(  # noqa: ANN202 - signature FastAPI
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        # On conserve type/loc/msg, utiles au client, mais jamais la valeur
        # refusée ni le contexte : un mot de passe ou un jeton ne doit pas
        # revenir dans la réponse d'erreur ni dans les logs.
        details: list[dict[str, Any]] = []
        for error in exc.errors():
            details.append(
                {
                    "type": error.get("type"),
                    "loc": list(error.get("loc") or ()),
                    "msg": error.get("msg"),
                }
            )
        return JSONResponse(
            status_code=422,
            content={"detail": details, "request_id": get_request_id()},
        )
