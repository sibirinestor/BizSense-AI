"""Contrat public du canal vocal de l'application web."""

from datetime import datetime

from pydantic import BaseModel, Field

from app.core.channels import VOICE_CHANNEL


class VoiceTurnMessage(BaseModel):
    """Réponse de l'assistant telle qu'elle est conservée dans l'historique."""

    id: str
    direction: str
    message_type: str
    body_text: str | None = None
    created_at: datetime


class VoiceTurnResponse(BaseModel):
    """Résultat d'un tour vocal.

    ``transcript`` est le texte reconnu, ``reply`` la réponse complète destinée
    à l'utilisateur, ``state`` l'état conversationnel atteint. Les confirmations
    restent gérées par le pipeline existant : le frontend se contente de les
    afficher, il ne les applique jamais lui-même.
    """

    channel: str = VOICE_CHANNEL
    conversation_id: str
    inbound_message_id: str
    transcript: str | None = None
    reply: str = ""
    messages: list[VoiceTurnMessage] = Field(default_factory=list)
    state: str = "idle"
    requires_confirmation: bool = False
    requires_clarification: bool = False
    pending_confirmation_id: str | None = None
    duplicate: bool = False
    idempotent_replay: bool = False
