"""Canal vocal de l'application web.

Les réponses de l'assistant ne sont pas « envoyées » : elles sont renvoyées
dans la réponse HTTP puis affichées par le frontend. Ce provider satisfait le
contrat du pipeline conversationnel sans jamais contacter WhatsApp ni un autre
service externe.
"""

from datetime import datetime, timezone
from uuid import uuid4

from app.messaging.base import MessagingProvider


class LocalVoiceProvider(MessagingProvider):
    channel = "web_voice"
    # Pas de boutons interactifs : le texte complet est toujours renvoyé.
    supports_interactive = False

    async def send_text(self, to: str, body: str, metadata: dict | None = None) -> dict:
        # Le corps est déjà persisté dans `messages.body_text` : ne pas le
        # dupliquer dans les métadonnées de livraison.
        return {
            "provider": self.channel,
            "to": to,
            "body_length": len(body),
            "external_message_id": f"voice-{uuid4()}",
            "sent_at": datetime.now(timezone.utc).isoformat(),
        }
