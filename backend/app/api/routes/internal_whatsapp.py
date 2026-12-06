from __future__ import annotations

import hmac
import json
import re
from typing import Any

from fastapi import APIRouter, Depends, Header, HTTPException, Request, status
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator
from sqlalchemy.orm import Session

from app.ai.sale_extraction import SaleExtractionProvider
from app.api.deps import (
    get_db,
    get_financial_analysis_provider,
    get_sale_extraction_provider,
)
from app.core.client_ip import resolve_client_ip
from app.core.config import get_settings
from app.core.rate_limit import RateLimitUnavailable, SharedRateLimiter
from app.messaging.base import MessagingProvider
from app.models.enums import MessageType
from app.models.merchant import Business, User
from app.services.conversation_locks import conversation_serialized
from app.services.conversation_service import get_or_create_conversation
from app.services.financial_analysis_provider import FinancialAnalysisProvider
from app.services.message_processor import process_inbound_message
from app.schemas.conversation import SimulatedInboundMessage

router = APIRouter(prefix="/api/internal/whatsapp", tags=["internal-whatsapp"])
_BODY_LIMIT = 16 * 1024
_MESSAGE_LIMIT = 4_000
_ID_PATTERN = re.compile(r"^[A-Za-z0-9._:-]{8,128}$")
_PHONE_PATTERN = re.compile(r"^\+?[1-9][0-9]{7,14}$")
_ip_limiter = SharedRateLimiter(max_attempts=60, window_seconds=60, prefix="baileys-auth-ip")
_rate_limiter = SharedRateLimiter(
    max_attempts=get_settings().baileys_rate_limit_per_minute,
    window_seconds=60,
    prefix="baileys-turn",
)


class TurnRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    from_number: str = Field(min_length=8, max_length=16)
    external_message_id: str = Field(min_length=8, max_length=128)
    text: str = Field(min_length=1, max_length=_MESSAGE_LIMIT)

    @field_validator("from_number")
    @classmethod
    def valid_phone(cls, value: str) -> str:
        if not _PHONE_PATTERN.fullmatch(value):
            raise ValueError("invalid sender")
        return value.removeprefix("+")

    @field_validator("external_message_id")
    @classmethod
    def valid_message_id(cls, value: str) -> str:
        if not _ID_PATTERN.fullmatch(value):
            raise ValueError("invalid message id")
        return value

    @field_validator("text")
    @classmethod
    def non_blank_text(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("empty message")
        return value


class CollectorProvider(MessagingProvider):
    channel = "baileys"
    # Baileys reçoit les boutons/listes interactifs ; le texte complet reste
    # en repli pour les clients qui ne les affichent pas.
    supports_interactive = True

    def __init__(self) -> None:
        self.messages: list[dict[str, Any]] = []

    async def send_text(self, to: str, body: str, metadata: dict | None = None) -> dict:
        self.messages.append({"to": to, "body": body, "kind": "text"})
        return {"accepted": True}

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
        interactive = {
            "buttons": buttons,
            "sections": sections,
            "list_button": list_button,
            "header": header,
            "footer": footer,
        }
        self.messages.append(
            {
                "to": to,
                "body": body,
                "kind": "interactive",
                "interactive": interactive,
                "fallback_text": fallback_text or body,
            }
        )
        return {"accepted": True}


def _sender_mapping(settings, sender: str) -> tuple[str, str] | None:
    try:
        configured = json.loads(settings.baileys_demo_mappings_json or "{}")
    except (TypeError, ValueError):
        return None
    if not isinstance(configured, dict):
        return None
    mapping = configured.get(sender)
    if not isinstance(mapping, dict):
        # Fallback for test deployments: any sender maps to the demo commerce
        # when a wildcard "*" entry is configured. Disabled outside local/dev
        # environments so a misconfigured production deployment can never grant
        # implicit access to the demo commerce to arbitrary senders.
        from app.core.config import get_settings

        env = (get_settings().app_env or "").strip().lower()
        if env in {"dev", "development", "local", "test", "testing"}:
            mapping = configured.get("*")
        else:
            mapping = None
    if not isinstance(mapping, dict):
        return None
    user_id, business_id = mapping.get("user_id"), mapping.get("business_id")
    if not isinstance(user_id, str) or not user_id or not isinstance(business_id, str) or not business_id:
        return None
    return user_id, business_id


async def _read_limited_json(request: Request) -> TurnRequest:
    content_length = request.headers.get("content-length")
    if content_length:
        try:
            if int(content_length) > _BODY_LIMIT:
                raise HTTPException(status_code=413, detail="Request body too large")
        except ValueError:
            raise HTTPException(status_code=400, detail="Invalid content length") from None
    chunks = bytearray()
    async for chunk in request.stream():
        chunks.extend(chunk)
        if len(chunks) > _BODY_LIMIT:
            raise HTTPException(status_code=413, detail="Request body too large")
    try:
        return TurnRequest.model_validate_json(chunks)
    except ValidationError:
        raise HTTPException(status_code=422, detail="Invalid WhatsApp turn") from None


@router.post("/turn")
async def receive_turn(
    request: Request,
    db: Session = Depends(get_db),
    internal_token: str | None = Header(default=None, alias="X-BizSense-Internal-Token"),
    sale_extraction_provider: SaleExtractionProvider | None = Depends(get_sale_extraction_provider),
    financial_analysis_provider: FinancialAnalysisProvider | None = Depends(
        get_financial_analysis_provider
    ),
) -> dict[str, Any]:
    settings = get_settings()
    peer = getattr(request.client, "host", None)
    client_ip = resolve_client_ip(peer, request.headers.get("x-forwarded-for"), settings.forwarded_allow_ips)
    try:
        if _ip_limiter.consume(client_ip):
            raise HTTPException(status_code=429, detail="Rate limit exceeded")
    except RateLimitUnavailable:
        raise HTTPException(status_code=503, detail="Rate limiter unavailable") from None

    expected = (settings.baileys_internal_token or "").strip()
    if not expected or len(expected) < 32 or not internal_token or not hmac.compare_digest(
        internal_token.encode("utf-8"), expected.encode("utf-8")
    ):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Unauthorized")
    proxy_secret = (settings.proxy_shared_secret or "").strip()
    if proxy_secret and hmac.compare_digest(
        expected.encode("utf-8"), proxy_secret.encode("utf-8")
    ):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Service unavailable",
        )
    if (
        not settings.baileys_internal_enabled
        or (settings.app_env or "").strip().lower() in {"prod", "production"}
    ):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not found")

    if request.headers.get("content-type", "").split(";", 1)[0].strip().lower() != "application/json":
        raise HTTPException(status_code=415, detail="Content-Type must be application/json")
    payload = await _read_limited_json(request)
    mapped_ids = _sender_mapping(settings, payload.from_number)

    # Un expéditeur non mappé n'est pas rejeté : il entre dans le parcours
    # d'inscription WhatsApp-first (nouvel utilisateur) ou est reconnu comme
    # compte existant. Cela évite de bloquer les nouveaux numéros de test.
    authenticated_user = None
    business = None
    if mapped_ids is not None:
        user_id, business_id = mapped_ids
        user = db.get(User, user_id)
        business = db.get(Business, business_id)
        if (
            user is None
            or not user.is_active
            or not user.is_verified
            or business is None
            or business.owner_user_id != user.id
        ):
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Demo mapping invalid")
        authenticated_user = user

    try:
        if _rate_limiter.consume(payload.from_number, db=db):
            raise HTTPException(status_code=429, detail="Rate limit exceeded")
    except RateLimitUnavailable:
        raise HTTPException(status_code=503, detail="Rate limiter unavailable") from None

    provider = CollectorProvider()
    inbound = SimulatedInboundMessage(
        from_number=payload.from_number,
        text=payload.text,
        message_type=MessageType.TEXT,
        external_message_id=payload.external_message_id,
        phone_number_id="baileys_demo",
    )

    # Conversation pré-créée uniquement pour les expéditeurs mappés. Pour les
    # nouveaux numéros, process_inbound_message gère l'onboarding et la
    # création de conversation elle-même.
    conversation = None
    if business is not None:
        conversation, _ = get_or_create_conversation(
            db,
            business=business,
            channel="baileys_demo",
            channel_user_id=payload.from_number,
        )

    lock_key = f"baileys:{business.id if business is not None else 'onboarding'}:{payload.from_number}"
    async with conversation_serialized(lock_key):
        result = await process_inbound_message(
            db,
            provider=provider,
            payload=inbound,
            channel="baileys_demo",
            authenticated_user=authenticated_user,
            conversation=conversation,
            sale_extraction_provider=sale_extraction_provider,
            financial_analysis_provider=financial_analysis_provider,
        )

    return {
        "messages": provider.messages,
        "duplicate": bool(getattr(result, "duplicate", False)),
    }
