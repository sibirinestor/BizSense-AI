from datetime import datetime, timezone
from uuid import uuid4

from app.messaging.base import MessagingProvider


class SimulatedWhatsAppProvider(MessagingProvider):
    channel = "whatsapp_simulated"

    def __init__(self) -> None:
        self.sent_messages: list[dict] = []

    async def send_text(self, to: str, body: str, metadata: dict | None = None) -> dict:
        record = {
            "provider": self.channel,
            "to": to,
            "body": body,
            "metadata": metadata or {},
            "external_message_id": f"sim-{uuid4()}",
            "sent_at": datetime.now(timezone.utc).isoformat(),
        }
        self.sent_messages.append(record)
        return record

    def clear(self) -> None:
        self.sent_messages.clear()
