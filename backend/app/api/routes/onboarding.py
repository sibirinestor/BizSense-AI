"""Routes publiques du parcours d'inscription WhatsApp-first.

La seule route exposée ici échange un lien d'accès personnel contre un code de
connexion. Le lien ne connecte jamais directement : sans le code, aucune
session n'est créée.
"""

from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.deps import get_db, get_phone_verification_provider
from app.core.client_ip import resolve_client_ip
from app.core.config import get_settings, phone_code_exposure_allowed
from app.core.rate_limit import RateLimitUnavailable, SharedRateLimiter
from app.messaging.base import MessagingProvider
from app.messaging.simulated import SimulatedWhatsAppProvider
from app.services import otp_service
from app.services.otp_service import (
    CHANNEL_WHATSAPP,
    PURPOSE_LOGIN,
    OtpError,
)
from app.services.verification_delivery import deliver_whatsapp_otp
from app.services.whatsapp_access_service import AccessLinkError, exchange_access_link

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/onboarding", tags=["onboarding"])

# Un lien est déjà un secret aléatoire : ce limiteur borne seulement l'abus
# d'échanges et de renvois de codes depuis une même IP.
access_exchange_limiter = SharedRateLimiter(max_attempts=10, window_seconds=3600, prefix="onboarding-access")

GENERIC_ACCESS_LINK_MESSAGE = "Lien d'accès invalide ou expiré."


class AccessExchangeRequest(BaseModel):
    token: str = Field(min_length=16, max_length=256)


def _client_ip(request: Request) -> str:
    """IP réelle du client, y compris derrière le proxy de production."""
    return resolve_client_ip(
        getattr(getattr(request, "client", None), "host", None),
        request.headers.get("x-forwarded-for"),
        get_settings().forwarded_allow_ips,
    )


def _mask_phone(phone: str) -> str:
    digits = "".join(ch for ch in phone if ch.isdigit())
    if len(digits) < 6:
        return "••••"
    return f"+{digits[:-4]}••{digits[-2:]}"


@router.post("/access/exchange")
async def exchange_access(
    payload: AccessExchangeRequest,
    request: Request,
    db: Session = Depends(get_db),
    provider: MessagingProvider = Depends(get_phone_verification_provider),
):
    """Consomme un lien d'accès et envoie un code de connexion sur WhatsApp."""
    settings = get_settings()
    limiter_key = f"access-exchange:{_client_ip(request)}"
    try:
        blocked = access_exchange_limiter.consume(limiter_key)
    except RateLimitUnavailable as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Service temporairement indisponible.",
        ) from exc
    if blocked:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Trop de tentatives. Réessayez plus tard.",
            headers={"Retry-After": str(access_exchange_limiter.window_seconds)},
        )

    try:
        target = exchange_access_link(db, token=payload.token)
    except AccessLinkError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=GENERIC_ACCESS_LINK_MESSAGE,
        ) from None
    # La consommation du lien est rendue durable avant l'envoi : un échec
    # d'OTP ne doit jamais rendre le lien rejouable.
    db.commit()

    generic_failure = {
        "status": "accepted",
        "message": (
            "Lien accepté. Si aucun code n'arrive, demandez-en un nouveau "
            "depuis la page de connexion."
        ),
    }
    try:
        issued = otp_service.request_otp(
            db,
            user=target.user,
            channel=CHANNEL_WHATSAPP,
            purpose=PURPOSE_LOGIN,
            destination=target.phone_e164,
            ip=_client_ip(request),
        )
    except OtpError:
        # Lien consommé, aucun état de compte révélé. Le titulaire peut
        # redemander un code depuis la page de connexion.
        db.rollback()
        return generic_failure

    try:
        await deliver_whatsapp_otp(
            issued,
            destination=target.phone_e164 or "",
            provider=provider,
            settings=settings,
        )
    except Exception:  # noqa: BLE001 - aucun détail fournisseur ne doit fuiter
        otp_service.cancel_otp(
            db, verification_id=issued.verification_id, user_id=target.user.id
        )
        db.commit()
        logger.info("Access link exchanged but OTP delivery failed (user=%s)", target.user.id)
        return generic_failure

    db.commit()
    # Minimisation : le numéro complet n'est jamais renvoyé au navigateur.
    # Le titulaire du lien connaît son numéro et le saisit dans le formulaire.
    masked = _mask_phone(target.phone_e164 or "")
    simulated = isinstance(provider, SimulatedWhatsAppProvider)
    response: dict = {
        "status": "simulated" if simulated else "sent",
        "phone_masked": masked,
        "expires_in": issued.expires_in,
        "message": (
            f"Un code de connexion vient d'être envoyé sur WhatsApp au numéro {masked}. "
            "Saisissez votre numéro complet, puis ce code."
        ),
    }
    if phone_code_exposure_allowed(settings) and issued.code:
        response["code"] = issued.code
    return response
