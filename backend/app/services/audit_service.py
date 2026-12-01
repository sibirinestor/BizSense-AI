from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any

from fastapi import Request
from sqlalchemy.orm import Session

from app.models.audit import AuditLog
from app.models.merchant import User

from app.services.audit_redaction import sanitize_audit_metadata


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def request_metadata(request: Request | None) -> dict[str, str | None]:
    if request is None:
        return {"ip_address": None, "user_agent": None}
    client = getattr(request, "client", None)
    headers = getattr(request, "headers", {}) or {}
    return {
        "ip_address": getattr(client, "host", None) if client else None,
        "user_agent": headers.get("user-agent"),
    }


def record_audit(
    db: Session,
    *,
    action: str,
    resource_type: str,
    resource_id: str | None = None,
    business_id: str | None = None,
    actor: User | None = None,
    actor_role: str | None = None,
    request: Request | None = None,
    status: str = "success",
    metadata: dict[str, Any] | None = None,
) -> AuditLog:
    """Append an audit row to the caller's transaction.

    The row is deliberately added to the current session (not committed here) so
    the financial mutation and its trace succeed or fail atomically.
    """
    meta = request_metadata(request)
    role = actor_role or (actor.role.value if actor is not None and hasattr(actor.role, "value") else str(actor.role) if actor is not None and actor.role else "system")
    # Rédaction défensive à l'écriture : aucune clé sensible ne doit persister
    # dans le journal, même si un appelant transmet des métadonnées brutes.
    sanitized_metadata = sanitize_audit_metadata(metadata or {})
    log = AuditLog(
        business_id=business_id,
        actor_user_id=actor.id if actor is not None else None,
        actor_role=role,
        action=action,
        resource_type=resource_type,
        resource_id=resource_id,
        status=status,
        ip_address=meta["ip_address"],
        user_agent=(meta["user_agent"] or "")[:255] or None,
        metadata_json=json.dumps(sanitized_metadata, ensure_ascii=False, default=str),
        created_at=utcnow(),
    )
    db.add(log)
    db.flush()
    return log
