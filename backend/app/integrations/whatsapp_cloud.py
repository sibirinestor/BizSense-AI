"""Client WhatsApp Business Cloud API (Graph).

Ce module ne contient aucune règle financière. Il envoie des messages et
télécharge des médias avec le jeton serveur. Toute erreur est remontée sans
journaliser le jeton ni le contenu du message.
"""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import logging
from collections.abc import Awaitable, Callable
from urllib.parse import urlparse

import httpx

from app.messaging.base import MessagingProvider

logger = logging.getLogger(__name__)


class WhatsAppCloudError(RuntimeError):
    def __init__(
        self,
        message: str,
        *,
        status_code: int | None = None,
        meta_code: int | None = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.meta_code = meta_code


# 429 et 5xx sont les seuls statuts rejoués. Les autres 4xx sont définitifs.
_RETRYABLE_STATUS_CODES = frozenset({429, 500, 502, 503, 504})
# Une erreur de connexion prouve qu'aucune requête n'a été acceptée. Un
# ReadTimeout, lui, peut survenir après l'envoi : le rejouer créerait un doublon.
_SAFE_NETWORK_RETRIES = (httpx.ConnectError, httpx.ConnectTimeout, httpx.PoolTimeout)

_AUDIO_MIME_TYPES = frozenset(
    {
        "audio/aac",
        "audio/amr",
        "audio/m4a",
        "audio/mp4",
        "audio/mpeg",
        "audio/ogg",
        "audio/opus",
        "audio/wav",
        "audio/webm",
        "audio/x-m4a",
    }
)


def _normalize_mime(value: str | None) -> str:
    return (value or "").split(";", 1)[0].strip().lower()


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


_MAX_INTERACTIVE_BUTTONS = 3
_MAX_LIST_ROWS = 10


def _clip(value: str, limit: int) -> str:
    """Limites Meta : mieux vaut tronquer proprement que faire échouer l'envoi."""
    text = (value or "").strip()
    return text[:limit] if text else "?"


def build_interactive_payload(
    *,
    body: str,
    buttons: list[dict] | None = None,
    sections: list[dict] | None = None,
    list_button: str | None = None,
    header: str | None = None,
    footer: str | None = None,
) -> dict:
    """Construit l'objet ``interactive`` Meta (boutons de réponse ou liste).

    Lève ``ValueError`` sur une configuration impossible : c'est une erreur de
    développement, pas une panne du canal, et Meta la rejetterait de toute façon.
    """
    if not (body or "").strip():
        raise ValueError("Interactive message body is required.")
    base: dict = {"body": {"text": body[:1024]}}
    if header:
        base["header"] = {"type": "text", "text": _clip(header, 60)}
    if footer:
        base["footer"] = {"text": _clip(footer, 60)}

    if buttons is not None:
        if sections is not None:
            raise ValueError("An interactive message is either buttons or a list.")
        if not 1 <= len(buttons) <= _MAX_INTERACTIVE_BUTTONS:
            raise ValueError(
                f"WhatsApp allows 1 to {_MAX_INTERACTIVE_BUTTONS} reply buttons."
            )
        replies = []
        for button in buttons:
            button_id = str(button.get("id") or "").strip()
            if not button_id or len(button_id) > 256:
                raise ValueError("Interactive button id is invalid.")
            replies.append(
                {
                    "type": "reply",
                    "reply": {"id": button_id, "title": _clip(str(button.get("title") or ""), 20)},
                }
            )
        return {**base, "type": "button", "action": {"buttons": replies}}

    if sections is not None:
        if not list_button or not str(list_button).strip():
            raise ValueError("A list message needs a button label.")
        rendered: list[dict] = []
        total = 0
        for section in sections:
            rows = []
            for row in section.get("rows") or []:
                row_id = str(row.get("id") or "").strip()
                if not row_id or len(row_id) > 256:
                    raise ValueError("Interactive list row id is invalid.")
                rendered_row = {"id": row_id, "title": _clip(str(row.get("title") or ""), 24)}
                description = str(row.get("description") or "").strip()
                if description:
                    rendered_row["description"] = description[:72]
                rows.append(rendered_row)
            if not rows:
                continue
            total += len(rows)
            rendered.append(
                {
                    "title": _clip(str(section.get("title") or "Options"), 24),
                    "rows": rows,
                }
            )
        if not 1 <= total <= _MAX_LIST_ROWS:
            raise ValueError(f"WhatsApp allows 1 to {_MAX_LIST_ROWS} list rows.")
        return {
            **base,
            "type": "list",
            "action": {"button": _clip(str(list_button), 20), "sections": rendered},
        }

    raise ValueError("An interactive message needs buttons or sections.")


class WhatsAppCloudProvider(MessagingProvider):
    channel = "whatsapp"
    supports_interactive = True

    def __init__(
        self,
        *,
        access_token: str,
        phone_number_id: str,
        api_version: str = "v26.0",
        base_url: str = "https://graph.facebook.com",
        timeout_seconds: float = 15.0,
        max_attempts: int = 3,
        retry_backoff_seconds: float = 0.5,
        retry_max_backoff_seconds: float = 4.0,
        sleep: Callable[[float], Awaitable[None]] | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        if not access_token or not phone_number_id:
            raise WhatsAppCloudError("WhatsApp Cloud API credentials are incomplete.")
        self.access_token = access_token
        self.phone_number_id = phone_number_id
        self.api_version = api_version.strip("/")
        self.base_url = base_url.rstrip("/")
        self.timeout_seconds = timeout_seconds
        # Plafond volontaire : un webhook ne doit jamais attendre indéfiniment.
        self.max_attempts = max(1, min(int(max_attempts), 5))
        self.retry_backoff_seconds = max(0.0, float(retry_backoff_seconds))
        self.retry_max_backoff_seconds = max(0.0, float(retry_max_backoff_seconds))
        self._sleep = sleep or asyncio.sleep
        self._transport = transport

    def _client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(
            timeout=self.timeout_seconds,
            transport=self._transport,
            follow_redirects=False,
        )

    def _retry_delay(self, attempt: int, response: httpx.Response | None = None) -> float:
        delay = self.retry_backoff_seconds * (2 ** max(0, attempt - 1))
        if response is not None:
            retry_after = response.headers.get("retry-after")
            if retry_after:
                try:
                    delay = max(delay, float(retry_after))
                except ValueError:
                    pass
        return min(max(0.0, delay), self.retry_max_backoff_seconds)

    async def _request_with_retries(
        self,
        client: httpx.AsyncClient,
        method: str,
        url: str,
        **kwargs,
    ) -> httpx.Response:
        """Requête Graph avec retries contrôlés, sans doublon volontaire."""
        last_error: Exception | None = None
        for attempt in range(1, self.max_attempts + 1):
            try:
                response = await client.request(method, url, **kwargs)
            except _SAFE_NETWORK_RETRIES as exc:
                last_error = exc
                if attempt >= self.max_attempts:
                    break
                await self._sleep(self._retry_delay(attempt))
                continue
            except httpx.HTTPError as exc:
                # ReadTimeout / WriteError / RemoteProtocolError : le message a
                # peut-être été accepté, on ne le rejoue pas.
                raise WhatsAppCloudError("WhatsApp request failed (network).") from exc
            if (
                response.status_code in _RETRYABLE_STATUS_CODES
                and attempt < self.max_attempts
            ):
                await self._sleep(self._retry_delay(attempt, response))
                continue
            return response
        raise WhatsAppCloudError(
            f"WhatsApp request failed after {self.max_attempts} attempts (network)."
        ) from last_error

    async def _post_message(self, payload: dict) -> dict:
        url = f"{self.base_url}/{self.api_version}/{self.phone_number_id}/messages"
        async with self._client() as client:
            response = await self._request_with_retries(
                client,
                "POST",
                url,
                json=payload,
                headers={"Authorization": f"Bearer {self.access_token}"},
            )
        if not 200 <= response.status_code < 300:
            meta_code = _meta_error_code(response)
            raise WhatsAppCloudError(
                f"WhatsApp send failed ({response.status_code}, "
                f"Meta code {meta_code}).",
                status_code=response.status_code,
                meta_code=meta_code,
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

    async def send_text(self, to: str, body: str, metadata: dict | None = None) -> dict:
        payload = {
            "messaging_product": "whatsapp",
            "recipient_type": "individual",
            "to": to,
            "type": "text",
            "text": {"preview_url": False, "body": body[:4096]},
        }
        return await self._post_message(payload)

    async def upload_media(
        self,
        *,
        filename: str,
        content: bytes,
        mime_type: str,
        max_bytes: int | None = None,
    ) -> str:
        """Téléverse un média audio et retourne son identifiant Meta.

        La taille et le type sont validés avant tout appel réseau. Le fichier
        n'est jamais journalisé.
        """
        if not content:
            raise WhatsAppCloudError("WhatsApp media upload is empty.")
        if max_bytes is not None and len(content) > max_bytes:
            raise WhatsAppCloudError("WhatsApp media too large.")
        normalized_mime = _normalize_mime(mime_type)
        if normalized_mime not in _AUDIO_MIME_TYPES:
            raise WhatsAppCloudError("WhatsApp audio MIME type is not supported.")

        url = f"{self.base_url}/{self.api_version}/{self.phone_number_id}/media"
        data = {"messaging_product": "whatsapp", "type": normalized_mime}
        files = {"file": (filename or "audio", content, mime_type)}
        async with self._client() as client:
            response = await self._request_with_retries(
                client,
                "POST",
                url,
                data=data,
                files=files,
                headers={"Authorization": f"Bearer {self.access_token}"},
            )
        if response.status_code >= 400:
            raise WhatsAppCloudError(
                f"WhatsApp media upload failed ({response.status_code}).",
                status_code=response.status_code,
                meta_code=_meta_error_code(response),
            )
        try:
            body = response.json()
        except ValueError as exc:
            raise WhatsAppCloudError("WhatsApp media upload response is invalid.") from exc
        media_id = body.get("id") if isinstance(body, dict) else None
        if not media_id:
            raise WhatsAppCloudError("WhatsApp media upload returned no id.")
        return str(media_id)

    async def send_audio(
        self,
        to: str,
        *,
        media_id: str | None = None,
        link: str | None = None,
        voice: bool = False,
        metadata: dict | None = None,
    ) -> dict:
        """Envoie un audio déjà téléversé (``media_id``) ou une URL HTTPS."""
        if bool(media_id) == bool(link):
            raise ValueError("Provide exactly one of media_id or link.")
        if link:
            parsed = urlparse(link)
            if parsed.scheme != "https" or not parsed.netloc:
                raise ValueError("WhatsApp audio link must be HTTPS.")
        audio: dict = {"id": media_id} if media_id else {"link": link}
        if voice:
            audio["voice"] = True
        payload = {
            "messaging_product": "whatsapp",
            "recipient_type": "individual",
            "to": to,
            "type": "audio",
            "audio": audio,
        }
        return await self._post_message(payload)

    async def send_template(
        self,
        to: str,
        *,
        name: str,
        language_code: str = "fr",
        components: list[dict] | None = None,
        metadata: dict | None = None,
    ) -> dict:
        """Envoi hors fenêtre 24 h : template préalablement approuvé par Meta."""
        if not (name or "").strip():
            raise ValueError("A WhatsApp template name is required.")
        template: dict = {
            "name": name.strip(),
            "language": {"code": (language_code or "fr").strip()},
        }
        if components:
            template["components"] = components
        payload = {
            "messaging_product": "whatsapp",
            "recipient_type": "individual",
            "to": to,
            "type": "template",
            "template": template,
        }
        return await self._post_message(payload)

    async def send_interactive(
        self,
        to: str,
        *,
        body: str,
        buttons: list[dict] | None = None,
        sections: list[dict] | None = None,
        list_button: str | None = None,
        header: str | None = None,
        footer: str | None = None,
        fallback_text: str | None = None,
        metadata: dict | None = None,
    ) -> dict:
        interactive = build_interactive_payload(
            body=body,
            buttons=buttons,
            sections=sections,
            list_button=list_button,
            header=header,
            footer=footer,
        )
        payload = {
            "messaging_product": "whatsapp",
            "recipient_type": "individual",
            "to": to,
            "type": "interactive",
            "interactive": interactive,
        }
        try:
            return await self._post_message(payload)
        except WhatsAppCloudError:
            # Meta peut refuser l'interactif (payload, fenêtre de 24 h, panne).
            # On réessaie une seule fois, en texte, sans boucle ni perte de
            # contenu : l'appelant fournit le texte complet de repli.
            logger.warning("Interactive WhatsApp send failed; falling back to text")
            result = await self.send_text(to, fallback_text or body, metadata)
            return {**result, "fallback": "text"}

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
                meta_resp = await self._request_with_retries(
                    client, "GET", meta_url, headers=headers
                )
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
