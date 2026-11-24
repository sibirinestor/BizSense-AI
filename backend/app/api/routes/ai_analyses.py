from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, Response, status
from sqlalchemy.orm import Session

from app.api.deps import get_db, require_permission
from app.core.rbac import Permission
from app.models.merchant import User
from app.schemas.financial_analysis import AIAnalysisCreateRequest, AIAnalysisRead
from app.services.authorization_service import get_user_business_ids, require_business_access
from app.services.financial_analysis_service import (
    AIAnalysisServiceError,
    explain_reconciliation,
    get_analysis,
    list_analyses,
    to_read_model,
)

router = APIRouter(prefix="/api/ai", tags=["ai-analyses"])


def _resolve_business_id(db: Session, current_user: User, business_id: str | None) -> str:
    if business_id:
        require_business_access(db, current_user, business_id)
        return business_id
    business_ids = get_user_business_ids(db, current_user)
    if not business_ids:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Business not found")
    return business_ids[0]


@router.post(
    "/explain-reconciliation",
    response_model=AIAnalysisRead,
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
    resolved = _resolve_business_id(db, current_user, business_id)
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
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    except Exception:
        db.rollback()
        raise

    if execution.replayed:
        response.status_code = status.HTTP_200_OK
    return to_read_model(execution.analysis)


@router.get("/analyses", response_model=list[AIAnalysisRead])
def list_analyses_endpoint(
    business_id: str | None = None,
    limit: int = Query(default=20, ge=1, le=50),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission(Permission.AI_ANALYSIS_READ)),
) -> list[AIAnalysisRead]:
    resolved = _resolve_business_id(db, current_user, business_id)
    rows = list_analyses(db, business_id=resolved, limit=limit)
    return [to_read_model(row) for row in rows]


@router.get("/analyses/{analysis_id}", response_model=AIAnalysisRead)
def get_analysis_endpoint(
    analysis_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission(Permission.AI_ANALYSIS_READ)),
) -> AIAnalysisRead:
    business_ids = get_user_business_ids(db, current_user)
    for bid in business_ids:
        try:
            analysis = get_analysis(db, business_id=bid, analysis_id=analysis_id)
            return to_read_model(analysis)
        except AIAnalysisServiceError:
            continue
    raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Analyse introuvable.")
