"""Secure file upload routes."""

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, status
from sqlalchemy import desc
from sqlalchemy.orm import Session

from database.models import UploadedFile, User
from database.session import get_db
from models.schemas import UploadListResponse, UploadOut
from services.auth import assert_resource_access, get_current_user, require_roles
from services.logging_config import logger
from services.storage import get_upload_root, resolve_safe_path, save_validated_upload

router = APIRouter(prefix="/api/uploads", tags=["uploads"])


@router.post("", response_model=UploadOut, status_code=status.HTTP_201_CREATED)
async def upload_file(
    file: UploadFile = File(...),
    current_user: User = Depends(require_roles("admin", "operator")),
    db: Session = Depends(get_db),
) -> UploadOut:
    """Validate and store an uploaded CSV/text/markdown/JSON file owned by current user."""
    (
        upload_id,
        original_name,
        stored_filename,
        content_type,
        extension,
        size_bytes,
        sha256,
        preview_lines,
    ) = await save_validated_upload(file)

    record = UploadedFile(
        id=upload_id,
        owner_id=current_user.id,
        tenant_id=current_user.tenant_id,
        original_filename=original_name,
        stored_filename=stored_filename,
        content_type=content_type,
        extension=extension,
        size_bytes=size_bytes,
        sha256=sha256,
        preview_lines=preview_lines,
    )
    db.add(record)
    db.commit()
    db.refresh(record)
    logger.info("Stored upload %s (%s, %d bytes)", upload_id, original_name, size_bytes)
    return UploadOut.model_validate(record)


@router.get("", response_model=UploadListResponse)
def list_uploads(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> UploadListResponse:
    """List persisted uploaded files scoped to user tenant & ownership ordered newest first."""
    query = db.query(UploadedFile).filter(UploadedFile.tenant_id == current_user.tenant_id)
    if current_user.role != "admin":
        query = query.filter((UploadedFile.owner_id == current_user.id) | (UploadedFile.owner_id.is_(None)))
    rows = query.order_by(desc(UploadedFile.created_at)).all()
    return UploadListResponse(
        uploads=[UploadOut.model_validate(r) for r in rows],
        total=len(rows),
    )


@router.delete("/{upload_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_upload(
    upload_id: str,
    current_user: User = Depends(require_roles("admin", "operator")),
    db: Session = Depends(get_db),
) -> None:
    """Remove upload metadata and safely delete file from disk after ownership verification."""
    record = db.get(UploadedFile, upload_id)
    if record is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Upload not found.")
    assert_resource_access(
        current_user,
        owner_id=record.owner_id,
        tenant_id=record.tenant_id,
        allow_legacy_unowned=False,
        resource_label="upload",
    )

    target = resolve_safe_path(get_upload_root(), record.stored_filename)
    db.delete(record)
    db.commit()
    if target.exists():
        target.unlink(missing_ok=True)
