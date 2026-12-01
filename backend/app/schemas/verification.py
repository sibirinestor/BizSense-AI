"""Schémas stricts pour la vérification OTP commune (Pydantic v2)."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.models.verification_request import (
    CHANNEL_EMAIL,
    CHANNEL_WHATSAPP,
    PURPOSE_CHANGE_EMAIL,
    PURPOSE_CHANGE_PHONE,
    PURPOSE_LOGIN,
    PURPOSE_VERIFY_CHANNEL,
)

VerificationChannel = Literal[CHANNEL_EMAIL, CHANNEL_WHATSAPP]
VerificationPurpose = Literal[
    PURPOSE_VERIFY_CHANNEL, PURPOSE_LOGIN, PURPOSE_CHANGE_EMAIL, PURPOSE_CHANGE_PHONE
]

OTP_CODE_PATTERN = r"^[0-9]{6}$"


class VerificationRequestPayload(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    channel: VerificationChannel
    # Destination optionnelle ; si fournie, strictement validée selon le canal.
    destination: str | None = Field(default=None, max_length=255)
    purpose: VerificationPurpose = PURPOSE_VERIFY_CHANNEL


class VerificationConfirmPayload(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    channel: VerificationChannel
    code: str = Field(..., pattern=OTP_CODE_PATTERN, min_length=6, max_length=6)
    verification_id: str | None = Field(default=None, max_length=36)
    purpose: VerificationPurpose = PURPOSE_VERIFY_CHANNEL


class VerificationResendPayload(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    channel: VerificationChannel
    destination: str | None = Field(default=None, max_length=255)
    purpose: VerificationPurpose = PURPOSE_VERIFY_CHANNEL
    verification_id: str | None = Field(default=None, max_length=36)


class VerificationAcceptedResponse(BaseModel):
    status: str = "accepted"
    message: str
    channel: VerificationChannel
    verification_id: str
    expires_in: int
    resend_after: int


class VerificationVerifiedResponse(BaseModel):
    status: str = "verified"
    channel: VerificationChannel
    verified: bool = True
