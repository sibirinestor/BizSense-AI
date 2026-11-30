from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field

from app.models.enums import ConversationState, MessageDirection, MessageStatus, MessageType


class SimulatedInboundMessage(BaseModel):
    from_number: str = Field(..., min_length=3, max_length=32, description="WhatsApp phone number / wa_id")
    text: str | None = Field(default=None, description="Text body")
    message_type: MessageType = MessageType.TEXT
    media_id: str | None = None
    media_mime_type: str | None = None
    media_url: str | None = None
    media_size_bytes: int | None = Field(default=None, ge=0)
    media_duration_seconds: float | None = Field(default=None, ge=0)
    external_message_id: str | None = None
    sender_name: str | None = None
    phone_number_id: str | None = Field(default=None, max_length=64)
    # Horodatage fourni par le canal (Meta), conservé dans le payload brut.
    # La date de réception locale reste la référence d'audit.
    provider_timestamp: datetime | None = None


class OutboundMessage(BaseModel):
    to: str
    body: str
    message_type: MessageType = MessageType.TEXT
    metadata: dict[str, Any] = Field(default_factory=dict)


class MessageRead(BaseModel):
    id: str
    conversation_id: str
    direction: MessageDirection
    message_type: MessageType
    status: MessageStatus
    body_text: str | None = None
    external_message_id: str | None = None
    created_at: datetime

    model_config = {"from_attributes": True}


class ConversationRead(BaseModel):
    id: str
    business_id: str
    channel: str
    channel_user_id: str
    state: ConversationState
    last_message_at: datetime | None = None
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class ConversationDetail(ConversationRead):
    messages: list[MessageRead] = Field(default_factory=list)


class SimulationResponse(BaseModel):
    conversation: ConversationRead
    inbound_message: MessageRead
    outbound_messages: list[MessageRead]
    state: ConversationState
