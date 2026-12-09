from __future__ import annotations

import asyncio
import signal
from datetime import datetime, timezone
from typing import Any, Callable

from sqlalchemy.orm import Session

from app.models.intelligence import NotificationDelivery
from app.services.financial_calendar import business_now
from app.services.notification_orchestrator import (
    DELIVERY_DELIVERED,
    DELIVERY_FAILED,
    DELIVERY_PENDING,
    DELIVERY_PROCESSING,
    process_pending_deliveries,
    recover_stuck_deliveries,
)
from app.services.whatsapp_notification_adapter import build_whatsapp_payload


def build_whatsapp_sender() -> Callable[[Any, str], dict[str, Any]]:
    """Construit l'expéditeur WhatsApp utilisé par le worker.

    Aucun envoi réseau n'a lieu si ``WHATSAPP_PROVIDER`` vaut ``simulated``.
    Si la gateway Baileys est configurée, les notifications partent en texte
    libre via le bot connecté (POST /send) — jamais via un template Meta.
    """

    from app.core.config import get_settings

    _settings = get_settings()
    _gateway_url = (getattr(_settings, "baileys_gateway_url", "") or "").strip()
    if (
        getattr(_settings, "baileys_internal_enabled", False)
        and _gateway_url
        and (_settings.baileys_internal_token or "").strip()
    ):
        from app.messaging.baileys import BaileysGatewayProvider

        _provider = BaileysGatewayProvider(
            base_url=_gateway_url, token=_settings.baileys_internal_token
        )

        def _baileys_sender(notification, recipient):
            payload = build_whatsapp_payload(notification)
            result = asyncio.run(_provider.send_text(recipient, payload["text"]))
            external_id = None
            if isinstance(result, dict):
                external_id = result.get("external_message_id") or result.get("message_id")
            return {"external_message_id": external_id}

        return _baileys_sender

    from app.api.deps import get_messaging_provider

    def sender(notification, recipient):
        provider = get_messaging_provider()
        payload = build_whatsapp_payload(notification)
        send_template = getattr(provider, "send_template", None)
        if payload.get("template_name") and callable(send_template):
            result = asyncio.run(
                send_template(
                    recipient,
                    name=payload["template_name"],
                    language_code="fr",
                )
            )
        else:
            # Fournisseur sans send_template (simulé, hybride, Baileys) :
            # repli sûr sur le texte plein plutôt qu'un AttributeError.
            result = asyncio.run(provider.send_text(recipient, payload["text"]))
        external_id = None
        if isinstance(result, dict):
            external_id = result.get("external_message_id") or result.get("message_id")
            messages = result.get("messages")
            if external_id is None and isinstance(messages, list) and messages:
                first = messages[0]
                if isinstance(first, dict):
                    external_id = first.get("id")
        return {"external_message_id": external_id}

    return sender


def run_worker_batch(
    db: Session,
    *,
    batch_size: int = 50,
    sender: Callable[[Any, str], Any] | None = None,
    now: datetime | None = None,
    recover_stuck: bool = True,
    stuck_timeout_seconds: int = 300,
) -> dict[str, Any]:
    if now is None:
        now = business_now(None)
    if sender is None:
        sender = build_whatsapp_sender()

    recovered = []
    if recover_stuck:
        recovered = recover_stuck_deliveries(
            db, stuck_timeout_seconds=stuck_timeout_seconds, now=now
        )

    # Relances planifiées (bilan du jour, bilan de la semaine). Idempotentes en
    # base et bornées par lot : un échec ici ne doit jamais bloquer l'envoi des
    # notifications déjà en attente.
    recaps: list[str] = []
    try:
        from app.services.whatsapp_proactive_engine import generate_scheduled_recaps

        recaps = generate_scheduled_recaps(db, now=now)
    except Exception:  # noqa: BLE001
        import logging

        logging.getLogger(__name__).exception("recap_sweep_failed")

    processed = process_pending_deliveries(db, limit=batch_size, sender=sender, now=now)

    status_counts: dict[str, int] = {}
    for delivery in processed:
        status_counts[delivery.status] = status_counts.get(delivery.status, 0) + 1

    return {
        "recovered": len(recovered),
        "recaps_created": len(recaps),
        "processed": len(processed),
        "status_counts": status_counts,
        "batch_size": batch_size,
        "finished_at": business_now(None).isoformat(),
    }


def run_worker_loop(
    *,
    batch_size: int = 50,
    poll_interval_seconds: int = 10,
    stuck_timeout_seconds: int = 300,
    max_iterations: int | None = None,
    stop_event=None,
) -> None:
    from app.db.session import SessionLocal
    from app.services.job_runs import record_job_run

    iterations = 0
    stopping = {"value": False}

    def _request_stop(signum, frame):
        stopping["value"] = True

    signal.signal(signal.SIGTERM, _request_stop)
    signal.signal(signal.SIGINT, _request_stop)

    while not stopping["value"]:
        started_at = business_now(None)
        error = None
        details: dict[str, Any] = {}
        db = SessionLocal()
        try:
            details = run_worker_batch(
                db,
                batch_size=batch_size,
                stuck_timeout_seconds=stuck_timeout_seconds,
                now=started_at,
            )
            status = "success"
        except Exception as exc:  # noqa: BLE001
            error = str(exc)
            status = "failed"
            details = {"error": error}
        finally:
            finished_at = business_now(None)
            try:
                record_job_run(
                    db,
                    "notification_worker",
                    started_at=started_at,
                    finished_at=finished_at,
                    status=status,
                    error=error,
                    details=details,
                )
            except Exception:  # noqa: BLE001
                pass
            db.close()

        iterations += 1
        if max_iterations is not None and iterations >= max_iterations:
            break
        if not stopping["value"]:
            # Simple interruptible sleep.
            for _ in range(max(1, int(poll_interval_seconds))):
                if stopping["value"]:
                    break
                import time

                time.sleep(1)
