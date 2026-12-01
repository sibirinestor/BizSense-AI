"""Configuration des logs structurés JSON pour BizSense AI.

Objectifs :
- un enregistrement JSON par ligne sur stdout, collectable par l'hébergeur ;
- un request_id injecté automatiquement depuis le ContextVar de requête ;
- une rédaction défensive des valeurs sensibles dans les champs de log.

Les logs techniques ne remplacent pas l'audit métier (table AuditLog).
"""

from __future__ import annotations

import json
import logging
import re
from datetime import datetime, timezone
from typing import Any

from app.core.request_context import get_request_id

# Clés dont la valeur ne doit jamais être journalisée en clair.
_SENSITIVE_KEY_RE = re.compile(
    r"(?i)"
    r"(authorization|cookie|set-cookie|password|passwd|secret|token|api[_-]?key|"
    r"otp|verification_code|access_token|refresh_token|bearer|credential|private_key)"
)
# Champs de contenu privé ou financier : jamais journalisés, même en debug.
_OMITTED_KEY_RE = re.compile(
    r"(?i)^("
    r"body|raw_body|body_text|payload|raw_payload|content|text|message_text|"
    r"transcription|transcription_text|audio|media|phone|phone_number|customer_name|"
    r"client_name|amount|amounts|balance|balances|montant|solde"
    r")$"
)
# Heuristiques de valeurs sensibles dans des messages libres.
_SENSITIVE_VALUE_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"\bBearer\s+[A-Za-z0-9\-._~+/]+=*", re.I), "Bearer [REDACTED]"),
    (re.compile(r"\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9._-]{10,}\.[A-Za-z0-9._-]{10,}\b"), "[REDACTED_JWT]"),
    (re.compile(r"\b(?:\+?228|228)?\s?(?:9\d|7\d)\s?\d{2}\s?\d{2}\s?\d{2}\b"), "[REDACTED_PHONE]"),
    (re.compile(r"\b(?:password|passwd|secret|token|api[_-]?key)\s*[=:]\s*\S+", re.I), "[REDACTED_SECRET]"),
)

_RESERVED_ATTRS = {
    "args",
    "asctime",
    "created",
    "exc_info",
    "exc_text",
    "filename",
    "funcName",
    "levelname",
    "levelno",
    "lineno",
    "module",
    "msecs",
    "message",
    "msg",
    "name",
    "pathname",
    "process",
    "processName",
    "relativeCreated",
    "stack_info",
    "thread",
    "threadName",
    "taskName",
}


def _is_sensitive_key(key: str) -> bool:
    return bool(_SENSITIVE_KEY_RE.search(key))


def redact_value(key: str | None, value: Any, *, _depth: int = 0) -> Any:
    """Rédaction défensive : masque les secrets, borne la taille, évite la récursion."""
    if key and _is_sensitive_key(key):
        return "[REDACTED]"
    if key and _OMITTED_KEY_RE.match(key):
        return "[OMITTED]"
    if _depth > 4:
        return "[REDACTED_DEPTH]"
    if value is None or isinstance(value, (bool, int, float)):
        return value
    if isinstance(value, str):
        redacted = value
        for pattern, replacement in _SENSITIVE_VALUE_PATTERNS:
            redacted = pattern.sub(replacement, redacted)
        if len(redacted) > 500:
            return redacted[:500] + "…[TRUNCATED]"
        return redacted
    if isinstance(value, dict):
        return {str(k): redact_value(str(k), v, _depth=_depth + 1) for k, v in list(value.items())[:50]}
    if isinstance(value, (list, tuple, set)):
        items = [redact_value(key, v, _depth=_depth + 1) for v in list(value)[:50]]
        if len(value) > 50:
            items.append("[TRUNCATED]")
        return items
    if isinstance(value, bytes):
        return f"[bytes:{len(value)}]"
    return redact_value(key, str(value), _depth=_depth + 1)


class RequestIdFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        if not getattr(record, "request_id", None):
            record.request_id = get_request_id()
        return True


class JsonFormatter(logging.Formatter):
    def __init__(self, *, service: str, environment: str) -> None:
        super().__init__()
        self.service = service
        self.environment = environment

    def format(self, record: logging.LogRecord) -> str:
        message = record.getMessage()
        payload: dict[str, Any] = {
            "timestamp": datetime.fromtimestamp(record.created, tz=timezone.utc).isoformat(),
            "level": record.levelname,
            "service": self.service,
            "environment": self.environment,
            "logger": record.name,
            "request_id": getattr(record, "request_id", get_request_id()) or "-",
            "event": getattr(record, "event", "log"),
            "message": redact_value("message", message),
        }
        for key, value in record.__dict__.items():
            if key in _RESERVED_ATTRS or key in payload or key.startswith("_"):
                continue
            payload[key] = redact_value(key, value)
        if record.exc_info:
            # La trace peut recopier une valeur de la requête (URL, message
            # d'exception) : elle passe par la même rédaction et reste bornée.
            trace = self.formatException(record.exc_info)
            payload["exception"] = redact_value("exception", trace[:8000])
        if record.stack_info:
            payload["stack_info"] = redact_value(
                "stack_info", self.formatStack(record.stack_info)[:8000]
            )
        return json.dumps(payload, ensure_ascii=False, separators=(",", ":"))


_CONFIGURED = False


def setup_logging(*, service: str = "bizsense-backend", environment: str = "development", level: int = logging.INFO, force: bool = False) -> None:
    """Configure le logging racine en JSON. Idempotent sauf force=True."""
    global _CONFIGURED
    if _CONFIGURED and not force:
        return
    root = logging.getLogger()
    root.setLevel(level)
    handler = logging.StreamHandler()
    handler.setFormatter(JsonFormatter(service=service, environment=environment))
    handler.addFilter(RequestIdFilter())
    # On remplace les handlers installés par uvicorn, mais on conserve ceux de
    # pytest (capture des logs dans les tests).
    root.handlers = [
        existing
        for existing in root.handlers
        if type(existing).__module__.split(".")[0] == "_pytest"
    ]
    root.addHandler(handler)
    # Uvicorn installe ses propres handlers au démarrage : on les retire pour
    # que ses messages passent par le formateur JSON racine. Le log d'accès
    # uvicorn est désactivé, notre middleware le remplace.
    for name in ("uvicorn", "uvicorn.error"):
        uvicorn_logger = logging.getLogger(name)
        uvicorn_logger.handlers = []
        uvicorn_logger.propagate = True
    access_logger = logging.getLogger("uvicorn.access")
    access_logger.handlers = []
    access_logger.propagate = False
    access_logger.setLevel(logging.WARNING)
    # Le client HTTP des tests journalise les URL complètes : inutile et
    # bavard en dehors des tests.
    logging.getLogger("httpx").setLevel(logging.WARNING)
    _CONFIGURED = True
