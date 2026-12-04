from __future__ import annotations

from typing import Any

from app.models.intelligence import BusinessNotification


def format_notification_message(notification: BusinessNotification) -> str:
    """Formate le contenu d'une notification pour WhatsApp (texte libre)."""
    title = (notification.title or "").strip()
    body = (notification.body or "").strip()
    if title and body:
        return f"{title}\n\n{body}"
    return title or body or "Notification BizSense AI"


def resolve_template_name(notification: BusinessNotification) -> str | None:
    """Retourne le nom de template Meta si configuré, sinon None.

    Les templates doivent être pré-approuvés par Meta. En l'absence de
    configuration, la livraison est différée (pas de message libre hors fenêtre).
    """
    data = {}
    try:
        import json

        data = json.loads(notification.data_json or "{}")
    except Exception:
        data = {}
    if not isinstance(data, dict):
        data = {}
    template = data.get("whatsapp_template")
    if isinstance(template, str) and template.strip():
        return template.strip()
    return None


def build_whatsapp_payload(
    notification: BusinessNotification,
) -> dict[str, Any]:
    """Construit la charge utile pour l'adaptateur WhatsApp.

    Retourne un dict avec ``template_name`` (ou None) et ``text``.
    """
    return {
        "template_name": resolve_template_name(notification),
        "text": format_notification_message(notification),
    }
