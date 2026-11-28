from abc import ABC, abstractmethod

from app.schemas.conversation import OutboundMessage


class MessagingProvider(ABC):
    """Channel-agnostic messaging provider interface."""

    channel: str = "unknown"
    # Un canal sans interface interactive (simulateur, SMS) reçoit le texte.
    supports_interactive: bool = False

    @abstractmethod
    async def send_text(self, to: str, body: str, metadata: dict | None = None) -> dict:
        """Send a text message. Returns provider delivery metadata."""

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
        # Texte complet à envoyer si l'interactif n'est pas possible : le corps
        # d'un menu ne contient pas ses options, un repli ne doit rien perdre.
        fallback_text: str | None = None,
        metadata: dict | None = None,
    ) -> dict:
        """Boutons ou liste interactive ; repli texte si le canal ne les gère pas."""
        payload = {
            "buttons": buttons,
            "sections": sections,
            "list_button": list_button,
            "header": header,
            "footer": footer,
        }
        result = await self.send_text(
            to, fallback_text or body, {**(metadata or {}), "interactive": payload}
        )
        return {**result, "fallback": "text"}

    async def send_message(self, message: OutboundMessage) -> dict:
        return await self.send_text(message.to, message.body, message.metadata)
