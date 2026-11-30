"""Contexte de requête pour corréler logs et réponses HTTP.

Le request_id est stocké dans un ContextVar : il est disponible dans tout le
code exécuté pendant la requête, sans paramètre supplémentaire, et il est isolé
entre requêtes concurrentes.
"""

from __future__ import annotations

import re
import uuid
from contextvars import ContextVar, Token

REQUEST_ID_HEADER = "X-Request-ID"
_REQUEST_ID_RE = re.compile(r"^[A-Za-z0-9._-]{8,64}$")

_request_id_var: ContextVar[str] = ContextVar("request_id", default="-")


def generate_request_id() -> str:
    return uuid.uuid4().hex


def sanitize_request_id(value: str | None) -> str:
    """Accepte un identifiant entrant seulement s'il est sûr et borné."""
    if value is None:
        return generate_request_id()
    candidate = value.strip()
    if not _REQUEST_ID_RE.fullmatch(candidate):
        return generate_request_id()
    return candidate


def get_request_id() -> str:
    return _request_id_var.get()


def set_request_id(request_id: str) -> Token[str]:
    return _request_id_var.set(request_id)


def reset_request_id(token: Token[str]) -> None:
    _request_id_var.reset(token)
