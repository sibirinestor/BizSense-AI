"""API de vérification OTP commune, adaptée aux conventions /api/auth.

POST .../request   -> demande de code (canal explicite email|whatsapp)
POST .../confirm   -> vérification one-time, générique, protégée rejeu/concurrence
POST .../resend    -> renvoi après délai minimal 60 s, invalide l'ancien code

Conservée en plus des routes existantes (/api/auth/phone/verification/*,
/api/auth/otp/*, /api/auth/verify, /api/auth/resend-verification, ...).
CSRF protégé par get_current_active_user si session par cookie. RBAC/isolation
multi-tenant inchangés. Aucun code OTP en réponse, logs ou audit.
"""

from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_active_user, get_db
from app.core.config import get_settings
from app.core.client_ip import resolve_client_ip
from app.core.phone import canonicalize_phone_number, is_valid_e164
from app.models.merchant import User
from app.models.verification_request import (
    CHANNEL_EMAIL,
    CHANNEL_WHATSAPP,
    PURPOSE_CHANGE_EMAIL,
    PURPOSE_CHANGE_PHONE,
    PURPOSE_VERIFY_CHANNEL,
)
from app.schemas.verification import (
    VerificationAcceptedResponse,
    VerificationConfirmPayload,
    VerificationRequestPayload,
    VerificationResendPayload,
    VerificationVerifiedResponse,
)
from app.services import otp_service
from app.services.audit_service import record_audit
from app.services.otp_service import OtpError, OtpProviderUnavailable, OtpRateLimitError
from app.services.verification_delivery import deliver_otp

logger = logging.getLogger(__name__)

router = APIRouter(tags=["verification"])

GENERIC_REQUEST_MESSAGE = (
    "Si la demande est valide, un code de vérification a été envoyé. "
    "Vérifiez votre boîte de réception."
)
GENERIC_INVALID_MESSAGE = "Code de vérification invalide ou expiré."


def _client_ip(request: Request) -> str:
    return resolve_client_ip(
        getattr(getattr(request, "client", None), "host", None),
        request.headers.get("x-forwarded-for"),
        get_settings().forwarded_allow_ips,
    )


def _own_destination(user: User, channel: str, purpose: str) -> str | None:
    if channel == CHANNEL_EMAIL:
        if purpose == PURPOSE_CHANGE_EMAIL:
            return otp_service.normalize_destination(CHANNEL_EMAIL, getattr(user, "pending_email", None))
        return otp_service.normalize_destination(CHANNEL_EMAIL, user.email)
    if channel == CHANNEL_WHATSAPP:
        if purpose == PURPOSE_CHANGE_PHONE:
            return otp_service.normalize_destination(CHANNEL_WHATSAPP, getattr(user, "pending_phone", None))
        return otp_service.normalize_destination(CHANNEL_WHATSAPP, user.phone_e164)
    return None


def _validate_requested_destination(user: User, channel: str, destination: str | None, purpose: str) -> str:
    own = _own_destination(user, channel, purpose)
    if not own:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Destination de vérification invalide ou absente.",
        )
    if destination is not None:
        normalized = otp_service.normalize_destination(channel, destination)
        if not normalized or normalized != own:
            # Ne pas révéler si un compte tiers existe ; seul le propriétaire connaît son champ.
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Destination de vérification invalide ou absente.",
            )
    return own


def _raise_otp(exc: OtpError) -> None:
    raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc


async def _request(
    payload: VerificationRequestPayload | VerificationResendPayload,
    request: Request,
    db: Session,
    current_user: User,
    *,
    resend: bool,
) -> VerificationAcceptedResponse:
    channel = payload.channel
    destination = _validate_requested_destination(current_user, channel, payload.destination, payload.purpose)
    ip = _client_ip(request)
    try:
        if resend:
            issued = otp_service.resend_otp(
                db,
                user=current_user,
                channel=channel,
                purpose=payload.purpose,
                destination=destination,
                ip=ip,
                verification_id=getattr(payload, "verification_id", None),
            )
        else:
            issued = otp_service.request_otp(
                db,
                user=current_user,
                channel=channel,
                purpose=payload.purpose,
                destination=destination,
                ip=ip,
            )
    except OtpRateLimitError as exc:
        db.rollback()
        raise HTTPException(
            status_code=429,
            detail=exc.message,
            headers={"Retry-After": str(exc.retry_after)},
        ) from exc
    except OtpError as exc:
        db.rollback()
        _raise_otp(exc)

    # Livraison via fournisseur ; le code n'est jamais loggé/renvoyé. Si la
    # livraison échoue, on annule la demande (pas de code actif orphelin).
    try:
        await deliver_otp(issued, destination=destination, settings=get_settings())
    except OtpProviderUnavailable:
        # Pas de rollback : cela annulerait aussi les compteurs de limitation
        # déjà consommés. Le code est invalidé puis la transaction est validée.
        otp_service.cancel_otp(db, verification_id=issued.verification_id, user_id=current_user.id)
        db.commit()
        logger.warning(
            "OTP delivery unavailable (channel=%s, user=%s)", channel, current_user.id
        )
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Verification message could not be sent.",
        ) from None
    except Exception:  # noqa: BLE001 - aucun détail fournisseur ne doit fuiter
        otp_service.cancel_otp(db, verification_id=issued.verification_id, user_id=current_user.id)
        db.commit()
        logger.warning("OTP delivery failed (channel=%s, user=%s)", channel, current_user.id)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Verification message could not be sent.",
        ) from None

    db.commit()
    return VerificationAcceptedResponse(
        status="accepted",
        message=GENERIC_REQUEST_MESSAGE,
        channel=channel,
        verification_id=issued.verification_id,
        expires_in=issued.expires_in,
        resend_after=issued.resend_after,
    )


@router.post("/request", response_model=VerificationAcceptedResponse)
async def verification_request(
    payload: VerificationRequestPayload,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
) -> VerificationAcceptedResponse:
    return await _request(payload, request, db, current_user, resend=False)


@router.post("/resend", response_model=VerificationAcceptedResponse)
async def verification_resend(
    payload: VerificationResendPayload,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
) -> VerificationAcceptedResponse:
    return await _request(payload, request, db, current_user, resend=True)


@router.post("/confirm", response_model=VerificationVerifiedResponse)
def verification_confirm(
    payload: VerificationConfirmPayload,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
) -> VerificationVerifiedResponse:
    ip = _client_ip(request)
    try:
        verified = otp_service.confirm_otp(
            db,
            user=current_user,
            channel=payload.channel,
            code=payload.code,
            purpose=payload.purpose,
            verification_id=payload.verification_id,
            ip=ip,
        )
    except OtpRateLimitError as exc:
        db.commit()
        raise HTTPException(status_code=429, detail=exc.message) from exc
    except OtpError as exc:
        # Conserver le compteur de tentatives malgré l'échec.
        db.commit()
        _raise_otp(exc)

    if verified.purpose == PURPOSE_VERIFY_CHANNEL:
        try:
            otp_service.mark_channel_verified(
                db, user=current_user, channel=verified.channel, purpose=verified.purpose
            )
        except OtpError as exc:
            db.commit()
            _raise_otp(exc)
    elif verified.purpose == PURPOSE_CHANGE_EMAIL and verified.channel == CHANNEL_EMAIL:
        try:
            otp_service.apply_email_change(db, user=current_user)
        except OtpError as exc:
            db.commit()
            _raise_otp(exc)
    elif verified.purpose == PURPOSE_CHANGE_PHONE and verified.channel == CHANNEL_WHATSAPP:
        try:
            otp_service.apply_phone_change(db, user=current_user)
        except OtpError as exc:
            db.commit()
            _raise_otp(exc)
    else:
        raise HTTPException(status_code=400, detail="Code de vérification invalide ou expiré.")
    record_audit(
        db,
        action="verification.confirm",
        resource_type="user",
        resource_id=current_user.id,
        actor=current_user,
        request=request,
        metadata={"channel": verified.channel, "purpose": verified.purpose},
    )
    db.commit()
    db.refresh(current_user)
    return VerificationVerifiedResponse(status="verified", channel=verified.channel, verified=True)


# Phone strict validation helper (E.164 ; pas d'hypothèse valide uniquement +228).
def normalize_e164_phone(raw: str) -> str:
    canon = canonicalize_phone_number(raw, default_region="TG")
    if canon.is_ambiguous or not canon.e164 or not is_valid_e164(canon.e164):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Numéro de téléphone invalide. Utilisez le format E.164 (ex. +228 90 00 00 00).",
        )
    return canon.e164
