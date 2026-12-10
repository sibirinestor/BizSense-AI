"""Endpoints administratifs des quotas et synthèses IA."""

from datetime import datetime, timezone
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app.api.deps import get_db, require_admin_permission
from app.core.rbac import Permission
from app.services import ai_usage_service as usage_service
from app.services.admin_ai_usage_service import _scope, get_ai_quotas
from app.services.ai_gateway import registry
from app.services import ai_budget_service
from app.services.audit_service import record_audit

router = APIRouter(prefix="/api/admin", tags=["admin-ai-usage"])


class AiQuotaUpdateRequest(BaseModel):
    """Corps strict : aucun secret ni paramètre de passerelle n'est accepté."""

    model_config = ConfigDict(extra="forbid")

    merchant_id: str | None = None
    feature: str
    limit: int | None = None


class AiBudgetUpdateRequest(BaseModel):
    """Budget financier mensuel complémentaire aux quotas d'appels."""

    model_config = ConfigDict(extra="forbid")

    scope_type: str = Field(..., min_length=1, max_length=16)
    merchant_id: str | None = None
    feature: str | None = None
    limit_amount: Decimal | None = Field(default=None, ge=0)
    currency: str = Field(default="USD", min_length=3, max_length=8)
    warning_threshold_percent: int = Field(default=70, ge=1, le=100)
    critical_threshold_percent: int = Field(default=90, ge=1, le=100)
    block_on_exceed: bool = True


class AiPriceUpsertRequest(BaseModel):
    """Tarif négocié, exprimé pour un million de tokens.

    Aucun tarif n'est fourni par défaut : le Super Admin publie uniquement une
    grille réellement connue. Sans grille, les coûts restent indisponibles.
    """

    model_config = ConfigDict(extra="forbid")

    provider: str = Field(..., min_length=1, max_length=64)
    model: str = Field(..., min_length=1, max_length=128)
    input_price_per_million: Decimal = Field(..., ge=0)
    output_price_per_million: Decimal = Field(..., ge=0)
    cached_price_per_million: Decimal | None = Field(default=None, ge=0)
    pricing_unit: str = Field(default="per_million_tokens", min_length=1, max_length=32)
    unit_price: Decimal | None = Field(default=None, ge=0)
    currency: str = Field(default="USD", min_length=3, max_length=8)
    effective_from: datetime | None = None


def _iso(value):
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        if value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc).isoformat()
    if hasattr(value, "isoformat"):
        return value.isoformat()
    return str(value)


@router.get("/ai-models")
def admin_ai_models(
    _admin=Depends(require_admin_permission(Permission.ADMIN_DASHBOARD_READ)),
):
    """Politique de modèles effective, sans aucun secret.

    Permet de vérifier que la liste blanche est bien configurée et qu'aucun
    modèle non vérifié n'est appelable en production.
    """
    policy = registry.describe_policy()
    policy["note"] = (
        "La liste blanche est obligatoire : un modèle absent de la configuration "
        "est refusé avant tout appel réseau. Seuls les identifiants vérifiés sont "
        "éligibles."
    )
    return policy


@router.get("/ai-prices")
def admin_ai_prices(
    provider: str | None = Query(default=None, max_length=64),
    model: str | None = Query(default=None, max_length=128),
    active_only: bool = Query(default=False),
    _admin=Depends(require_admin_permission(Permission.ADMIN_DASHBOARD_READ)),
    db: Session = Depends(get_db),
):
    """Grille tarifaire versionnée utilisée pour les coûts estimés."""
    rows = usage_service.list_prices(
        db, provider=provider, model=model, active_only=active_only
    )
    return {
        "prices": [
            {
                "id": row.id,
                "provider": row.provider,
                "model": row.model,
                "input_price_per_million": float(row.input_price_per_million or 0),
                "output_price_per_million": float(row.output_price_per_million or 0),
                "cached_price_per_million": (
                    None
                    if row.cached_price_per_million is None
                    else float(row.cached_price_per_million)
                ),
                "currency": row.currency,
                "pricing_unit": getattr(row, "pricing_unit", "per_million_tokens"),
                "unit_price": (None if getattr(row, "unit_price", None) is None else float(row.unit_price)),
                "is_active": bool(row.is_active),
                "effective_from": _iso(row.effective_from),
                "effective_to": _iso(row.effective_to),
            }
            for row in rows
        ],
        "note": (
            "Tarifs publiés par le Super Admin. Aucun tarif n'est inventé : sans "
            "ligne active, le coût estimé reste indisponible. Le coût réel exige un "
            "montant de facturation transmis par le fournisseur."
        ),
    }


@router.put("/ai-prices")
def admin_upsert_ai_price(
    payload: AiPriceUpsertRequest,
    request: Request,
    admin=Depends(require_admin_permission(Permission.ADMIN_SETTINGS_WRITE)),
    db: Session = Depends(get_db),
):
    """Publie un tarif versionné et clôt le précédent (audité)."""
    try:
        price = usage_service.upsert_price(
            db,
            provider=payload.provider,
            model=payload.model,
            input_price_per_million=payload.input_price_per_million,
            output_price_per_million=payload.output_price_per_million,
            cached_price_per_million=payload.cached_price_per_million,
            currency=payload.currency,
            effective_from=payload.effective_from,
            pricing_unit=payload.pricing_unit,
            unit_price=payload.unit_price,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc

    record_audit(
        db,
        action="admin.ai_price.published",
        resource_type="ai_price",
        resource_id=str(price.id),
        actor=admin,
        request=request,
        metadata={
            "provider": price.provider,
            "model": price.model,
            "currency": price.currency,
            "effective_from": _iso(price.effective_from),
        },
    )
    db.commit()
    return {
        "id": price.id,
        "provider": price.provider,
        "model": price.model,
        "currency": price.currency,
        "pricing_unit": getattr(price, "pricing_unit", "per_million_tokens"),
        "unit_price": (None if getattr(price, "unit_price", None) is None else float(price.unit_price)),
        "effective_from": _iso(price.effective_from),
        "effective_to": _iso(price.effective_to),
        "is_active": bool(price.is_active),
    }


@router.get("/ai-quotas")
def admin_ai_quotas(
    days: int = Query(default=30, ge=1, le=365),
    _admin=Depends(require_admin_permission(Permission.ADMIN_DASHBOARD_READ)),
    db: Session = Depends(get_db),
):
    return get_ai_quotas(db, days)


@router.patch("/ai-quotas")
def admin_update_ai_quota(
    payload: AiQuotaUpdateRequest,
    request: Request,
    admin=Depends(require_admin_permission(Permission.ADMIN_SETTINGS_WRITE)),
    db: Session = Depends(get_db),
):
    """Fixe le plafond d'une fonctionnalité ou le plafond global de l'application.

    ``ADMIN_SETTINGS_WRITE`` est une permission non délégable : seuls les
    SUPER_ADMIN peuvent modifier un quota. La lecture reste ouverte à
    ``ADMIN_DASHBOARD_READ`` via le endpoint GET.
    """
    feature = (payload.feature or "").strip()
    if not feature or len(feature) > 64:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Feature is required (max 64 characters)",
        )
    if payload.limit is not None and payload.limit < 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Quota limit cannot be negative",
        )
    merchant_id = (payload.merchant_id or "").strip() or None
    if merchant_id is not None and len(merchant_id) > 36:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid merchant_id",
        )

    quota = usage_service.set_quota_limit(
        db,
        merchant_id=merchant_id,
        feature=feature,
        limit=payload.limit,
    )
    if quota is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Quota period not found",
        )

    period_start = _iso(getattr(quota, "period_start", None))
    period_end = _iso(getattr(quota, "period_end", None))
    period_timezone = str(getattr(quota, "period_timezone", None) or "UTC")
    record_audit(
        db,
        action="admin.ai_quota.updated",
        resource_type="ai_quota",
        resource_id=str(quota.id),
        actor=admin,
        request=request,
        metadata={
            "merchant_id": merchant_id,
            "feature": feature,
            "limit": payload.limit,
            "period_start": period_start,
        },
    )
    db.commit()

    limit = None if quota.limit is None else int(quota.limit)
    used = int(quota.used)
    return {
        "merchant_id": merchant_id,
        "feature": feature,
        "scope": _scope(merchant_id, feature),
        "limit": limit,
        "used": used,
        "remaining": None if limit is None else max(0, limit - used),
        "status": (
            "unlimited"
            if limit is None
            else "exceeded" if used >= limit else "ok"
        ),
        "period_start": period_start,
        "period_end": period_end,
        "period_timezone": period_timezone,
    }


@router.get("/ai-budgets")
def admin_ai_budgets(
    _admin=Depends(require_admin_permission(Permission.ADMIN_DASHBOARD_READ)),
    db: Session = Depends(get_db),
):
    """Budgets financiers de la période courante (global, marchands, fonctionnalités)."""
    rows = ai_budget_service.list_budgets(db)
    budgets = [ai_budget_service.budget_status(row) for row in rows]
    alerts = []
    for budget in budgets:
        status = budget.get("status")
        if status in {"warning", "critical", "exceeded"}:
            alerts.append(
                {
                    "type": f"budget_{status}",
                    "scope_type": budget.get("scope_type"),
                    "merchant_id": budget.get("merchant_id"),
                    "feature": budget.get("feature"),
                    "status": status,
                    "limit_amount": budget.get("limit_amount"),
                    "used_amount": budget.get("used_amount"),
                    "currency": budget.get("currency"),
                    "percent": budget.get("percent"),
                }
            )
    return {
        "budgets": budgets,
        "alerts": alerts,
        "note": (
            "Les montants sont conservés dans leur devise d'origine. Aucune conversion "
            "implicite n'est effectuée entre devises différentes."
        ),
    }


@router.put("/ai-budgets")
def admin_update_ai_budget(
    payload: AiBudgetUpdateRequest,
    request: Request,
    admin=Depends(require_admin_permission(Permission.ADMIN_SETTINGS_WRITE)),
    db: Session = Depends(get_db),
):
    """Définit ou met à jour un budget mensuel (audité)."""
    scope_type = (payload.scope_type or "").strip().lower()
    if scope_type not in {"global", "merchant", "feature"}:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid scope_type (global, merchant or feature)",
        )
    merchant_id = (payload.merchant_id or "").strip() or None
    feature = (payload.feature or "").strip() or None
    if scope_type == "merchant" and not merchant_id:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="merchant_id required")
    if scope_type == "feature" and not feature:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="feature required")
    if scope_type == "global":
        merchant_id = None
        feature = None
    if scope_type == "merchant":
        feature = None
    if scope_type == "feature":
        merchant_id = None

    if payload.critical_threshold_percent < payload.warning_threshold_percent:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="critical_threshold_percent must be >= warning_threshold_percent",
        )

    try:
        budget = ai_budget_service.set_budget(
            db,
            scope_type=scope_type,
            merchant_id=merchant_id,
            feature=feature,
            limit_amount=payload.limit_amount,
            currency=payload.currency,
            warning_threshold_percent=payload.warning_threshold_percent,
            critical_threshold_percent=payload.critical_threshold_percent,
            block_on_exceed=payload.block_on_exceed,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc

    record_audit(
        db,
        action="admin.ai_budget.updated",
        resource_type="ai_budget",
        resource_id=str(budget.id),
        actor=admin,
        request=request,
        metadata={
            "scope_type": scope_type,
            "merchant_id": merchant_id,
            "feature": feature,
            "limit_amount": (None if payload.limit_amount is None else str(payload.limit_amount)),
            "currency": (payload.currency or "USD").strip().upper(),
        },
    )
    db.commit()
    return ai_budget_service.budget_status(budget)
