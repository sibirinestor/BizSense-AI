"""Routes HTTP fournisseurs et dettes fournisseurs.

La sérialisation est explicite : ``SupplierDebtRead.supplier_name`` et
``is_overdue`` ne sont pas des attributs du modèle, et ``SupplierRead.
outstanding_total`` est calculé par le service. Le retard suit la règle date
canonique des créances, avec ``business_today`` (fuseau du commerce) et non
l'instant courant.

Sécurité multi-tenant : chaque identifiant est résolu dans les commerces
accessibles avant tout accès, et un identifiant hors périmètre renvoie 404
sans révéler son existence ni le nom d'un fournisseur d'un autre commerce.
"""

from __future__ import annotations

from datetime import date, datetime, timezone
from typing import Literal

from fastapi import (
    APIRouter,
    Depends,
    Header,
    HTTPException,
    Query,
    Request,
    Response,
    status,
)
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app.api.deps import get_db, require_permission
from app.core.rbac import Permission
from app.models.merchant import Business, User
from app.models.suppliers import Supplier, SupplierDebt
from app.schemas.amounts import MAX_MONEY_AMOUNT
from app.schemas.suppliers import (
    SupplierCreate,
    SupplierDebtCreate,
    SupplierDebtPaymentCreate,
    SupplierDebtPaymentRead,
    SupplierDebtPaymentResult,
    SupplierDebtRead,
    SupplierRead,
    SupplierUpdate,
)
from app.services.authorization_service import (
    accessible_business_ids,
    require_membership_permission,
    resolve_business_id,
)
from app.services.financial_calendar import business_today
from app.services.supplier_service import (
    SupplierServiceError,
    create_debt,
    create_supplier,
    get_debt,
    list_debt_payments,
    list_debts,
    list_suppliers,
    record_debt_payment,
    supplier_outstanding_totals,
    update_supplier,
)

router = APIRouter(tags=["suppliers"])

DebtStatus = Literal["open", "partially_paid", "settled"]


class SupplierDebtCreateBody(BaseModel):
    """Création d'une dette : le fournisseur vient du chemin, jamais du corps.

    ``SupplierDebtCreate`` exige ``supplier_id`` pour le service ; la route
    l'injecte à partir du chemin afin qu'un client ne puisse pas créer une
    dette sous un fournisseur différent de celui annoncé dans l'URL.
    """

    model_config = ConfigDict(extra="forbid")

    original_amount: int = Field(..., gt=0, le=MAX_MONEY_AMOUNT)
    description: str | None = Field(default=None, max_length=255)
    due_date: datetime | None = None


# ---------------------------------------------------------------------------
# Sérialisation
# ---------------------------------------------------------------------------


def _supplier_read(supplier: Supplier, outstanding_total: int) -> SupplierRead:
    return SupplierRead(
        id=supplier.id,
        business_id=supplier.business_id,
        name=supplier.name,
        phone_number=supplier.phone_number,
        notes=supplier.notes,
        is_active=supplier.is_active,
        outstanding_total=int(outstanding_total or 0),
        created_at=supplier.created_at,
        updated_at=supplier.updated_at,
    )


def _debt_due_date(debt: SupplierDebt) -> date | None:
    """Date calendaire de l'échéance, convention canonique des créances.

    Une échéance aware est ramenée en UTC puis comparée en dates ; une
    échéance naïve (SQLite) reste une date calendaire.
    """
    due = debt.due_date
    if due is None:
        return None
    if due.tzinfo is not None:
        return due.astimezone(timezone.utc).date()
    return due.date()


def _is_overdue(debt: SupplierDebt, today: date) -> bool:
    if debt.outstanding_amount <= 0:
        return False
    due = _debt_due_date(debt)
    return due is not None and due < today


def _debt_read(db: Session, debt: SupplierDebt, business: Business | None) -> SupplierDebtRead:
    supplier = db.get(Supplier, debt.supplier_id)
    # Ne jamais exposer le nom d'un fournisseur rattaché à un autre commerce,
    # même si une incohérence de données produisait un tel lien.
    supplier_name = (
        supplier.name
        if supplier is not None and supplier.business_id == debt.business_id
        else ""
    )
    return SupplierDebtRead(
        id=debt.id,
        business_id=debt.business_id,
        supplier_id=debt.supplier_id,
        supplier_name=supplier_name,
        description=debt.description,
        original_amount=debt.original_amount,
        outstanding_amount=debt.outstanding_amount,
        currency=debt.currency,
        due_date=debt.due_date,
        status=debt.status,
        is_overdue=_is_overdue(debt, business_today(business)),
        created_at=debt.created_at,
        updated_at=debt.updated_at,
    )


# ---------------------------------------------------------------------------
# Résolution tenant-safe
# ---------------------------------------------------------------------------


def _supplier_or_404(db: Session, supplier_id: str) -> Supplier:
    supplier = db.get(Supplier, supplier_id)
    if supplier is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Fournisseur introuvable.",
        )
    return supplier


def _debt_or_404(db: Session, current_user: User, debt_id: str) -> SupplierDebt:
    """Retrouve une dette dans les commerces accessibles, sinon 404.

    Aucun message ne distingue une dette inexistante d'une dette d'un autre
    commerce : l'existence n'est jamais révélée.
    """
    for business_id in accessible_business_ids(db, current_user):
        try:
            return get_debt(db, business_id=business_id, debt_id=debt_id)
        except SupplierServiceError:
            continue
    raise HTTPException(
        status_code=status.HTTP_404_NOT_FOUND,
        detail="Dette fournisseur introuvable.",
    )


def _service_error(exc: SupplierServiceError) -> HTTPException:
    return HTTPException(status_code=exc.status_code, detail=exc.message)


# ---------------------------------------------------------------------------
# Fournisseurs
# ---------------------------------------------------------------------------


@router.get("/api/suppliers", response_model=list[SupplierRead])
def list_suppliers_endpoint(
    business_id: str | None = None,
    include_inactive: bool = True,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission(Permission.FINANCE_READ)),
) -> list[SupplierRead]:
    resolved = resolve_business_id(db, current_user, business_id)
    require_membership_permission(db, current_user, resolved, Permission.FINANCE_READ)
    totals = supplier_outstanding_totals(db, business_id=resolved)
    return [
        _supplier_read(supplier, totals.get(supplier.id, 0))
        for supplier in list_suppliers(
            db, business_id=resolved, include_inactive=include_inactive
        )
    ]


@router.post(
    "/api/suppliers",
    response_model=SupplierRead,
    status_code=status.HTTP_201_CREATED,
)
def create_supplier_endpoint(
    payload: SupplierCreate,
    request: Request,
    business_id: str | None = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission(Permission.FINANCE_WRITE)),
) -> SupplierRead:
    resolved = resolve_business_id(db, current_user, business_id)
    require_membership_permission(db, current_user, resolved, Permission.FINANCE_WRITE)
    try:
        supplier = create_supplier(
            db,
            business_id=resolved,
            payload=payload,
            actor=current_user,
            request=request,
        )
    except SupplierServiceError as exc:
        db.rollback()
        raise _service_error(exc) from exc
    except Exception:
        db.rollback()
        raise
    db.commit()
    db.refresh(supplier)
    return _supplier_read(supplier, 0)


@router.get("/api/suppliers/{supplier_id}", response_model=SupplierRead)
def get_supplier_endpoint(
    supplier_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission(Permission.FINANCE_READ)),
) -> SupplierRead:
    supplier = _supplier_or_404(db, supplier_id)
    require_membership_permission(
        db, current_user, supplier.business_id, Permission.FINANCE_READ
    )
    totals = supplier_outstanding_totals(db, business_id=supplier.business_id)
    return _supplier_read(supplier, totals.get(supplier.id, 0))


@router.patch("/api/suppliers/{supplier_id}", response_model=SupplierRead)
def update_supplier_endpoint(
    supplier_id: str,
    payload: SupplierUpdate,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission(Permission.FINANCE_WRITE)),
) -> SupplierRead:
    supplier = _supplier_or_404(db, supplier_id)
    require_membership_permission(
        db, current_user, supplier.business_id, Permission.FINANCE_WRITE
    )
    try:
        supplier = update_supplier(
            db,
            supplier=supplier,
            payload=payload,
            actor=current_user,
            request=request,
        )
    except SupplierServiceError as exc:
        db.rollback()
        raise _service_error(exc) from exc
    except Exception:
        db.rollback()
        raise
    db.commit()
    db.refresh(supplier)
    totals = supplier_outstanding_totals(db, business_id=supplier.business_id)
    return _supplier_read(supplier, totals.get(supplier.id, 0))


# ---------------------------------------------------------------------------
# Dettes d'un fournisseur
# ---------------------------------------------------------------------------


@router.get(
    "/api/suppliers/{supplier_id}/debts", response_model=list[SupplierDebtRead]
)
def list_supplier_debts_endpoint(
    supplier_id: str,
    status_filter: DebtStatus | None = Query(default=None, alias="status"),
    business_id: str | None = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission(Permission.FINANCE_READ)),
) -> list[SupplierDebtRead]:
    resolved = resolve_business_id(db, current_user, business_id)
    business = require_membership_permission(
        db, current_user, resolved, Permission.FINANCE_READ
    )
    supplier = _supplier_or_404(db, supplier_id)
    if supplier.business_id != resolved:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Fournisseur introuvable.",
        )
    # ``list_debts`` filtre par commerce mais pas par fournisseur : le filtre
    # est appliqué ici, après la vérification d'appartenance ci-dessus.
    rows = [
        debt
        for debt in list_debts(
            db, business_id=resolved, status_filter=status_filter
        )
        if debt.supplier_id == supplier.id
    ]
    return [_debt_read(db, debt, business) for debt in rows]


@router.post(
    "/api/suppliers/{supplier_id}/debts",
    response_model=SupplierDebtRead,
    status_code=status.HTTP_201_CREATED,
)
def create_supplier_debt_endpoint(
    supplier_id: str,
    payload: SupplierDebtCreateBody,
    request: Request,
    business_id: str | None = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission(Permission.FINANCE_WRITE)),
) -> SupplierDebtRead:
    resolved = resolve_business_id(db, current_user, business_id)
    business = require_membership_permission(
        db, current_user, resolved, Permission.FINANCE_WRITE
    )
    supplier = _supplier_or_404(db, supplier_id)
    if supplier.business_id != resolved:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Fournisseur introuvable.",
        )
    service_payload = SupplierDebtCreate(
        supplier_id=supplier.id,
        original_amount=payload.original_amount,
        description=payload.description,
        due_date=payload.due_date,
    )
    try:
        debt = create_debt(
            db,
            business_id=resolved,
            payload=service_payload,
            actor=current_user,
            request=request,
        )
    except SupplierServiceError as exc:
        db.rollback()
        raise _service_error(exc) from exc
    except Exception:
        db.rollback()
        raise
    db.commit()
    db.refresh(debt)
    return _debt_read(db, debt, business)


# ---------------------------------------------------------------------------
# Dettes (accès direct) et paiements
# ---------------------------------------------------------------------------


@router.get("/api/supplier-debts/{debt_id}", response_model=SupplierDebtRead)
def get_supplier_debt_endpoint(
    debt_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission(Permission.FINANCE_READ)),
) -> SupplierDebtRead:
    debt = _debt_or_404(db, current_user, debt_id)
    business = require_membership_permission(
        db, current_user, debt.business_id, Permission.FINANCE_READ
    )
    return _debt_read(db, debt, business)


@router.get(
    "/api/supplier-debts/{debt_id}/payments",
    response_model=list[SupplierDebtPaymentRead],
)
def list_supplier_debt_payments_endpoint(
    debt_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission(Permission.FINANCE_READ)),
) -> list[SupplierDebtPaymentRead]:
    debt = _debt_or_404(db, current_user, debt_id)
    require_membership_permission(
        db, current_user, debt.business_id, Permission.FINANCE_READ
    )
    return [
        SupplierDebtPaymentRead.model_validate(payment)
        for payment in list_debt_payments(db, debt_id=debt.id)
    ]


@router.post(
    "/api/supplier-debts/{debt_id}/payments",
    response_model=SupplierDebtPaymentResult,
    status_code=status.HTTP_201_CREATED,
)
def record_supplier_debt_payment_endpoint(
    debt_id: str,
    payload: SupplierDebtPaymentCreate,
    request: Request,
    response: Response,
    idempotency_key: str = Header(
        ..., alias="Idempotency-Key", min_length=8, max_length=255
    ),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission(Permission.FINANCE_WRITE)),
) -> SupplierDebtPaymentResult:
    debt = _debt_or_404(db, current_user, debt_id)
    business = require_membership_permission(
        db, current_user, debt.business_id, Permission.FINANCE_WRITE
    )
    try:
        payment, updated, created = record_debt_payment(
            db,
            business_id=debt.business_id,
            debt=debt,
            payload=payload,
            idempotency_key=idempotency_key,
            actor=current_user,
            request=request,
        )
    except SupplierServiceError as exc:
        db.rollback()
        raise _service_error(exc) from exc
    except Exception:
        db.rollback()
        raise
    db.commit()
    db.refresh(updated)
    db.refresh(payment)
    if not created:
        response.status_code = status.HTTP_200_OK
    return SupplierDebtPaymentResult(
        payment=SupplierDebtPaymentRead.model_validate(payment),
        debt=_debt_read(db, updated, business),
        idempotent_replay=not created,
    )
