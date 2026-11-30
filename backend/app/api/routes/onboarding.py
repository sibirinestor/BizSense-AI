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
from app.core.rate_limit import SharedRateLimiter
from app.messaging.base import MessagingProvider
from app.services.login_otp_service import DELIVERY_FAILED, send_login_otp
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
    if access_exchange_limiter.is_blocked(limiter_key):
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Trop de tentatives. Réessayez plus tard.",
        )
    access_exchange_limiter.record_failure(limiter_key)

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

    delivery = await send_login_otp(db, user=target.user, provider=provider)
    if delivery.status == DELIVERY_FAILED:
        # Le lien est consommé. Réponse générique : aucun état de compte n'est
        # révélé, et le code peut être redemandé depuis la page de connexion.
        logger.info("Access link exchanged but OTP delivery failed (user=%s)", target.user.id)
        return {
            "status": "accepted",
            "message": (
                "Lien accepté. Si aucun code n'arrive, demandez-en un nouveau "
                "depuis la page de connexion."
            ),
        }

    # Minimisation : le numéro complet n'est jamais renvoyé au navigateur.
    # Le titulaire du lien connaît son numéro et le saisit dans le formulaire.
    masked = _mask_phone(target.phone_e164)
    response: dict = {
        "status": delivery.status,
        "phone_masked": masked,
        "expires_in": delivery.expires_in,
        "message": (
            f"Un code de connexion vient d'être envoyé sur WhatsApp au numéro {masked}. "
            "Saisissez votre numéro complet, puis ce code."
        ),
    }
    if phone_code_exposure_allowed(settings) and delivery.code:
        response["code"] = delivery.code
    return response
