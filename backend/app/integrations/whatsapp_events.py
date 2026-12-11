"""Normalisation des événements WhatsApp Cloud API.

Ce module ne contient aucune règle métier, aucun accès base et aucun appel
réseau. Il transforme un payload Meta en objets internes stables afin que le
reste de l'application ne dépende pas des détails du format Graph.

Règles :
- un payload malformé est ignoré proprement, jamais fatal ;
- les messages et les statuts sont distingués ;
- les types ``text``, ``audio``, ``image`` (préparation future),
  ``interactive`` et ``unsupported`` sont reconnus ;
- l'identifiant Meta, le contact, le numéro destinataire, l'horodatage et les
  métadonnées de canal sont conservés ;
- aucun numéro complet n'est journalisé ici.
"""

from __future__ import annotations

import logging
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any

logger = logging.getLogger(__name__)


class WhatsAppEventKind(str, Enum):
    MESSAGE = "message"
    STATUS = "status"
    UNSUPPORTED = "unsupported"


class WhatsAppMessageKind(str, Enum):
    TEXT = "text"
    AUDIO = "audio"
    IMAGE = "image"
    DOCUMENT = "document"
    INTERACTIVE = "interactive"
    UNSUPPORTED = "unsupported"


# Types Meta qui ne doivent jamais déclencher de réponse automatique :
# une réaction ou un accusé système consommerait le quota gratuit.
SILENT_META_TYPES = frozenset({"reaction", "system", "unsupported"})


@dataclass(frozen=True)
class WhatsAppChannel:
    """Métadonnées du canal Meta ayant reçu l'événement."""

    phone_number_id: str
    display_phone_number: str | None = None
    business_account_id: str | None = None
    messaging_product: str = "whatsapp"


@dataclass(frozen=True)
class NormalizedWhatsAppMessage:
    external_message_id: str
    contact_id: str
    channel: WhatsAppChannel
    message_type: WhatsAppMessageKind
    meta_type: str
    timestamp: datetime | None = None
    text: str | None = None
    media_id: str | None = None
    media_mime_type: str | None = None
    interactive_reply_id: str | None = None
    interactive_reply_title: str | None = None
    sender_name: str | None = None
    media_caption: str | None = None
    raw: Mapping[str, Any] = field(default_factory=dict)

    @property
    def recipient_number_id(self) -> str:
        return self.channel.phone_number_id

    @property
    def is_silent(self) -> bool:
        return self.meta_type in SILENT_META_TYPES


@dataclass(frozen=True)
class NormalizedWhatsAppStatus:
    external_message_id: str
    status: str
    channel: WhatsAppChannel
    timestamp: datetime | None = None
    recipient_id: str | None = None
    error_code: int | None = None
    conversation: Mapping[str, Any] | None = None
    pricing: Mapping[str, Any] | None = None
    raw: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class NormalizedWhatsAppEvent:
    kind: WhatsAppEventKind
    channel: WhatsAppChannel
    message: NormalizedWhatsAppMessage | None = None
    status: NormalizedWhatsAppStatus | None = None


@dataclass
class NormalizedWhatsAppBatch:
    events: list[NormalizedWhatsAppEvent] = field(default_factory=list)
    ignored: int = 0
    invalid: int = 0
    object_ok: bool = True

    @property
    def has_events(self) -> bool:
        return bool(self.events)


def _as_dict(value: Any) -> Mapping[str, Any]:
    return value if isinstance(value, Mapping) else {}


def _clean(value: Any) -> str:
    return value.strip() if isinstance(value, str) else ""


def _parse_timestamp(value: Any) -> datetime | None:
    """Meta envoie des secondes Unix sous forme de chaîne."""
    if value is None or isinstance(value, bool):
        return None
    try:
        seconds = int(str(value).strip())
    except (TypeError, ValueError):
        return None
    try:
        return datetime.fromtimestamp(seconds, tz=timezone.utc)
    except (OverflowError, OSError, ValueError):
        return None


def extract_interactive_reply(message: Mapping[str, Any]) -> tuple[str | None, str | None]:
    """Retourne ``(id, titre)`` d'un bouton ou d'une ligne de liste Meta."""
    interactive = _as_dict(message.get("interactive"))
    for key in ("button_reply", "list_reply"):
        reply = _as_dict(interactive.get(key))
        if not reply:
            continue
        reply_id = _clean(reply.get("id"))[:256] or None
        title = _clean(reply.get("title"))[:256] or None
        if reply_id or title:
            return reply_id, title
    return None, None


def _sender_name(contacts: Any, wa_id: str) -> str | None:
    if not isinstance(contacts, list):
        return None
    candidates = [c for c in contacts if isinstance(c, Mapping)]
    contact = next((c for c in candidates if _clean(c.get("wa_id")) == wa_id), None)
    if contact is None and len(candidates) == 1:
        contact = candidates[0]
    if contact is None:
        return None
    profile = _as_dict(contact.get("profile"))
    name = _clean(profile.get("name"))[:120]
    return name or None


def normalize_message(
    message: Mapping[str, Any] | Any,
    *,
    channel: WhatsAppChannel | None = None,
    sender_name: str | None = None,
    phone_number_id: str = "",
    display_phone_number: str | None = None,
    business_account_id: str | None = None,
) -> NormalizedWhatsAppMessage | None:
    """Normalise un message Meta, ou ``None`` si l'identité minimale manque."""
    if not isinstance(message, Mapping):
        return None
    external_message_id = _clean(message.get("id"))
    contact_id = _clean(message.get("from"))
    if not external_message_id or not contact_id:
        return None

    meta_type = _clean(message.get("type")).lower() or "unknown"
    if meta_type == "text":
        message_type = WhatsAppMessageKind.TEXT
    elif meta_type == "audio":
        message_type = WhatsAppMessageKind.AUDIO
    elif meta_type == "image":
        message_type = WhatsAppMessageKind.IMAGE
    elif meta_type == "document":
        message_type = WhatsAppMessageKind.DOCUMENT
    elif meta_type == "interactive":
        message_type = WhatsAppMessageKind.INTERACTIVE
    else:
        message_type = WhatsAppMessageKind.UNSUPPORTED

    text: str | None = None
    media_id: str | None = None
    media_mime_type: str | None = None
    reply_id: str | None = None
    reply_title: str | None = None

    if message_type is WhatsAppMessageKind.TEXT:
        text = _clean(_as_dict(message.get("text")).get("body"))[:4096] or None
    media_caption: str | None = None
    if message_type in {WhatsAppMessageKind.AUDIO, WhatsAppMessageKind.IMAGE, WhatsAppMessageKind.DOCUMENT}:
        media = _as_dict(message.get(meta_type))
        media_id = _clean(media.get("id"))[:128] or None
        media_mime_type = _clean(media.get("mime_type"))[:128] or None
        if message_type in {WhatsAppMessageKind.IMAGE, WhatsAppMessageKind.DOCUMENT}:
            media_caption = _clean(media.get("caption"))[:2000] or None
    elif message_type is WhatsAppMessageKind.INTERACTIVE:
        reply_id, reply_title = extract_interactive_reply(message)
        text = reply_id or reply_title

    resolved_channel = channel or WhatsAppChannel(
        phone_number_id=_clean(phone_number_id),
        display_phone_number=_clean(display_phone_number) or None,
        business_account_id=_clean(business_account_id) or None,
    )
    return NormalizedWhatsAppMessage(
        external_message_id=external_message_id,
        contact_id=contact_id,
        channel=resolved_channel,
        message_type=message_type,
        meta_type=meta_type,
        timestamp=_parse_timestamp(message.get("timestamp")),
        text=text,
        media_id=media_id,
        media_mime_type=media_mime_type,
        interactive_reply_id=reply_id,
        interactive_reply_title=reply_title,
        sender_name=(_clean(sender_name)[:120] or None),
        media_caption=media_caption,
        raw=dict(message),
    )


def normalize_status(
    item: Mapping[str, Any] | Any,
    *,
    channel: WhatsAppChannel | None = None,
    phone_number_id: str = "",
    display_phone_number: str | None = None,
    business_account_id: str | None = None,
) -> NormalizedWhatsAppStatus | None:
    """Normalise un statut Meta, ou ``None`` si l'identité minimale manque."""
    if not isinstance(item, Mapping):
        return None
    resolved_channel = channel or WhatsAppChannel(
        phone_number_id=_clean(phone_number_id),
        display_phone_number=_clean(display_phone_number) or None,
        business_account_id=_clean(business_account_id) or None,
    )
    external_message_id = _clean(item.get("id"))
    status = _clean(item.get("status")).lower()
    if not external_message_id or not status:
        return None

    error_code: int | None = None
    errors = item.get("errors")
    if isinstance(errors, list) and errors:
        first = errors[0]
        if isinstance(first, Mapping) and isinstance(first.get("code"), int):
            error_code = first["code"]

    conversation = item.get("conversation")
    pricing = item.get("pricing")
    return NormalizedWhatsAppStatus(
        external_message_id=external_message_id,
        status=status,
        channel=resolved_channel,
        timestamp=_parse_timestamp(item.get("timestamp")),
        recipient_id=_clean(item.get("recipient_id")) or None,
        error_code=error_code,
        conversation=dict(conversation) if isinstance(conversation, Mapping) else None,
        pricing=dict(pricing) if isinstance(pricing, Mapping) else None,
        raw=dict(item),
    )


def normalize_webhook_payload(payload: Any) -> NormalizedWhatsAppBatch:
    """Transforme un payload webhook Meta complet en événements internes.

    Aucune exception n'est levée pour un payload structurellement invalide :
    les compteurs ``ignored``/``invalid`` permettent au contrôleur de répondre
    proprement à Meta sans traiter n'importe quoi.
    """
    batch = NormalizedWhatsAppBatch()
    if not isinstance(payload, Mapping):
        batch.object_ok = False
        batch.invalid += 1
        return batch
    if payload.get("object") != "whatsapp_business_account":
        batch.object_ok = False
        batch.ignored += 1
        return batch

    entries = payload.get("entry")
    if not isinstance(entries, list):
        batch.invalid += 1
        return batch

    for entry in entries:
        if not isinstance(entry, Mapping):
            batch.invalid += 1
            continue
        business_account_id = _clean(entry.get("id")) or None
        changes = entry.get("changes")
        if not isinstance(changes, list):
            batch.invalid += 1
            continue

        for change in changes:
            if not isinstance(change, Mapping):
                batch.invalid += 1
                continue
            field_name = _clean(change.get("field")).lower()
            value = change.get("value")
            if not isinstance(value, Mapping):
                batch.invalid += 1
                continue
            # Les autres champs Meta (templates, numéro, etc.) ne sont pas des
            # messages entrants : les ignorer évite de répondre à tort.
            if field_name and field_name != "messages":
                batch.ignored += 1
                continue

            metadata = _as_dict(value.get("metadata"))
            phone_number_id = _clean(metadata.get("phone_number_id"))
            if not phone_number_id:
                batch.invalid += 1
                continue
            channel = WhatsAppChannel(
                phone_number_id=phone_number_id,
                display_phone_number=_clean(metadata.get("display_phone_number")) or None,
                business_account_id=business_account_id,
                messaging_product=_clean(value.get("messaging_product")) or "whatsapp",
            )

            messages = value.get("messages")
            statuses = value.get("statuses")
            if messages is not None and not isinstance(messages, list):
                batch.invalid += 1
                messages = None
            if statuses is not None and not isinstance(statuses, list):
                batch.invalid += 1
                statuses = None

            produced = 0
            for raw_message in messages or []:
                normalized = normalize_message(
                    raw_message,
                    channel=channel,
                    sender_name=_sender_name(
                        value.get("contacts"),
                        _clean(_as_dict(raw_message).get("from")),
                    ),
                )
                if normalized is None:
                    batch.invalid += 1
                    continue
                batch.events.append(
                    NormalizedWhatsAppEvent(
                        kind=WhatsAppEventKind.MESSAGE,
                        channel=channel,
                        message=normalized,
                    )
                )
                produced += 1

            for raw_status in statuses or []:
                normalized_status = normalize_status(raw_status, channel=channel)
                if normalized_status is None:
                    batch.invalid += 1
                    continue
                batch.events.append(
                    NormalizedWhatsAppEvent(
                        kind=WhatsAppEventKind.STATUS,
                        channel=channel,
                        status=normalized_status,
                    )
                )
                produced += 1

            if produced == 0:
                # Événement valide mais sans message ni statut exploitable.
                batch.ignored += 1

    return batch
