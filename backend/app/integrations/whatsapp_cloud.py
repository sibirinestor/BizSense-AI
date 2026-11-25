"""Client WhatsApp Business Cloud API (Graph).

Ce module ne contient aucune règle financière. Il envoie des messages et
télécharge des médias avec le jeton serveur. Toute erreur est remontée sans
journaliser le jeton ni le contenu du message.
"""

from __future__ import annotations

import hashlib
import hmac
from urllib.parse import urlparse

import httpx

from app.messaging.base import MessagingProvider


class WhatsAppCloudError(RuntimeError):
    pass


def _meta_error_code(response: httpx.Response) -> int | None:
    """Code numérique Meta uniquement : le corps peut contenir des données."""
    try:
        code = response.json()["error"]["code"]
    except (ValueError, KeyError, TypeError):
        return None
    return code if isinstance(code, int) else None


def verify_webhook_signature(raw_body: bytes, signature_header: str | None, app_secret: str) -> bool:
    """Vérifie X-Hub-Signature-256 en temps constant."""
    if not app_secret or not signature_header:
        return False
    if not signature_header.startswith("sha256="):
        return False
    expected = hmac.new(app_secret.encode("utf-8"), raw_body, hashlib.sha256).hexdigest()
    provided = signature_header.split("=", 1)[1].strip()
    return hmac.compare_digest(expected, provided)


class WhatsAppCloudProvider(MessagingProvider):
    channel = "whatsapp"

    def __init__(
        self,
        *,
        access_token: str,
        phone_number_id: str,
        api_version: str = "v26.0",
        base_url: str = "https://graph.facebook.com",
        timeout_seconds: float = 15.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        if not access_token or not phone_number_id:
            raise WhatsAppCloudError("WhatsApp Cloud API credentials are incomplete.")
        self.access_token = access_token
        self.phone_number_id = phone_number_id
        self.api_version = api_version.strip("/")
        self.base_url = base_url.rstrip("/")
        self.timeout_seconds = timeout_seconds
        self._transport = transport

    def _client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(timeout=self.timeout_seconds, transport=self._transport)

    async def send_text(self, to: str, body: str, metadata: dict | None = None) -> dict:
        payload = {
            "messaging_product": "whatsapp",
            "recipient_type": "individual",
            "to": to,
            "type": "text",
            "text": {"preview_url": False, "body": body[:4096]},
        }
        url = f"{self.base_url}/{self.api_version}/{self.phone_number_id}/messages"
        try:
            async with self._client() as client:
                response = await client.post(
                    url,
                    json=payload,
                    headers={"Authorization": f"Bearer {self.access_token}"},
                )
        except httpx.HTTPError as exc:
            raise WhatsAppCloudError("WhatsApp send failed (network).") from exc
        if response.status_code >= 400:
            raise WhatsAppCloudError(
                f"WhatsApp send failed ({response.status_code}, "
                f"Meta code {_meta_error_code(response)})."
            )
        try:
            data = response.json()
        except ValueError:
            data = {}
        messages = data.get("messages") if isinstance(data, dict) else None
        external_id = None
        if isinstance(messages, list) and messages and isinstance(messages[0], dict):
            external_id = messages[0].get("id")
        return {"provider": self.channel, "external_message_id": external_id}

    async def mark_read(self, message_id: str) -> None:
        """Marque le message lu et affiche « en train d'écrire ». Jamais bloquant."""
        url = f"{self.base_url}/{self.api_version}/{self.phone_number_id}/messages"
        try:
            async with self._client() as client:
                await client.post(
                    url,
                    json={
                        "messaging_product": "whatsapp",
                        "status": "read",
                        "message_id": message_id,
                        "typing_indicator": {"type": "text"},
                    },
                    headers={"Authorization": f"Bearer {self.access_token}"},
                )
        except httpx.HTTPError:
            return

    async def download_media(self, media_id: str, *, max_bytes: int) -> tuple[bytes, str | None]:
        """Télécharge un média Meta en deux étapes (metadata puis fichier)."""
        headers = {"Authorization": f"Bearer {self.access_token}"}
        meta_url = f"{self.base_url}/{self.api_version}/{media_id}"
        try:
            async with self._client() as client:
                meta_resp = await client.get(meta_url, headers=headers)
                if meta_resp.status_code >= 400:
                    raise WhatsAppCloudError(
                        f"WhatsApp media metadata failed ({meta_resp.status_code})."
                    )
                try:
                    meta = meta_resp.json()
                except ValueError as exc:
                    raise WhatsAppCloudError(
                        "WhatsApp media metadata is not valid JSON."
                    ) from exc
                if not isinstance(meta, dict):
                    raise WhatsAppCloudError("WhatsApp media metadata is invalid.")
                media_url = meta.get("url")
                mime_type = meta.get("mime_type") if isinstance(meta, dict) else None
                file_size = meta.get("file_size") if isinstance(meta, dict) else None
                if not media_url:
                    raise WhatsAppCloudError("WhatsApp media URL missing.")
                parsed = urlparse(str(media_url))
                if parsed.scheme != "https" or not parsed.netloc:
                    raise WhatsAppCloudError("WhatsApp media URL is not HTTPS.")
                try:
                    declared_size = int(file_size) if file_size is not None else None
                except (TypeError, ValueError):
                    declared_size = None
                if declared_size is not None and declared_size > max_bytes:
                    raise WhatsAppCloudError("WhatsApp media too large.")
                async with client.stream("GET", str(media_url), headers=headers) as media_resp:
                    if media_resp.status_code >= 400:
                        raise WhatsAppCloudError(
                            f"WhatsApp media download failed ({media_resp.status_code})."
                        )
                    content = bytearray()
                    async for chunk in media_resp.aiter_bytes():
                        content.extend(chunk)
                        if len(content) > max_bytes:
                            raise WhatsAppCloudError("WhatsApp media too large.")
                    return bytes(content), mime_type or media_resp.headers.get("content-type")
        except httpx.HTTPError as exc:
            raise WhatsAppCloudError("WhatsApp media download failed (network).") from exc
