from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, Response, status
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from app.api.deps import get_db, require_permission
from app.core.rbac import Permission
from app.models.merchant import User
from app.schemas.financial_analysis import (
    AIAnalysisCreateRequest,
    AIAnalysisRead,
    MerchantAIAnalysisRead,
)
from app.services.financial_analysis_service import to_merchant_read_model
from app.services.authorization_service import (
    get_user_business_ids,
    require_membership_permission,
    resolve_business_id,
)
from app.services.financial_analysis_service import (
    AIAnalysisServiceError,
    explain_reconciliation,
    get_analysis,
    list_analyses,
    to_read_model,
)

router = APIRouter(prefix="/api/ai", tags=["ai-analyses"])


@router.post(
    "/explain-reconciliation",
    response_model=MerchantAIAnalysisRead,
    status_code=status.HTTP_201_CREATED,
)
def explain_reconciliation_endpoint(
    payload: AIAnalysisCreateRequest,
    request: Request,
    response: Response,
    business_id: str | None = None,
    idempotency_key: str = Header(..., alias="Idempotency-Key", min_length=8, max_length=255),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission(Permission.AI_ANALYSIS_WRITE)),
) -> AIAnalysisRead:
    resolved = resolve_business_id(db, current_user, business_id)
    # MEDIUM-1 (revue f25b8dd) : génération d'analyse IA = écriture payante
    # sur le commerce cible ; l'adhésion fait foi, pas le rôle global seul
    # (un viewer membre ne doit ni créer d'analyse ni dépenser le quota).
    require_membership_permission(db, current_user, resolved, Permission.AI_ANALYSIS_WRITE)
    try:
        execution = explain_reconciliation(
            db,
            business_id=resolved,
            close_id=payload.close_id,
            idempotency_key=idempotency_key,
            actor=current_user,
            request=request,
        )
    except AIAnalysisServiceError as exc:
        db.rollback()
        return JSONResponse(
            status_code=exc.status_code,
            content={"detail": exc.message},
            headers={"X-Error-Code": exc.error_code},
        )
    except Exception:
        db.rollback()
        raise

    if execution.replayed:
        response.status_code = status.HTTP_200_OK
    return to_merchant_read_model(execution.analysis)


@router.get("/analyses", response_model=list[MerchantAIAnalysisRead])
def list_analyses_endpoint(
    business_id: str | None = None,
    limit: int = Query(default=20, ge=1, le=50),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission(Permission.AI_ANALYSIS_READ)),
) -> list[AIAnalysisRead]:
    resolved = resolve_business_id(db, current_user, business_id)
    rows = list_analyses(db, business_id=resolved, limit=limit)
    return [to_merchant_read_model(row) for row in rows]


@router.get("/analyses/{analysis_id}", response_model=MerchantAIAnalysisRead)
def get_analysis_endpoint(
    analysis_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission(Permission.AI_ANALYSIS_READ)),
) -> AIAnalysisRead:
    business_ids = get_user_business_ids(db, current_user)
    for bid in business_ids:
        try:
            analysis = get_analysis(db, business_id=bid, analysis_id=analysis_id)
            return to_merchant_read_model(analysis)
        except AIAnalysisServiceError:
            continue
    raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Analyse introuvable.")


@router.get("/analyses/{analysis_id}/diagnostic", response_model=AIAnalysisRead)
def get_analysis_diagnostic_endpoint(
    analysis_id: str,
    business_id: str | None = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission(Permission.AUDIT_READ)),
) -> AIAnalysisRead:
    resolved = resolve_business_id(db, current_user, business_id)
    analysis = get_analysis(db, business_id=resolved, analysis_id=analysis_id)
    return to_read_model(analysis)
