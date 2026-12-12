import json
from datetime import datetime, timezone
from decimal import Decimal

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
from app.schemas.extraction import PendingDraftPatchRequest
from app.services.audit_service import record_audit
from app.services.authorization_service import (
    require_membership_permission,
    require_resource_business_access,
    scope_to_authorized_businesses,
)
from app.services.confirmation_service import cancel_pending, confirm_pending, expire_if_needed, load_payload, save_payload
from app.services.conversation_service import set_conversation_state
from app.services.db_locking import lock_instance
from app.services.sale_conversation_service import (
    cancel_sale_pending,
    handle_sale_confirmation,
    load_sale_payload,
    save_sale_payload,
)
from app.services.sale_conversation_service import _present as _present_sale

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
        "updated_at": pending.updated_at,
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
    require_membership_permission(db, current_user, pending.business_id, Permission.FINANCE_WRITE)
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
    if hasattr(pending, "updated_at"):
        pending.updated_at = datetime.now(timezone.utc)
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
    require_membership_permission(db, current_user, pending.business_id, Permission.FINANCE_WRITE)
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
    if hasattr(pending, "updated_at"):
        pending.updated_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(pending)
    return _decision(pending, result)


@router.patch("/{pending_id}", response_model=PendingConfirmationRead)
def patch_pending_confirmation(
    pending_id: str,
    request: Request,
    payload_patch: PendingDraftPatchRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission(Permission.FINANCE_WRITE)),
) -> PendingConfirmationRead:
    pending = _load_pending(db, current_user, pending_id)
    require_membership_permission(db, current_user, pending.business_id, Permission.FINANCE_WRITE)
    pending = lock_instance(db, pending)
    pending = expire_if_needed(db, pending)

    if pending.status.value != "pending":
        db.commit()
        raise HTTPException(status_code=409, detail="pending_not_editable")
    if payload_patch.expected_updated_at is not None:
        expected = payload_patch.expected_updated_at
        current = getattr(pending, "updated_at", None)
        if current is not None:
            current_utc = current if current.tzinfo is not None else current.replace(tzinfo=timezone.utc)
            expected_utc = expected if expected.tzinfo is not None else expected.replace(tzinfo=timezone.utc)
            if current_utc.astimezone(timezone.utc) != expected_utc.astimezone(timezone.utc):
                raise HTTPException(status_code=409, detail="pending_conflict")

    if pending.kind == "transaction_preview":
        payload = load_payload(pending)
        ops_by_index = {op.operation_index: op for op in payload.operations}
        for patch_op in payload_patch.operations:
            op = ops_by_index.get(patch_op.operation_index)
            if op is None:
                raise HTTPException(status_code=404, detail=f"operation_not_found:{patch_op.operation_index}")
            changed = patch_op.changed_fields or [k for k in patch_op.model_fields_set if k not in {"operation_index", "operation_id", "changed_fields"}]
            for field in changed:
                if hasattr(patch_op, field) and hasattr(op, field):
                    setattr(op, field, getattr(patch_op, field))
            op.needs_clarification = False
            op.clarification_question = None
        validation = __import__('app.services.financial_rules', fromlist=['validate_operations']).validate_operations(payload.operations)
        if not validation.ok:
            # keep editable but mark as needing clarification
            for op in payload.operations:
                for err in validation.errors:
                    if err.endswith('needs_clarification') or 'required' in err:
                        op.needs_clarification = True
        pending.confirmation_prompt = __import__('app.services.confirmation_service', fromlist=['build_preview_message']).build_preview_message(payload)
        save_payload(pending, payload)
    elif pending.kind == "sale_preview":
        payload = load_sale_payload(pending)
        for patch_op in payload_patch.operations:
            # for sale, operation_index 1 maps to draft; lines patched by line_index
            if patch_op.customer_name is not None:
                payload.customer_name = patch_op.customer_name
            if patch_op.payment_method is not None and patch_op.payment_method.value in {"cash", "mobile_money"}:
                payload.payment_method = patch_op.payment_method.value
            if patch_op.lines:
                by_index = {i + 1: line for i, line in enumerate(payload.lines)}
                for line_patch in patch_op.lines:
                    idx = line_patch.get("line_index")
                    line = by_index.get(idx)
                    if line is None:
                        continue
                    if "description" in line_patch and line_patch["description"] is not None:
                        description = str(line_patch["description"]).strip()
                        if not description or len(description) > 255:
                            raise HTTPException(status_code=422, detail="invalid_sale_line_description")
                    if "quantity" in line_patch and line_patch["quantity"] is not None:
                        try:
                            quantity = Decimal(str(line_patch["quantity"]))
                        except Exception:
                            raise HTTPException(status_code=422, detail="invalid_sale_line_quantity")
                        if quantity <= 0:
                            raise HTTPException(status_code=422, detail="invalid_sale_line_quantity")
                    if "unit_price" in line_patch and line_patch["unit_price"] is not None:
                        try:
                            unit_price = int(line_patch["unit_price"])
                        except (TypeError, ValueError):
                            raise HTTPException(status_code=422, detail="invalid_sale_line_price")
                        if unit_price < 0:
                            raise HTTPException(status_code=422, detail="invalid_sale_line_price")
                    if "line_total_hint" in line_patch and line_patch["line_total_hint"] is not None:
                        try:
                            line_total_hint = int(line_patch["line_total_hint"])
                        except (TypeError, ValueError):
                            raise HTTPException(status_code=422, detail="invalid_sale_line_total")
                        if line_total_hint < 0:
                            raise HTTPException(status_code=422, detail="invalid_sale_line_total")
                    for key in ["description", "quantity", "unit", "unit_price", "line_total_hint", "product_id", "catalog_status", "price_source"]:
                        if key in line_patch and line_patch[key] is not None:
                            if key == "quantity":
                                setattr(line, key, Decimal(str(line_patch[key])))
                            else:
                                setattr(line, key, line_patch[key])
                    line.price_ambiguous = False
        message, _state = _present_sale(db, payload, pending.business_id)
        pending.confirmation_prompt = message
        save_sale_payload(pending, payload)
    else:
        raise HTTPException(status_code=400, detail="unsupported_pending_kind")

    record_audit(
        db,
        action="assistant.pending.patched",
        resource_type="pending_confirmation",
        resource_id=pending.id,
        business_id=pending.business_id,
        actor=current_user,
        request=request,
        status="success",
        metadata={"kind": pending.kind},
    )
    if hasattr(pending, "updated_at"):
        pending.updated_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(pending)
    return _to_read(pending)
