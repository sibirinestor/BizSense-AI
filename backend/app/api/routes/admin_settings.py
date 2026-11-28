import json
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app.api.deps import get_db, require_admin_permission
from app.core.config import get_settings
from app.core.rbac import Permission
from app.models.admin import PlatformSetting
from app.services.audit_service import record_audit

router = APIRouter(prefix="/api/admin/settings", tags=["admin-settings"])

# Clés autorisées : aucune ne contient de secret d'environnement.
ALLOWED_KEYS: dict[str, type] = {
    "platform.name": str,
    "support.email": str,
    "support.phone": str,
    "default.currency": str,
    "default.timezone": str,
    "default.locale": str,
    "privacy.contact_email": str,
    "terms.version": str,
    "maintenance.enabled": bool,
}


def _defaults() -> dict[str, Any]:
    settings = get_settings()
    return {
        "platform.name": settings.app_name,
        "support.email": settings.privacy_contact_email or "",
        "support.phone": "",
        "default.currency": settings.default_currency,
        "default.timezone": settings.default_timezone,
        "default.locale": "fr",
        "privacy.contact_email": settings.privacy_contact_email or "",
        "terms.version": "2026-11-25",
        "maintenance.enabled": False,
    }


class SettingUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    key: str = Field(..., min_length=3, max_length=64)
    value: str | bool | int | float | None = None


@router.get("")
def get_platform_settings(
    _admin=Depends(require_admin_permission(Permission.ADMIN_SETTINGS_READ)),
    db: Session = Depends(get_db),
):
    values = _defaults()
    stored = db.query(PlatformSetting).all()
    for row in stored:
        if row.key in ALLOWED_KEYS:
            try:
                values[row.key] = json.loads(row.value_json)
            except (TypeError, ValueError):
                continue
    return {
        "settings": values,
        "allowed_keys": sorted(ALLOWED_KEYS),
        "note": "Les secrets restent gérés par les variables d’environnement du déploiement.",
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
    if not isinstance(payload.value, expected):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Value must be {expected.__name__}",
        )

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
    return {"key": payload.key, "value": payload.value, "version": row.version}
