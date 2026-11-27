"""Liaison sécurisée entre un compte Web et un numéro WhatsApp.

Le numéro n'est jamais associé automatiquement sur simple message : le
commerçant génère depuis son compte un code temporaire, à usage unique, puis
l'envoie depuis le numéro WhatsApp à lier. Seule l'empreinte du code est
stockée.
"""

from __future__ import annotations

import hashlib
import re
import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from app.core.phone import canonicalize_phone_number, legacy_normalize_phone_number
from app.models.merchant import Business, User, WhatsAppIdentity, WhatsAppLinkCode
from app.services.audit_service import record_audit
from app.services.conversation_service import SIMULATED_PHONE_NUMBER_ID
from app.services.identity_service import IdentityConflict, ensure_identity_e164, ensure_user_phone_e164, record_identity_conflict
from app.services.phone_verification_service import METHOD_WHATSAPP_LINK, mark_whatsapp_possession


def normalize_phone_number(value: str) -> str:
    return legacy_normalize_phone_number(value)


def _reassignment_blocker(
    db: Session,
    *,
    identity: WhatsAppIdentity,
    claimant: User,
    wa_id_e164: str | None,
) -> tuple[str | None, str | None]:
    """Retourne (user_id_blockeur, raison) si la réattribution est ambiguë."""
    if wa_id_e164 is None:
        return identity.user_id, "canonical_number_unresolved"
    current_owner_claims = db.execute(
        select(User.id).where(
            User.id == identity.user_id, User.phone_e164 == wa_id_e164
        )
    ).scalars().first()
    if current_owner_claims is not None:
        return current_owner_claims, "phone_claimed_by_current_owner"
    other_claim = db.execute(
        select(User.id).where(
            User.phone_e164 == wa_id_e164, User.id != claimant.id
        )
    ).scalars().first()
    if other_claim is not None:
        return other_claim, "phone_claimed_by_other_account"
    return None, None


def _revoke_stale_proof(
    db: Session,
    *,
    previous_owner: User | None,
    phone_e164: str | None,
    actor: User,
) -> bool:
    """Efface atomiquement une preuve devenue obsolète après réattribution."""
    if previous_owner is None or not phone_e164:
        return False
    if previous_owner.phone_verified_e164 != phone_e164:
        return False
    previous_owner.phone_verified_at = None
    previous_owner.phone_verification_method = None
    previous_owner.phone_verified_e164 = None
    record_audit(
        db,
        action="whatsapp.identity.proof_revoked",
        resource_type="user",
        resource_id=previous_owner.id,
        actor=actor,
        metadata={"phone_e164": phone_e164, "reason": "identity_reassigned"},
    )
    return True

LINK_CODE_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"
LINK_CODE_LENGTH = 8
LINK_CODE_TTL_MINUTES = 10
_LINK_COMMAND_RE = re.compile(
    rf"^\s*lier\s+([{LINK_CODE_ALPHABET}]{{4}})[\s-]?([{LINK_CODE_ALPHABET}]{{4}})\s*[.!]?\s*$",
    re.IGNORECASE,
)

LINK_INVALID_MESSAGE = (
    "Ce code de liaison est invalide ou expiré. "
    "Génère un nouveau code dans BizSense, page « Assistant WhatsApp »."
)


class WhatsAppLinkError(ValueError):
    def __init__(self, message: str, *, status_code: int = 400) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code


@dataclass(frozen=True)
class ReassignmentRefusal:
    """Données du refus, persistées par l'appelant dans une transaction dédiée."""

    identity_id: str
    business_id: str
    claimant_user_id: str
    previous_user_id: str | None
    blocker_user_id: str | None
    reason: str
    raw_phone: str
    phone_e164: str | None
    link_code_id: str


class WhatsAppIdentityReassignmentBlocked(WhatsAppLinkError):
    """Réattribution refusée : aucune écriture métier n'a été effectuée."""

    def __init__(self, message: str, *, refusal: ReassignmentRefusal) -> None:
        super().__init__(message, status_code=409)
        self.refusal = refusal


def persist_reassignment_refusal(db: Session, refusal: ReassignmentRefusal) -> None:
    """Persiste le conflit et l'audit du refus, et rien d'autre.

    À appeler sur une session fraîche ou après ``db.rollback()`` : la transaction
    ne contient alors que la trace du refus, jamais les écritures métier en
    attente chez l'appelant.
    """
    record_identity_conflict(
        db,
        IdentityConflict(
            conflict_type="whatsapp_identity_reassignment_blocked",
            raw_phone=refusal.raw_phone,
            phone_e164=refusal.phone_e164,
            user_id=refusal.claimant_user_id,
            whatsapp_identity_id=refusal.identity_id,
            business_id=refusal.business_id,
            details={
                "reason": refusal.reason,
                "blocker_user_id": refusal.blocker_user_id,
                "previous_user_id": refusal.previous_user_id,
                "claimant_user_id": refusal.claimant_user_id,
                "link_code_id": refusal.link_code_id,
            },
        ),
    )
    record_audit(
        db,
        action="whatsapp.identity.reassignment_blocked",
        resource_type="whatsapp_identity",
        resource_id=refusal.identity_id,
        business_id=refusal.business_id,
        status="failure",
        metadata={"reason": refusal.reason, "link_code_id": refusal.link_code_id},
    )
    db.commit()


@dataclass(frozen=True)
class LinkCodeResult:
    code: str
    expires_at: datetime
    business_id: str


@dataclass(frozen=True)
class LinkedAccount:
    user: User
    business: Business
    identity: WhatsAppIdentity


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def normalize_link_code(value: str) -> str:
    return re.sub(r"[^A-Z0-9]", "", (value or "").upper())


def _hash_code(value: str) -> str:
    return hashlib.sha256(normalize_link_code(value).encode("utf-8")).hexdigest()


def _new_code() -> str:
    raw = "".join(secrets.choice(LINK_CODE_ALPHABET) for _ in range(LINK_CODE_LENGTH))
    return f"{raw[:4]}-{raw[4:]}"


def parse_link_command(text: str | None) -> str | None:
    match = _LINK_COMMAND_RE.match(text or "")
    return (match.group(1) + match.group(2)).upper() if match else None


def extract_link_code(text: str) -> str | None:
    """Retourne le code si le message est une commande de liaison explicite."""
    parsed = parse_link_command(text)
    if parsed:
        return parsed
    cleaned = (text or "").strip()
    match = re.match(
        r"^(?:lier|link|associer|connecter)\s*[:=]?\s*([A-Za-z0-9][A-Za-z0-9\s\-]{6,20})$",
        cleaned,
        re.IGNORECASE,
    )
    if not match:
        return None
    code = normalize_link_code(match.group(1))
    return code if len(code) == LINK_CODE_LENGTH else None


def create_link_code(
    db: Session, *, user: User, business_id: str, now: datetime | None = None
) -> LinkCodeResult:
    business = db.get(Business, business_id)
    if business is None or business.owner_user_id != user.id:
        raise WhatsAppLinkError("Commerce introuvable.", status_code=404)

    now_dt = now or utcnow()
    # Un seul code actif à la fois : les précédents sont supprimés, comme dans
    # la version d'intégration WhatsApp, pour ne pas laisser plusieurs codes
    # valides en circulation.
    db.execute(
        delete(WhatsAppLinkCode).where(
            WhatsAppLinkCode.user_id == user.id,
            WhatsAppLinkCode.used_at.is_(None),
        )
    )

    code = _new_code()
    expires_at = now_dt + timedelta(minutes=LINK_CODE_TTL_MINUTES)
    db.add(
        WhatsAppLinkCode(
            user_id=user.id,
            business_id=business_id,
            code_hash=_hash_code(code),
            expires_at=expires_at,
            created_at=now_dt,
        )
    )
    db.flush()
    return LinkCodeResult(code=code, expires_at=expires_at, business_id=business_id)


def _as_utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def consume_link_code(
    db: Session,
    *,
    code: str,
    wa_id: str,
    phone_number_id: str | None = None,
    display_phone_number: str | None = None,
    now: datetime | None = None,
) -> LinkedAccount:
    """Consomme atomiquement le code et lie le numéro au compte Web.

    Le code est vérifié avant toute écriture. Un code inconnu, expiré ou déjà
    utilisé est refusé sans révéler lequel des trois cas s'applique.
    """
    normalized = normalize_link_code(code)
    if len(normalized) != LINK_CODE_LENGTH:
        raise WhatsAppLinkError("Code de liaison invalide ou expiré.", status_code=400)

    now_dt = now or utcnow()
    row = db.execute(
        select(WhatsAppLinkCode).where(
            WhatsAppLinkCode.code_hash == _hash_code(normalized),
            WhatsAppLinkCode.used_at.is_(None),
        )
    ).scalar_one_or_none()
    if row is None:
        raise WhatsAppLinkError("Code de liaison invalide ou expiré.", status_code=400)

    expires_at = _as_utc(row.expires_at)
    if expires_at is None or expires_at <= now_dt:
        row.used_at = now_dt
        db.flush()
        raise WhatsAppLinkError("Code de liaison invalide ou expiré.", status_code=400)

    user = db.get(User, row.user_id)
    business = db.get(Business, row.business_id)
    if (
        user is None
        or business is None
        or not user.is_active
        or business.owner_user_id != user.id
    ):
        db.rollback()
        raise WhatsAppLinkError("Code de liaison invalide ou expiré.", status_code=400)

    normalized_wa_id = legacy_normalize_phone_number(wa_id)
    canon = canonicalize_phone_number(wa_id)
    wa_id_e164 = canon.e164 if not canon.is_ambiguous else None
    if not normalized_wa_id:
        db.rollback()
        raise WhatsAppLinkError("Numéro WhatsApp invalide.", status_code=400)

    stmt = select(WhatsAppIdentity).where(WhatsAppIdentity.wa_id == normalized_wa_id)
    if phone_number_id:
        stmt = stmt.where(WhatsAppIdentity.phone_number_id == phone_number_id)
    else:
        stmt = stmt.order_by(WhatsAppIdentity.created_at.desc())
    identity = db.execute(stmt).scalars().first()

    if identity is None and wa_id_e164:
        stmt_e164 = select(WhatsAppIdentity).where(WhatsAppIdentity.wa_id_e164 == wa_id_e164)
        if phone_number_id:
            stmt_e164 = stmt_e164.where(WhatsAppIdentity.phone_number_id == phone_number_id)
        identity = db.execute(stmt_e164.order_by(WhatsAppIdentity.created_at.desc())).scalars().first()

    if identity is None and phone_number_id:
        identity = db.execute(
            select(WhatsAppIdentity)
            .where(
                WhatsAppIdentity.wa_id == normalized_wa_id,
                WhatsAppIdentity.phone_number_id.is_(None),
            )
            .order_by(WhatsAppIdentity.created_at.asc())
        ).scalars().first()

    # Réattribution : refusée avant toute modification si le numéro canonique
    # est déjà revendiqué par un autre compte. Le code n'est pas consommé.
    previous_owner = db.get(User, identity.user_id) if identity is not None else None
    if identity is not None and identity.user_id != user.id:
        blocker_id, reason = _reassignment_blocker(
            db, identity=identity, claimant=user, wa_id_e164=wa_id_e164
        )
        if blocker_id is not None:
            # Aucune écriture ni commit ici : le service reste neutre. L'appelant
            # annule sa transaction puis persiste la trace dans une transaction
            # dédiée, sans valider de modifications métier étrangères.
            raise WhatsAppIdentityReassignmentBlocked(
                "Ce numéro est déjà rattaché à un autre compte. "
                "Aucune donnée n'a été déplacée : une résolution contrôlée est nécessaire.",
                refusal=ReassignmentRefusal(
                    identity_id=identity.id,
                    business_id=business.id,
                    claimant_user_id=user.id,
                    previous_user_id=previous_owner.id if previous_owner else None,
                    blocker_user_id=blocker_id,
                    reason=reason or "unknown",
                    raw_phone=wa_id,
                    phone_e164=wa_id_e164,
                    link_code_id=row.id,
                ),
            )

    # Consommation atomique : deux messages concurrents ne peuvent pas réussir.
    consumed = db.execute(
        update(WhatsAppLinkCode)
        .where(
            WhatsAppLinkCode.id == row.id,
            WhatsAppLinkCode.used_at.is_(None),
            WhatsAppLinkCode.expires_at > now_dt,
        )
        .values(used_at=now_dt)
        .execution_options(synchronize_session=False)
    )
    if consumed.rowcount != 1:
        db.rollback()
        raise WhatsAppLinkError("Code de liaison invalide ou expiré.", status_code=400)

    if identity is None:
        identity = WhatsAppIdentity(
            user_id=user.id,
            business_id=business.id,
            wa_id=normalized_wa_id,
            wa_id_e164=wa_id_e164,
            phone_number_id=phone_number_id,
            display_phone_number=display_phone_number or normalized_wa_id,
            is_primary=True,
            verification_method="link_code",
            verified_at=now_dt,
        )
        db.add(identity)
    else:
        # Le code prouve la possession du numéro : le rattachement est explicite
        # et auditable. Procédure contrôlée - pas de fusion automatique de comptes.
        previous_user_id = identity.user_id
        previous_business_id = identity.business_id
        identity.user_id = user.id
        identity.business_id = business.id
        if wa_id_e164 and not identity.wa_id_e164:
            identity.wa_id_e164 = wa_id_e164
        if phone_number_id and not identity.phone_number_id:
            identity.phone_number_id = phone_number_id
        if display_phone_number and not identity.display_phone_number:
            identity.display_phone_number = display_phone_number
        identity.verification_method = "link_code"
        identity.verified_at = now_dt
        if previous_user_id != user.id:
            # Réattribution legacy autorisée : aucune preuve ne survit au transfert.
            _revoke_stale_proof(
                db,
                previous_owner=previous_owner,
                phone_e164=identity.wa_id_e164 or wa_id_e164,
                actor=user,
            )
            record_identity_conflict(
                db,
                IdentityConflict(
                    conflict_type="whatsapp_identity_reassigned_with_proof",
                    raw_phone=wa_id,
                    phone_e164=wa_id_e164,
                    user_id=user.id,
                    whatsapp_identity_id=identity.id,
                    business_id=business.id,
                    details={
                        "previous_user_id": previous_user_id,
                        "previous_business_id": previous_business_id,
                        "proof": "link_code",
                        "link_code_id": row.id,
                    },
                ),
            )

    if wa_id_e164:
        ensure_user_phone_e164(db, user, wa_id_e164)
    ensure_identity_e164(db, identity, raw=wa_id)
    # Le code de liaison prouve la possession du numéro depuis WhatsApp.
    mark_whatsapp_possession(
        db,
        user=user,
        phone_e164=identity.wa_id_e164,
        method=METHOD_WHATSAPP_LINK,
        now=now_dt,
    )

    row.used_at = now_dt
    db.flush()
    record_audit(
        db,
        action="whatsapp.identity.linked",
        resource_type="whatsapp_identity",
        resource_id=identity.id,
        business_id=business.id,
        actor=user,
        metadata={
            "wa_id": normalized_wa_id,
            "wa_id_e164": wa_id_e164,
            "phone_number_id": phone_number_id,
            "link_code_id": row.id,
        },
    )
    db.flush()
    return LinkedAccount(user=user, business=business, identity=identity)


def redeem_link_code(db: Session, *, code: str, wa_id: str, phone_number_id: str) -> str:
    """Consomme le code et retourne le message à envoyer au commerçant."""
    try:
        linked = consume_link_code(
            db,
            code=code,
            wa_id=wa_id,
            phone_number_id=phone_number_id,
            display_phone_number=wa_id,
        )
    except WhatsAppIdentityReassignmentBlocked as exc:
        # Annule les écritures en attente, puis trace le refus seul.
        db.rollback()
        persist_reassignment_refusal(db, exc.refusal)
        return exc.message or LINK_INVALID_MESSAGE
    except WhatsAppLinkError as exc:
        db.rollback()
        return exc.message or LINK_INVALID_MESSAGE

    db.commit()
    return (
        f"C'est fait ✅ Ce numéro est relié à « {linked.business.name} ».\n\n"
        "Les opérations que tu confirmes ici apparaîtront dans ton tableau de bord."
    )


def _real_identities(user_id: str):
    # Exclut le simulateur et les anciennes lignes sans phone_number_id.
    return select(WhatsAppIdentity).where(
        WhatsAppIdentity.user_id == user_id,
        WhatsAppIdentity.phone_number_id.is_not(None),
        WhatsAppIdentity.phone_number_id != SIMULATED_PHONE_NUMBER_ID,
    )


def list_linked_numbers(db: Session, *, user: User) -> list[str]:
    """Numéros réels reliés, masqués."""
    identities = db.execute(
        _real_identities(user.id).order_by(WhatsAppIdentity.created_at.asc())
    ).scalars()
    masked: list[str] = []
    for identity in identities:
        digits = (identity.wa_id_e164 or identity.wa_id).lstrip("+")
        masked.append(f"+{digits[:3]} ••• {digits[-3:]}")
    return masked


def unlink_numbers(db: Session, *, user: User) -> int:
    identities = db.execute(_real_identities(user.id)).scalars().all()
    for identity in identities:
        record_audit(
            db,
            action="whatsapp.unlink",
            resource_type="whatsapp_identity",
            resource_id=identity.id,
            business_id=identity.business_id,
            actor=user,
        )
        db.delete(identity)
    db.commit()
    return len(identities)
