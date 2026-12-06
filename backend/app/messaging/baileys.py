from __future__ import annotations

import httpx

from app.messaging.base import MessagingProvider


class BaileysGatewayError(RuntimeError):
    """Échec d'envoi proactif via le gateway Baileys (jamais de contenu loggé)."""


class BaileysGatewayProvider(MessagingProvider):
    """Envoi proactif WhatsApp via le service gateway Baileys (POST /send).

    Utilisé uniquement pour les messages initiés par le backend (rappels,
    bilans planifiés) : les réponses conversationnelles continuent de passer
    par le socket dans le handler du gateway. Le jeton est le secret interne
    partagé gateway ↔ backend ; il n'est jamais journalisé.
    """

    channel = "baileys"
    supports_interactive = False

    def __init__(
        self,
        *,
        base_url: str,
        token: str,
        timeout_seconds: float = 20.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._base_url = (base_url or "").strip().rstrip("/")
        self._token = (token or "").strip()
        self._timeout_seconds = timeout_seconds
        self._transport = transport
        if not self._base_url or not self._token:
            raise BaileysGatewayError("Baileys gateway is not configured")

    @property
    def configured(self) -> bool:
        return bool(self._base_url and self._token)

    async def send_text(self, to: str, body: str, metadata: dict | None = None) -> dict:
        payload: dict[str, object] = {"to_number": to, "text": body}
        external_id = (metadata or {}).get("external_id") or (metadata or {}).get(
            "idempotency_key"
        )
        if external_id:
            payload["external_id"] = external_id
        try:
            async with httpx.AsyncClient(
                timeout=self._timeout_seconds, transport=self._transport
            ) as client:
                response = await client.post(
                    f"{self._base_url}/send",
                    json=payload,
                    headers={
                        "x-bizsense-internal-token": self._token,
                        "Content-Type": "application/json",
                    },
                )
        except httpx.HTTPError as exc:
            raise BaileysGatewayError("Baileys gateway unreachable") from exc
        if response.status_code >= 400:
            raise BaileysGatewayError(
                f"Baileys gateway send failed ({response.status_code})"
            )
        return {
            "accepted": True,
            "provider": self.channel,
            "external_message_id": external_id or "",
        }
