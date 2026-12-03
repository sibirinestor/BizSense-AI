import json

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_verified_user, get_db, require_permission
from app.core.rbac import Permission
from app.models.conversation import Conversation
from app.models.enums import ConversationState
from app.models.finance import PendingConfirmation
from app.models.merchant import User
from app.schemas.transaction import (
    PendingConfirmationDecision,
    PendingConfirmationRead,
    TransactionRead,
)
from app.services.audit_service import record_audit
from app.services.authorization_service import (
    require_resource_business_access,
    scope_to_authorized_businesses,
)
from app.services.confirmation_service import cancel_pending, confirm_pending
from app.services.conversation_service import set_conversation_state
from app.services.sale_conversation_service import (
    cancel_sale_pending,
    handle_sale_confirmation,
)

router = APIRouter(prefix="/api/pending-confirmations", tags=["pending-confirmations"])


def _to_read(pending: PendingConfirmation) -> PendingConfirmationRead:
    data = {
        "id": pending.id,
        "business_id": pending.business_id,
        "conversation_id": pending.conversation_id,
        "kind": pending.kind,
        "status": pending.status,
        "payload": json.loads(pending.payload) if pending.payload else {},
        "confirmation_prompt": pending.confirmation_prompt,
        "expires_at": pending.expires_at,
        "resolved_at": pending.resolved_at,
        "created_at": pending.created_at,
    }
    return PendingConfirmationRead.model_validate(data)


def _decision(pending: PendingConfirmation, result) -> PendingConfirmationDecision:
    transactions = getattr(result, "transactions", None) or []
    sale = getattr(result, "sale", None)
    return PendingConfirmationDecision(
        id=pending.id,
        kind=pending.kind,
        status=pending.status,
        ok=result.ok,
        message=result.message,
        transactions=[TransactionRead.model_validate(tx) for tx in transactions],
        sale_id=sale.id if sale is not None else None,
        conversation_state=result.new_state,
    )


def _load_pending(db: Session, current_user: User, pending_id: str) -> PendingConfirmation:
    pending = db.get(PendingConfirmation, pending_id)
    if pending is None:
        raise HTTPException(status_code=404, detail="Pending confirmation not found")
    # Isolation tenant : un identifiant d'un autre commerce est indiscernable
    # d'un identifiant inexistant.
    require_resource_business_access(db, current_user, pending.business_id)
    return pending


def _close_conversation(
    db: Session, pending: PendingConfirmation, new_state: ConversationState
) -> None:
    """Sort la conversation de l'état d'attente après une décision.

    On ne force l'état ``IDLE`` que s'il n'y a pas d'autre aperçu actif pour
    la même conversation. Si un autre pending existe (par ex. un tour
    concurrent), son état prime et on n'écrase rien.
    """
    conversation = db.get(Conversation, pending.conversation_id)
    if conversation is None:
        return
    from app.services.confirmation_service import get_active_pending_confirmation

    other = get_active_pending_confirmation(db, conversation.id)
    if other is not None and other.id != pending.id:
        return
    set_conversation_state(db, conversation, new_state)


@router.get("", response_model=list[PendingConfirmationRead])
def list_pending_confirmations(
    business_id: str | None = None,
    conversation_id: str | None = None,
    status: str | None = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_verified_user),
) -> list[PendingConfirmationRead]:
    stmt = scope_to_authorized_businesses(
        select(PendingConfirmation).order_by(PendingConfirmation.created_at.desc()),
        model=PendingConfirmation,
        db=db,
        user=current_user,
        business_id=business_id,
    )
    if stmt is None:
        return []
    if conversation_id:
        stmt = stmt.where(PendingConfirmation.conversation_id == conversation_id)
    if status:
        stmt = stmt.where(PendingConfirmation.status == status)
    pendings = db.execute(stmt).scalars().all()
    return [_to_read(p) for p in pendings]


@router.get("/{pending_id}", response_model=PendingConfirmationRead)
def get_pending_confirmation(
    pending_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_verified_user),
) -> PendingConfirmationRead:
    pending = _load_pending(db, current_user, pending_id)
    return _to_read(pending)


@router.post("/{pending_id}/confirm", response_model=PendingConfirmationDecision)
def confirm_pending_confirmation(
    pending_id: str,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission(Permission.FINANCE_WRITE)),
) -> PendingConfirmationDecision:
    """Confirme l'aperçu et enregistre l'opération.

    Toutes les règles financières restent dans ``confirmation_service`` :
    validation des opérations, verrou de ligne, clés d'idempotence
    ``pending:{id}:op:{i}`` et primitives d'écriture. Cette route ne fait que
    résoudre l'autorisation, tracer la décision et committer.
    """
    pending = _load_pending(db, current_user, pending_id)
    if pending.kind == "sale_preview":
        result = handle_sale_confirmation(db, pending=pending, text="1")
    else:
        result = confirm_pending(db, pending=pending)

    if result.ok:
        _close_conversation(db, pending, result.new_state)
    record_audit(
        db,
        action="assistant.pending.confirmed" if result.ok else "assistant.pending.confirm_refused",
        resource_type="pending_confirmation",
        resource_id=pending.id,
        business_id=pending.business_id,
        actor=current_user,
        request=request,
        status="success" if result.ok else "failure",
        metadata={
            "conversation_id": pending.conversation_id,
            "status": pending.status.value,
            "kind": pending.kind,
            "transactions": len(getattr(result, "transactions", None) or []),
            "sale_id": getattr(getattr(result, "sale", None), "id", None),
        },
    )
    # Un refus (expiré, déjà confirmé) peut avoir modifié le statut : on
    # persiste aussi dans ce cas, sans quoi l'aperçu resterait « en attente ».
    db.commit()
    db.refresh(pending)
    return _decision(pending, result)


@router.post("/{pending_id}/cancel", response_model=PendingConfirmationDecision)
def cancel_pending_confirmation(
    pending_id: str,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission(Permission.FINANCE_WRITE)),
) -> PendingConfirmationDecision:
    """Annule l'aperçu. Aucune écriture financière n'est créée."""
    pending = _load_pending(db, current_user, pending_id)
    if pending.kind == "sale_preview":
        result = cancel_sale_pending(db, pending=pending)
    else:
        result = cancel_pending(db, pending=pending)

    if result.ok:
        _close_conversation(db, pending, result.new_state)
    record_audit(
        db,
        action="assistant.pending.cancelled" if result.ok else "assistant.pending.cancel_refused",
        resource_type="pending_confirmation",
        resource_id=pending.id,
        business_id=pending.business_id,
        actor=current_user,
        request=request,
        status="success" if result.ok else "failure",
        metadata={
            "conversation_id": pending.conversation_id,
            "status": pending.status.value,
            "kind": pending.kind,
        },
    )
    db.commit()
    db.refresh(pending)
    return _decision(pending, result)
