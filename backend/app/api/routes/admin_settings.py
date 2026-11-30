import json

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app.api.deps import get_db, require_admin_permission
from app.core.rbac import Permission
from app.models.admin import PlatformSetting
from app.services.audit_service import record_audit
from app.services import platform_settings_service as settings_service

router = APIRouter(prefix="/api/admin/settings", tags=["admin-settings"])

# Conservé comme alias public : aucune clé ne contient de secret d'environnement.
ALLOWED_KEYS: dict[str, type] = settings_service.ALLOWED_KEYS


class SettingUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    key: str = Field(..., min_length=3, max_length=64)
    value: str | bool | int | float | None = None


@router.get("")
def get_platform_settings(
    _admin=Depends(require_admin_permission(Permission.ADMIN_SETTINGS_READ)),
    db: Session = Depends(get_db),
):
    """Valeurs effectivement lues par l'application.

    ``scopes`` indique pour chaque clé si elle agit sur le runtime, si elle est
    en lecture seule (preuve de consentement) ou si elle dépend de
    l'environnement. L'interface n'affiche donc plus de réglage décoratif.
    """
    return {
        "settings": settings_service.read_settings(db),
        "allowed_keys": sorted(ALLOWED_KEYS),
        "read_only_keys": sorted(settings_service.READ_ONLY_KEYS),
        "scopes": dict(settings_service.KEY_SCOPES),
        "note": (
            "Ces paramètres sont lus par le backend (application, valeurs par défaut, "
            "maintenance). Les secrets, clés API et URLs d'infrastructure restent gérés "
            "exclusivement par les variables d'environnement du déploiement."
        ),
    }


@router.patch("")
def update_platform_setting(
    payload: SettingUpdateRequest,
    request: Request,
    admin=Depends(require_admin_permission(Permission.ADMIN_SETTINGS_WRITE)),
    db: Session = Depends(get_db),
):
    expected = ALLOWED_KEYS.get(payload.key)
    if expected is None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Setting key not allowed")
    if payload.key in settings_service.READ_ONLY_KEYS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="This setting is read-only (consent evidence)",
        )
    if not isinstance(payload.value, expected):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Value must be {expected.__name__}",
        )
    if payload.key == "default.currency":
        currency = str(payload.value).strip().upper()
        if not currency or len(currency) > 8:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Invalid currency code",
            )
        payload.value = currency
    if payload.key == "default.locale":
        if str(payload.value).strip().lower() not in {"fr", "en"}:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Only fr and en are available as default locale",
            )
        payload.value = str(payload.value).strip().lower()
    if payload.key == "default.timezone":
        from zoneinfo import ZoneInfo

        try:
            ZoneInfo(str(payload.value).strip())
        except Exception as exc:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Invalid timezone",
            ) from exc

    row = db.get(PlatformSetting, payload.key)
    if row is None:
        row = PlatformSetting(key=payload.key, value_json=json.dumps(payload.value), version=1)
        db.add(row)
    else:
        row.value_json = json.dumps(payload.value)
        row.version += 1
    row.updated_by_user_id = admin.id
    db.flush()
    record_audit(
        db,
        action="admin.settings.updated",
        resource_type="platform_setting",
        resource_id=payload.key,
        actor=admin,
        request=request,
        metadata={"key": payload.key, "version": row.version},
    )
    db.commit()
    settings_service.invalidate_cache()
    return {"key": payload.key, "value": payload.value, "version": row.version}
