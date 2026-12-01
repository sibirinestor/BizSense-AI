from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_verified_user, get_db
from app.api.pagination import page_limit, page_offset
from app.models.conversation import Conversation
from app.models.merchant import User
from app.schemas.conversation import ConversationDetail, ConversationRead, MessageRead
from app.services.authorization_service import (
    require_resource_business_access,
    scope_to_authorized_businesses,
)
from app.services.conversation_service import get_conversation

router = APIRouter(prefix="/api/conversations", tags=["conversations"])


@router.get("", response_model=list[ConversationRead])
def get_conversations(
    business_id: str | None = None,
    limit: int = Depends(page_limit),
    offset: int = Depends(page_offset),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_verified_user),
) -> list[ConversationRead]:
    stmt = scope_to_authorized_businesses(
        select(Conversation).order_by(Conversation.updated_at.desc()),
        model=Conversation,
        db=db,
        user=current_user,
        business_id=business_id,
    )
    if stmt is None:
        return []
    conversations = db.execute(stmt.offset(offset).limit(limit)).scalars().all()
    return [ConversationRead.model_validate(c) for c in conversations]


@router.get("/{conversation_id}", response_model=ConversationDetail)
def get_conversation_detail(
    conversation_id: str,
    messages_limit: int = Query(default=200, ge=1, le=500),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_verified_user),
) -> ConversationDetail:
    conversation = get_conversation(db, conversation_id)
    if conversation is None:
        raise HTTPException(status_code=404, detail="Conversation not found")
    require_resource_business_access(db, current_user, conversation.business_id)
    # Le détail ne charge que les derniers messages utiles : un historique très
    # long ne doit pas être sérialisé intégralement à chaque ouverture.
    recent = list(conversation.messages)[-messages_limit:]
    return ConversationDetail(
        **ConversationRead.model_validate(conversation).model_dump(),
        messages=[MessageRead.model_validate(m) for m in recent],
    )
