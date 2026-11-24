from typing import Any

from pydantic import BaseModel, Field


class WhatsAppWebhookVerification(BaseModel):
    mode: str | None = None
    challenge: str | None = None
    verify_token: str | None = None


class WhatsAppWebhookPayload(BaseModel):
    """Loose payload model for Phase 5 webhook ingestion; validated further in service layer."""

    object: str | None = None
    entry: list[dict[str, Any]] = Field(default_factory=list)
