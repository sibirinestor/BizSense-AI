from datetime import datetime, timezone

from sqlalchemy import or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.conversation import Conversation, Message
from app.models.enums import ConversationState, MessageDirection, MessageStatus, MessageType
from app.models.merchant import Business, User, WhatsAppIdentity
from app.core.channels import VOICE_CHANNEL, WEB_TEXT_CHANNEL
from app.core.phone import canonicalize_phone_number, legacy_normalize_phone_number, phone_lookup_candidates
from app.services.authorization_service import get_user_business_ids
from app.services.identity_service import (
    IdentityConflict,
    ensure_identity_e164,
    ensure_user_phone_e164,
    find_identity_by_wa,
    record_identity_conflict,
)
from app.services.phone_verification_service import (
    METHOD_WHATSAPP_META,
    mark_whatsapp_possession,
)

# Les identités du simulateur ne doivent jamais recevoir de messages Meta réels.
SIMULATED_PHONE_NUMBER_ID = "simulated"

# `VOICE_CHANNEL` (canal vocal web) est défini dans app.core.channels et
# réexporté ici pour les modules qui importent déjà ce service.


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _mark_meta_possession(
    db: Session,
    *,
    user: User,
    identity: WhatsAppIdentity,
    phone_number_id: str | None,
) -> None:
    """Une livraison Meta réelle prouve la possession du numéro.

    Le simulateur n'est jamais une preuve : le numéro y est saisi librement.
    """
    if not phone_number_id or phone_number_id == SIMULATED_PHONE_NUMBER_ID:
        return
    mark_whatsapp_possession(
        db,
        user=user,
        phone_e164=identity.wa_id_e164,
        method=METHOD_WHATSAPP_META,
    )


def _create_isolated_whatsapp_user(
    db: Session,
    *,
    wa_id: str,
    wa_id_e164: str | None,
    sender_name: str | None,
) -> User:
    """Crée un compte WhatsApp isolé sans jamais revendiquer un numéro déjà pris.

    Un numéro identique à celui d'un compte Web ne rattache pas les comptes et ne
    doit pas faire échouer le webhook sur la contrainte d'unicité.
    """
    phone_number = (
        wa_id
        if db.execute(select(User.id).where(User.phone_number == wa_id)).scalars().first()
        is None
        else None
    )
    assign_e164 = wa_id_e164
    if wa_id_e164 is not None:
        owner = db.execute(select(User).where(User.phone_e164 == wa_id_e164)).scalars().first()
        if owner is not None:
            assign_e164 = None
            record_identity_conflict(
                db,
                IdentityConflict(
                    conflict_type="whatsapp_phone_e164_withheld",
                    raw_phone=wa_id,
                    phone_e164=wa_id_e164,
                    user_id=owner.id,
                    details={
                        "reason": "phone_e164_owned_by_another_account",
                        "source": "get_or_create_merchant",
                    },
                ),
            )

    user = User(phone_number=phone_number, phone_e164=assign_e164, display_name=sender_name)
    db.add(user)
    try:
        with db.begin_nested():
            db.flush()
    except IntegrityError:
        # Course concurrente sur phone_number/phone_e164 : repli sans revendication.
        if user in db:
            db.expunge(user)
        user = User(phone_number=None, phone_e164=None, display_name=sender_name)
        db.add(user)
        db.flush()
    return user


def normalize_phone_number(value: str) -> str:
    """Compatibilité historique: normalisation légère sans deviner le pays.

    Les nouveaux chemins d'identité doivent utiliser app.core.phone.
    """
    return legacy_normalize_phone_number(value)


def get_or_create_merchant(
    db: Session,
    *,
    wa_id: str,
    display_phone_number: str | None = None,
    sender_name: str | None = None,
    phone_number_id: str | None = None,
) -> tuple[User, Business, WhatsAppIdentity]:
    raw_wa_id = wa_id
    wa_id = normalize_phone_number(wa_id)
    canon = canonicalize_phone_number(raw_wa_id)
    wa_id_e164 = canon.e164 if not canon.is_ambiguous else None
    if canon.is_ambiguous:
        record_identity_conflict(
            db,
            IdentityConflict(
                conflict_type="whatsapp_wa_id_ambiguous",
                raw_phone=raw_wa_id,
                phone_e164=None,
                details={"reason": canon.reason, "source": "get_or_create_merchant"},
            ),
        )

    identity = find_identity_by_wa(db, wa_id=wa_id, phone_number_id=phone_number_id)

    if identity:
        user = db.get(User, identity.user_id)
        business = db.get(Business, identity.business_id)
        if user and business:
            if sender_name and not user.display_name:
                user.display_name = sender_name
            if display_phone_number and not identity.display_phone_number:
                identity.display_phone_number = display_phone_number
            if phone_number_id and not identity.phone_number_id:
                identity.phone_number_id = phone_number_id
            ensure_identity_e164(db, identity, raw=wa_id)
            ensure_user_phone_e164(db, user, wa_id_e164 or wa_id)
            _mark_meta_possession(db, user=user, identity=identity, phone_number_id=phone_number_id)
            db.flush()
            return user, business, identity

    # Ne jamais associer automatiquement un numéro à un compte Web sur simple
    # correspondance téléphonique. Seul un compte WhatsApp (sans mot de passe web)
    # peut être réutilisé; sinon on isole et on journalise le conflit.
    phone_owner = None
    if wa_id_e164:
        phone_owner = db.execute(select(User).where(User.phone_e164 == wa_id_e164)).scalars().first()
    if phone_owner is None:
        phone_owner = db.execute(select(User).where(User.phone_number == wa_id)).scalars().first()

    if phone_owner is not None and phone_owner.hashed_password is not None:
        record_identity_conflict(
            db,
            IdentityConflict(
                conflict_type="web_account_phone_match_unverified",
                raw_phone=raw_wa_id,
                phone_e164=wa_id_e164,
                user_id=phone_owner.id,
                details={
                    "reason": "hashed_password_present",
                    "phone_number_id": phone_number_id,
                    "source": "get_or_create_merchant",
                },
            ),
        )
        phone_owner = None

    # WhatsApp existant pour ce numéro mais compte Web exclu. Le simulateur
    # n'est jamais une preuve de possession du numéro.
    if phone_owner is None:
        candidates = phone_lookup_candidates(raw_wa_id)
        phone_owner = db.execute(
            select(User)
            .join(WhatsAppIdentity, WhatsAppIdentity.user_id == User.id)
            .where(
                (WhatsAppIdentity.wa_id.in_(candidates))
                | (WhatsAppIdentity.wa_id_e164 == wa_id_e164 if wa_id_e164 else WhatsAppIdentity.wa_id.in_(candidates)),
                User.hashed_password.is_(None),
                or_(
                    WhatsAppIdentity.phone_number_id.is_(None),
                    WhatsAppIdentity.phone_number_id != SIMULATED_PHONE_NUMBER_ID,
                ),
            )
            .order_by(User.created_at.asc())
        ).scalars().first()

    user = phone_owner
    e164_claimed = bool(wa_id_e164) and (
        db.execute(select(User.id).where(User.phone_e164 == wa_id_e164)).scalars().first()
        is not None
    )
    if user is None:
        user = _create_isolated_whatsapp_user(
            db, wa_id=wa_id, wa_id_e164=wa_id_e164, sender_name=sender_name
        )
    elif sender_name and not user.display_name:
        user.display_name = sender_name

    # Un numéro déjà revendiqué n'est jamais réattribué : le conflit est tracé
    # par _create_isolated_whatsapp_user et l'unicité en base reste intacte.
    if wa_id_e164 and not e164_claimed:
        ensure_user_phone_e164(db, user, wa_id_e164)

    business_ids = get_user_business_ids(db, user)
    business = db.get(Business, business_ids[0]) if business_ids else None
    if business is None:
        business = Business(
            owner_user_id=user.id,
            name=f"Commerce de {sender_name}" if sender_name else "Mon commerce",
        )
        db.add(business)
        db.flush()

    # Réutiliser une identité historique du même commerce (même numéro, autre forme).
    candidates = phone_lookup_candidates(raw_wa_id)
    legacy_stmt = select(WhatsAppIdentity).where(
        WhatsAppIdentity.user_id == user.id,
        WhatsAppIdentity.business_id == business.id,
        WhatsAppIdentity.wa_id.in_(candidates),
    )
    if phone_number_id:
        legacy_stmt = legacy_stmt.where(WhatsAppIdentity.phone_number_id == phone_number_id)
    legacy_identity = db.execute(
        legacy_stmt.order_by(WhatsAppIdentity.created_at.asc())
    ).scalars().first()
    if legacy_identity is not None:
        if phone_number_id and not legacy_identity.phone_number_id:
            legacy_identity.phone_number_id = phone_number_id
        if display_phone_number and not legacy_identity.display_phone_number:
            legacy_identity.display_phone_number = display_phone_number
        ensure_identity_e164(db, legacy_identity, raw=raw_wa_id)
        _mark_meta_possession(db, user=user, identity=legacy_identity, phone_number_id=phone_number_id)
        db.flush()
        return user, business, legacy_identity

    # Empêcher création de doublon (wa_id_e164, phone_number_id)
    if wa_id_e164:
        dup_q = select(WhatsAppIdentity).where(WhatsAppIdentity.wa_id_e164 == wa_id_e164)
        if phone_number_id:
            dup_q = dup_q.where(WhatsAppIdentity.phone_number_id == phone_number_id)
        else:
            dup_q = dup_q.where(WhatsAppIdentity.phone_number_id.is_(None))
        existing_dup = db.execute(dup_q.order_by(WhatsAppIdentity.created_at.asc())).scalars().first()
        if existing_dup is not None:
            # Pas de fusion/réattribution automatique. On réutilise l'identité existante
            # uniquement si elle appartient au même user/business; sinon conflit.
            if existing_dup.user_id == user.id and existing_dup.business_id == business.id:
                identity = existing_dup
                if phone_number_id and not identity.phone_number_id:
                    identity.phone_number_id = phone_number_id
                if display_phone_number and not identity.display_phone_number:
                    identity.display_phone_number = display_phone_number
                ensure_identity_e164(db, identity, raw=wa_id)
                _mark_meta_possession(db, user=user, identity=identity, phone_number_id=phone_number_id)
                db.flush()
                return user, business, identity
            record_identity_conflict(
                db,
                IdentityConflict(
                    conflict_type="whatsapp_identity_duplicate_blocked",
                    raw_phone=raw_wa_id,
                    phone_e164=wa_id_e164,
                    user_id=user.id,
                    business_id=business.id,
                    details={
                        "existing_identity_id": existing_dup.id,
                        "existing_user_id": existing_dup.user_id,
                        "existing_business_id": existing_dup.business_id,
                        "phone_number_id": phone_number_id,
                    },
                ),
            )
            existing_user = db.get(User, existing_dup.user_id)
            existing_business = db.get(Business, existing_dup.business_id)
            if existing_user and existing_business:
                return existing_user, existing_business, existing_dup
            # Si état incohérent inattendu, ne pas créer de doublon; lever erreur explicite.
            raise RuntimeError("Identity conflict detected; manual resolution required")

    identity = WhatsAppIdentity(
        user_id=user.id,
        business_id=business.id,
        wa_id=wa_id,
        wa_id_e164=wa_id_e164,
        phone_number_id=phone_number_id,
        display_phone_number=display_phone_number or wa_id,
        is_primary=True,
        verification_method="meta_webhook" if phone_number_id and phone_number_id != SIMULATED_PHONE_NUMBER_ID else None,
        verified_at=utcnow() if phone_number_id and phone_number_id != SIMULATED_PHONE_NUMBER_ID else None,
    )
    db.add(identity)
    db.flush()
    _mark_meta_possession(db, user=user, identity=identity, phone_number_id=phone_number_id)
    db.flush()
    return user, business, identity


def get_or_create_conversation(
    db: Session, *, business: Business, channel: str, channel_user_id: str
) -> tuple[Conversation, bool]:
    channel_user_id = normalize_phone_number(channel_user_id)
    conversation = db.execute(
        select(Conversation).where(
            Conversation.business_id == business.id,
            Conversation.channel == channel,
            Conversation.channel_user_id == channel_user_id,
        )
    ).scalar_one_or_none()
    created = False
    if conversation is None:
        conversation = Conversation(
            business_id=business.id,
            channel=channel,
            channel_user_id=channel_user_id,
            state=ConversationState.IDLE,
        )
        db.add(conversation)
        db.flush()
        created = True
    return conversation, created


def get_or_create_voice_conversation(
    db: Session, *, business_id: str, user_id: str
) -> Conversation:
    """Conversation du canal vocal web, une par utilisateur et par commerce.

    ``channel_user_id`` est l'identifiant du compte, pas un numéro de téléphone :
    on n'utilise donc pas ``normalize_phone_number``, qui supprimerait le UUID.
    Le contexte (état, confirmations en attente) est ainsi conservé d'un tour
    vocal à l'autre.
    """
    stmt = select(Conversation).where(
        Conversation.business_id == business_id,
        Conversation.channel == VOICE_CHANNEL,
        Conversation.channel_user_id == user_id,
    )
    conversation = db.execute(stmt).scalar_one_or_none()
    if conversation is not None:
        return conversation

    conversation = Conversation(
        business_id=business_id,
        channel=VOICE_CHANNEL,
        channel_user_id=user_id,
        state=ConversationState.IDLE,
    )
    # Deux premiers tours simultanés peuvent créer la même conversation : la
    # contrainte d'unicité tranche, puis la conversation existante est relue.
    savepoint = db.begin_nested()
    try:
        db.add(conversation)
        db.flush()
        savepoint.commit()
    except IntegrityError:
        savepoint.rollback()
        conversation = db.execute(stmt).scalar_one_or_none()
        if conversation is None:
            raise
    return conversation


def get_message_by_external_id(
    db: Session, *, conversation_id: str, external_message_id: str | None
) -> Message | None:
    if not external_message_id:
        return None
    return db.execute(
        select(Message).where(
            Message.conversation_id == conversation_id,
            Message.external_message_id == external_message_id,
        )
    ).scalar_one_or_none()


def persist_inbound_message(
    db: Session,
    *,
    conversation: Conversation,
    body_text: str | None,
    message_type: MessageType,
    external_message_id: str | None = None,
    media_id: str | None = None,
    media_mime_type: str | None = None,
    raw_payload: str | None = None,
) -> Message:
    message = Message(
        conversation_id=conversation.id,
        business_id=conversation.business_id,
        direction=MessageDirection.INBOUND,
        message_type=message_type,
        status=MessageStatus.RECEIVED,
        external_message_id=external_message_id,
        body_text=body_text,
        media_id=media_id,
        media_mime_type=media_mime_type,
        raw_payload=raw_payload,
    )
    try:
        with db.begin_nested():
            db.add(message)
            conversation.last_message_at = utcnow()
            db.flush()
    except IntegrityError:
        # Course concurrente sur la contrainte unique (conversation_id,
        # external_message_id) : relire le message gagnant au lieu de lever.
        if not external_message_id:
            raise
        existing = get_message_by_external_id(
            db, conversation_id=conversation.id, external_message_id=external_message_id
        )
        if existing is None:
            raise
        return existing
    return message


def persist_outbound_message(
    db: Session,
    *,
    conversation: Conversation,
    body_text: str,
    message_type: MessageType = MessageType.TEXT,
    status: MessageStatus = MessageStatus.SENT,
    external_message_id: str | None = None,
    raw_payload: str | None = None,
) -> Message:
    message = Message(
        conversation_id=conversation.id,
        business_id=conversation.business_id,
        direction=MessageDirection.OUTBOUND,
        message_type=message_type,
        status=status,
        body_text=body_text,
        external_message_id=external_message_id,
        raw_payload=raw_payload,
    )
    db.add(message)
    conversation.last_message_at = utcnow()
    db.flush()
    return message


def mark_inbound_processed(db: Session, message: Message) -> None:
    message.status = MessageStatus.PROCESSED
    db.flush()


def set_conversation_state(
    db: Session, conversation: Conversation, state: ConversationState, expires_at: datetime | None = None
) -> None:
    conversation.state = state
    conversation.state_expires_at = expires_at
    db.flush()


def list_conversations(db: Session, *, business_id: str | None = None) -> list[Conversation]:
    stmt = select(Conversation).order_by(Conversation.updated_at.desc())
    if business_id:
        stmt = stmt.where(Conversation.business_id == business_id)
    return list(db.execute(stmt).scalars().all())


def get_conversation(db: Session, conversation_id: str) -> Conversation | None:
    return db.get(Conversation, conversation_id)


def get_or_create_web_text_conversation(
    db: Session, *, business_id: str, user_id: str
) -> Conversation:
    """Conversation du canal texte web, une par utilisateur et par commerce."""
    stmt = select(Conversation).where(
        Conversation.business_id == business_id,
        Conversation.channel == WEB_TEXT_CHANNEL,
        Conversation.channel_user_id == user_id,
    )
    conversation = db.execute(stmt).scalar_one_or_none()
    if conversation is not None:
        return conversation

    conversation = Conversation(
        business_id=business_id,
        channel=WEB_TEXT_CHANNEL,
        channel_user_id=user_id,
        state=ConversationState.IDLE,
    )
    savepoint = db.begin_nested()
    try:
        db.add(conversation)
        db.flush()
        savepoint.commit()
    except IntegrityError:
        savepoint.rollback()
        conversation = db.execute(stmt).scalar_one_or_none()
        if conversation is None:
            raise
    return conversation
