from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.api.deps import get_db, require_permission
from app.core.rbac import Permission
from app.models.merchant import User
from app.schemas.financial_analysis import AIAnalysisRead
from app.services.authorization_service import get_user_business_ids, resolve_business_id
from app.services.financial_analysis_service import get_analysis, list_analyses, to_read_model

router = APIRouter(prefix="/api/admin/ai-analyses", tags=["admin-ai-analyses"])


@router.get("", response_model=list[AIAnalysisRead])
def list_admin_ai_analyses(
    business_id: str | None = Query(default=None),
    limit: int = Query(default=20, ge=1, le=50),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission(Permission.ADMIN_DASHBOARD_READ)),
) -> list[AIAnalysisRead]:
    if business_id is None:
        business_ids = get_user_business_ids(db, current_user)
    else:
        resolved = resolve_business_id(db, current_user, business_id)
        business_ids = [resolved]
    rows = []
    for bid in business_ids:
        rows.extend(list_analyses(db, business_id=bid, limit=limit))
    return [to_read_model(row) for row in rows]


@router.get("/{analysis_id}", response_model=AIAnalysisRead)
def get_admin_ai_analysis(
    analysis_id: str,
    business_id: str | None = Query(default=None),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission(Permission.ADMIN_DASHBOARD_READ)),
) -> AIAnalysisRead:
    if business_id is None:
        business_ids = get_user_business_ids(db, current_user)
    else:
        business_ids = [resolve_business_id(db, current_user, business_id)]
    for bid in business_ids:
        try:
            analysis = get_analysis(db, business_id=bid, analysis_id=analysis_id)
            return to_read_model(analysis)
        except Exception:
            continue
    raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Analyse introuvable.")
