from datetime import date

from fastapi import APIRouter, Depends, Header, HTTPException, Request, Response, status
from sqlalchemy.orm import Session

from app.api.deps import get_db, require_permission
from app.core.rbac import Permission
from app.models.accounting import DailyAccountClose
from app.models.merchant import FinancialAccount, User
from app.schemas.reconciliation import (
    DailyCloseCreate,
    DailyClosePreview,
    DailyCloseRead,
    ReconciliationReport,
)
from app.services.authorization_service import (
    get_user_business_ids,
    require_membership_permission,
    resolve_business_id,
)
from app.services.reconciliation_report_service import build_reconciliation_report
from app.services.reconciliation_service import (
    ReconciliationServiceError,
    close_account,
    get_close,
    list_closes,
    preview_close,
)

router = APIRouter(prefix="/api/reconciliations", tags=["reconciliations"])


def _account_for_business(db: Session, *, business_id: str, account_id: str) -> FinancialAccount:
    account = db.get(FinancialAccount, account_id)
    if account is None or account.business_id != business_id:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Financial account not found"
        )
    return account


def _to_read(close: DailyAccountClose) -> DailyCloseRead:
    return DailyCloseRead(
        id=close.id,
        business_id=close.business_id,
        account_id=close.account_id,
        account_name=close.account.name if close.account else "",
        account_type=close.account.account_type if close.account else "",
        declaration_id=close.declaration_id,
        close_date=close.close_date,
        theoretical_balance=close.theoretical_balance,
        declared_balance=close.declared_balance,
        difference=close.difference,
        currency=close.currency,
        status=close.status,
        note=close.note,
        closed_by_user_id=close.closed_by_user_id,
        closed_at=close.closed_at,
        created_at=close.created_at,
    )


@router.get("", response_model=list[DailyCloseRead])
def list_closes_endpoint(
    business_id: str | None = None,
    account_id: str | None = None,
    limit: int = 200,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission(Permission.RECONCILIATION_READ)),
) -> list[DailyCloseRead]:
    resolved = resolve_business_id(db, current_user, business_id)
    if account_id:
        _account_for_business(db, business_id=resolved, account_id=account_id)
    rows = list_closes(
        db, business_id=resolved, account_id=account_id, limit=min(max(limit, 1), 500)
    )
    return [_to_read(row) for row in rows]


@router.get("/report", response_model=ReconciliationReport)
def reconciliation_report_endpoint(
    business_id: str | None = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission(Permission.RECONCILIATION_READ)),
) -> ReconciliationReport:
    """Bilan de rapprochement : argent attendu vs argent réel déclaré, écarts, statut."""
    resolved = resolve_business_id(db, current_user, business_id)
    return build_reconciliation_report(db, resolved)


@router.get("/preview", response_model=DailyClosePreview)
def preview_close_endpoint(
    account_id: str,
    close_date: date,
    business_id: str | None = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission(Permission.RECONCILIATION_READ)),
) -> DailyClosePreview:
    resolved = resolve_business_id(db, current_user, business_id)
    account = _account_for_business(db, business_id=resolved, account_id=account_id)
    try:
        theoretical, existing = preview_close(db, account=account, close_date=close_date)
    except ReconciliationServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    return DailyClosePreview(
        business_id=resolved,
        account_id=account.id,
        account_name=account.name,
        account_type=account.account_type,
        close_date=close_date,
        theoretical_balance=theoretical,
        currency=account.currency,
        existing_close_id=existing.id if existing else None,
    )


@router.post("", response_model=DailyCloseRead, status_code=status.HTTP_201_CREATED)
def close_account_endpoint(
    payload: DailyCloseCreate,
    request: Request,
    response: Response,
    business_id: str | None = None,
    idempotency_key: str = Header(..., alias="Idempotency-Key", min_length=8, max_length=255),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission(Permission.RECONCILIATION_WRITE)),
) -> DailyCloseRead:
    resolved = resolve_business_id(db, current_user, business_id)
    # REG-C2 (complément) : la clôture est une écriture financière ; le rôle
    # global seul ne suffit pas, l'adhésion au commerce fait foi.
    require_membership_permission(db, current_user, resolved, Permission.RECONCILIATION_WRITE)
    account = _account_for_business(db, business_id=resolved, account_id=payload.account_id)
    try:
        close, created = close_account(
            db,
            account=account,
            payload=payload,
            idempotency_key=idempotency_key,
            actor=current_user,
            request=request,
        )
    except ReconciliationServiceError as exc:
        db.rollback()
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    except Exception:
        db.rollback()
        raise
    db.commit()
    db.refresh(close)
    if not created:
        response.status_code = status.HTTP_200_OK
    return _to_read(close)


@router.get("/{close_id}", response_model=DailyCloseRead)
def get_close_endpoint(
    close_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission(Permission.RECONCILIATION_READ)),
) -> DailyCloseRead:
    business_ids = get_user_business_ids(db, current_user)
    for business_id in business_ids:
        try:
            return _to_read(get_close(db, business_id=business_id, close_id=close_id))
        except ReconciliationServiceError:
            continue
    raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Clôture introuvable.")
