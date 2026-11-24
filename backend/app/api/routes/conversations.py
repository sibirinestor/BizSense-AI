from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_verified_user, get_db
from app.models.conversation import Conversation
from app.models.merchant import User
from app.schemas.conversation import ConversationDetail, ConversationRead, MessageRead
from app.services.authorization_service import get_user_business_ids, require_business_access, require_resource_business_access
from app.services.conversation_service import get_conversation

router = APIRouter(prefix="/api/conversations", tags=["conversations"])


@router.get("", response_model=list[ConversationRead])
def get_conversations(
    business_id: str | None = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_verified_user),
) -> list[ConversationRead]:
    stmt = select(Conversation).order_by(Conversation.updated_at.desc())
    if business_id:
        require_business_access(db, current_user, business_id)
        stmt = stmt.where(Conversation.business_id == business_id)
    else:
        business_ids = get_user_business_ids(db, current_user)
        if not business_ids:
            return []
        stmt = stmt.where(Conversation.business_id.in_(business_ids))
    conversations = db.execute(stmt).scalars().all()
    return [ConversationRead.model_validate(c) for c in conversations]


@router.get("/{conversation_id}", response_model=ConversationDetail)
def get_conversation_detail(
    conversation_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_verified_user),
) -> ConversationDetail:
    conversation = get_conversation(db, conversation_id)
    if conversation is None:
        raise HTTPException(status_code=404, detail="Conversation not found")
    require_resource_business_access(db, current_user, conversation.business_id)
    return ConversationDetail(
        **ConversationRead.model_validate(conversation).model_dump(),
        messages=[MessageRead.model_validate(m) for m in conversation.messages],
    )
