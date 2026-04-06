from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.api.deps import get_admin_user
from app.db.session import get_db
from app.models.system_settings import SystemSettings
from app.models.user import User
from app.schemas.settings import SystemSettingsOut, SystemSettingsUpdate


router = APIRouter(prefix="/admin/settings", tags=["admin"])


@router.get("", response_model=SystemSettingsOut)
def get_settings(
    _: User = Depends(get_admin_user),
    db: Session = Depends(get_db),
) -> SystemSettings:
    settings_row = db.get(SystemSettings, 1)
    if settings_row is None:
        settings_row = SystemSettings(id=1)
        db.add(settings_row)
        db.flush()
        db.refresh(settings_row)
    return settings_row


@router.put("", response_model=SystemSettingsOut)
def update_settings(
    payload: SystemSettingsUpdate,
    _: User = Depends(get_admin_user),
    db: Session = Depends(get_db),
) -> SystemSettings:
    settings_row = db.get(SystemSettings, 1)
    if settings_row is None:
        settings_row = SystemSettings(id=1)
        db.add(settings_row)

    settings_row.openrouter_api_key = payload.openrouter_api_key
    settings_row.openrouter_model = payload.openrouter_model

    try:
        db.flush()
    except Exception as exc:
        raise HTTPException(status_code=400, detail="Failed to update system settings") from exc

    db.refresh(settings_row)
    return settings_row
