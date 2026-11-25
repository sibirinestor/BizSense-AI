from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.conversation import Conversation, Message
from app.models.enums import ConversationState, MessageDirection, MessageStatus, MessageType
from app.models.merchant import Business, User, WhatsAppIdentity

# Les identités du simulateur ne doivent jamais recevoir de messages Meta réels.
SIMULATED_PHONE_NUMBER_ID = "simulated"


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def normalize_phone_number(value: str) -> str:
    return "".join(ch for ch in value if ch.isdigit() or ch == "+").strip()


def get_or_create_merchant(
    db: Session,
    *,
    wa_id: str,
    display_phone_number: str | None = None,
    sender_name: str | None = None,
    phone_number_id: str | None = None,
) -> tuple[User, Business, WhatsAppIdentity]:
    wa_id = normalize_phone_number(wa_id)
    stmt = select(WhatsAppIdentity).where(WhatsAppIdentity.wa_id == wa_id)
    if phone_number_id:
        stmt = stmt.where(WhatsAppIdentity.phone_number_id == phone_number_id)
    else:
        stmt = stmt.order_by(WhatsAppIdentity.created_at.desc())
    identity = db.execute(stmt).scalars().first()

    # Ancienne identité créée avant l'ajout du phone_number_id : on l'adopte
    # sans jamais lever MultipleResultsFound lorsqu'un commerçant utilise deux
    # numéros Meta. Une identité appartenant à un compte web n'est jamais
    # adoptée : elle a pu être créée par le simulateur avec le numéro d'autrui.
    if identity is None and phone_number_id:
        identity = db.execute(
            select(WhatsAppIdentity)
            .join(User, User.id == WhatsAppIdentity.user_id)
            .where(
                WhatsAppIdentity.wa_id == wa_id,
                WhatsAppIdentity.phone_number_id.is_(None),
                User.hashed_password.is_(None),
            )
            .order_by(WhatsAppIdentity.created_at.asc())
        ).scalars().first()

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
            db.flush()
            return user, business, identity

    # Même numéro WhatsApp utilisé sur deux numéros Business : réutiliser le
    # propriétaire existant au lieu de violer l'unicité de users.phone_number.
    # Un compte web qui a seulement déclaré ce numéro à l'inscription n'en a pas
    # prouvé la possession : il doit passer par le code de liaison.
    phone_owner = db.execute(
        select(User).where(User.phone_number == wa_id)
    ).scalars().first()
    user = phone_owner
    if user is not None and user.hashed_password is not None:
        user = db.execute(
            select(User)
            .join(WhatsAppIdentity, WhatsAppIdentity.user_id == User.id)
            .where(WhatsAppIdentity.wa_id == wa_id, User.hashed_password.is_(None))
            .order_by(User.created_at.asc())
        ).scalars().first()
    if user is None:
        user = User(
            phone_number=wa_id if phone_owner is None else None,
            display_name=sender_name,
        )
        db.add(user)
        db.flush()
    elif sender_name and not user.display_name:
        user.display_name = sender_name

    business = db.execute(
        select(Business)
        .where(Business.owner_user_id == user.id)
        .order_by(Business.created_at.asc())
    ).scalars().first()
    if business is None:
        business = Business(
            owner_user_id=user.id,
            name=f"Commerce de {sender_name}" if sender_name else "Mon commerce",
        )
        db.add(business)
        db.flush()

    identity = WhatsAppIdentity(
        user_id=user.id,
        business_id=business.id,
        wa_id=wa_id,
        phone_number_id=phone_number_id,
        display_phone_number=display_phone_number or wa_id,
        is_primary=True,
    )
    db.add(identity)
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
    db.add(message)
    conversation.last_message_at = utcnow()
    db.flush()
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
