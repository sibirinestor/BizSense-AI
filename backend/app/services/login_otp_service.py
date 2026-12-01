"""Envoi d'un code de connexion par WhatsApp.

Conservé pour compatibilité d'import, mais délègue entièrement au service OTP
central : aucune émission ni validation OTP propre à ce module. Le code reste
hashé, lié au purpose ``login``, à durée de vie plafonnée et jamais journalisé.
"""

from __future__ import annotations

from dataclasses import dataclass
import logging

from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.messaging.base import MessagingProvider
from app.messaging.simulated import SimulatedWhatsAppProvider
from app.models.merchant import User
from app.services import otp_service
from app.services.otp_service import CHANNEL_WHATSAPP, PURPOSE_LOGIN
from app.services.verification_delivery import deliver_whatsapp_otp

logger = logging.getLogger(__name__)

DELIVERY_SENT = "sent"
DELIVERY_SIMULATED = "simulated"
DELIVERY_FAILED = "failed"


@dataclass(frozen=True)
class LoginOtpDelivery:
    status: str
    code: str | None
    expires_in: int

    @property
    def delivered(self) -> bool:
        return self.status != DELIVERY_FAILED


async def send_login_otp(
    db: Session, *, user: User, provider: MessagingProvider
) -> LoginOtpDelivery:
    """Émet puis envoie un code de connexion via le service OTP central."""
    settings = get_settings()
    if not user.phone_e164:
        return LoginOtpDelivery(DELIVERY_FAILED, None, otp_service.TTL_SECONDS)
    try:
        issued = otp_service.request_otp(
            db,
            user=user,
            channel=CHANNEL_WHATSAPP,
            purpose=PURPOSE_LOGIN,
            destination=user.phone_e164,
        )
        await deliver_whatsapp_otp(
            issued,
            destination=user.phone_e164,
            provider=provider,
            settings=settings,
        )
        db.commit()
    except Exception:  # noqa: BLE001 - aucun détail fournisseur ne doit fuiter
        db.rollback()
        logger.warning(
            "Login OTP delivery failed (user=%s, provider=%s)",
            user.id,
            type(provider).__name__,
        )
        return LoginOtpDelivery(DELIVERY_FAILED, None, otp_service.TTL_SECONDS)
    status = (
        DELIVERY_SIMULATED
        if isinstance(provider, SimulatedWhatsAppProvider)
        else DELIVERY_SENT
    )
    return LoginOtpDelivery(status, issued.code, issued.expires_in)
