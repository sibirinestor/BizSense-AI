from __future__ import annotations

import re
from typing import Any

from app.messaging.base import MessagingProvider


class HybridBaileysCloudProvider(MessagingProvider):
    """Coexistence Baileys + Meta Cloud sur le même numéro professionnel.

    - Réception et messages texte : Baileys (gateway), comme aujourd'hui —
      le tour interne collecte les textes et la gateway les envoie par le
      socket.
    - Boutons/listes interactifs : API Cloud Meta, qui les affiche
      nativement. Le message est marqué ``cloud_sent`` avec un corps vide :
      la gateway filtre les corps vides et ne renvoie donc rien en double.
    - Si l'envoi Cloud échoue, repli complet sur le collecteur Baileys
      (texte + interactif natif gateway), sans perte de contenu.
    """

    channel = "baileys"
    supports_interactive = True

    def __init__(self, cloud_provider: Any) -> None:
        self._cloud = cloud_provider
        self.messages: list[dict[str, Any]] = []

    async def send_text(self, to: str, body: str, metadata: dict | None = None) -> dict:
        self.messages.append({"to": to, "body": body, "kind": "text"})
        return {"accepted": True}

    def _collect_interactive(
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
    ) -> None:
        self.messages.append(
            {
                "to": to,
                "body": body,
                "kind": "interactive",
                "interactive": {
                    "buttons": buttons,
                    "sections": sections,
                    "list_button": list_button,
                    "header": header,
                    "footer": footer,
                },
                "fallback_text": fallback_text or body,
            }
        )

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
        digits = re.sub(r"\D", "", to or "")
        if self._cloud is None or len(digits) < 8:
            self._collect_interactive(
                to,
                body=body,
                buttons=buttons,
                sections=sections,
                list_button=list_button,
                header=header,
                footer=footer,
                fallback_text=fallback_text,
            )
            return {"accepted": True}
        try:
            result = await self._cloud.send_interactive(
                to,
                body=body,
                buttons=buttons,
                sections=sections,
                list_button=list_button,
                header=header,
                footer=footer,
                fallback_text=fallback_text,
                metadata=metadata,
            )
        except Exception:  # noqa: BLE001 - repli Baileys complet, jamais de perte
            self._collect_interactive(
                to,
                body=body,
                buttons=buttons,
                sections=sections,
                list_button=list_button,
                header=header,
                footer=footer,
                fallback_text=fallback_text,
            )
            return {"accepted": True, "fallback": "baileys_gateway"}
        self.messages.append(
            {
                "to": to,
                "body": "",
                "kind": "cloud_sent",
                "cloud_message_id": result.get("external_message_id")
                or result.get("id")
                or "",
                "fallback": result.get("fallback"),
            }
        )
        return {"accepted": True, **result}
