from abc import ABC, abstractmethod

from app.schemas.conversation import OutboundMessage


class MessagingProvider(ABC):
    """Channel-agnostic messaging provider interface."""

    channel: str = "unknown"

    @abstractmethod
    async def send_text(self, to: str, body: str, metadata: dict | None = None) -> dict:
        """Send a text message. Returns provider delivery metadata."""

    async def send_message(self, message: OutboundMessage) -> dict:
        return await self.send_text(message.to, message.body, message.metadata)
