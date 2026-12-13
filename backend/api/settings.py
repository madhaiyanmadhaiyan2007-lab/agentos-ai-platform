"""Authenticated application settings endpoints (non-secret persisted settings only)."""

from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from database.models import ApplicationSetting, AuditLog, User
from database.session import get_db
from models.schemas import SettingOut, SettingUpdateRequest
from services.auth import get_current_user, require_roles

router = APIRouter(prefix="/api/settings", tags=["settings"])

EDITABLE_SETTING_KEYS = {
    "human_approval_required",
    "execution_mode",
}


@router.get("")
def list_settings(
    _current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    """List non-secret application settings."""
    rows = db.query(ApplicationSetting).order_by(ApplicationSetting.key).all()
    return {"settings": [SettingOut.model_validate(r) for r in rows]}


@router.patch("/{key}", response_model=SettingOut)
def update_setting(
    key: str,
    payload: SettingUpdateRequest,
    current_user: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
) -> SettingOut:
    """Admin-only update of non-secret persisted application policy settings."""
    if key not in EDITABLE_SETTING_KEYS:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Setting '{key}' cannot be modified via API.",
        )
    row = db.get(ApplicationSetting, key)
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Setting not found.")

    val = payload.value.strip().lower()
    if key == "human_approval_required" and val not in {"true", "false"}:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Value must be 'true' or 'false'.")
    if key == "execution_mode" and val not in {"demo", "live"}:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Value must be 'demo' or 'live'.")

    row.value = val
    row.updated_at = datetime.now(timezone.utc)
    db.add(
        AuditLog(
            owner_id=current_user.id,
            tenant_id=current_user.tenant_id,
            task_id=None,
            event_type="settings_updated",
            actor=current_user.email,
            target=key,
            risk_level="medium",
            details={"value": val},
        )
    )
    db.commit()
    db.refresh(row)
    return SettingOut.model_validate(row)
