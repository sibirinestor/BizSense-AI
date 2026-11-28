"""Envoi d'un code de connexion par WhatsApp.

Partagé par la page de connexion Web et par l'échange d'un lien d'accès, pour
que les deux chemins appliquent exactement les mêmes règles : code hashé,
durée de vie configurée, aucun code journalisé, rôle vérifié par l'appelant.
"""

from __future__ import annotations

from dataclasses import dataclass
import logging

from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.messaging.base import MessagingProvider
from app.messaging.simulated import SimulatedWhatsAppProvider
from app.models.merchant import User
from app.services.phone_verification_service import (
    PURPOSE_LOGIN_OTP,
    PhoneVerificationError,
    build_verification_message,
    issue_code,
)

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
    """Émet puis envoie un code de connexion. Ne lève jamais."""
    settings = get_settings()
    ttl_minutes = int(settings.phone_verification_code_ttl_minutes)
    expires_in = ttl_minutes * 60
    if not user.phone_e164:
        return LoginOtpDelivery(DELIVERY_FAILED, None, expires_in)
    try:
        issued = issue_code(db, user=user, purpose=PURPOSE_LOGIN_OTP)
        await provider.send_text(
            user.phone_e164, build_verification_message(issued.code, ttl_minutes)
        )
        db.commit()
    except PhoneVerificationError:
        db.rollback()
        return LoginOtpDelivery(DELIVERY_FAILED, None, expires_in)
    except Exception:  # noqa: BLE001 - aucun détail fournisseur ne doit fuiter
        db.rollback()
        logger.warning(
            "Login OTP delivery failed (user=%s, provider=%s)",
            user.id,
            type(provider).__name__,
        )
        return LoginOtpDelivery(DELIVERY_FAILED, None, expires_in)
    status = (
        DELIVERY_SIMULATED
        if isinstance(provider, SimulatedWhatsAppProvider)
        else DELIVERY_SENT
    )
    return LoginOtpDelivery(status, issued.code, expires_in)
