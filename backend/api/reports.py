"""Report listing, chart asset serving, and secure PDF/XLSX/Markdown download endpoints."""

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import FileResponse
from sqlalchemy import desc
from sqlalchemy.orm import Session

from database.models import GeneratedReport, User
from database.session import get_db
from models.schemas import ReportListResponse, ReportSummaryOut
from services.auth import assert_resource_access, get_current_user
from services.storage import get_output_root, resolve_safe_path

router = APIRouter(prefix="/api/reports", tags=["reports"])

MEDIA_TYPES = {
    ".pdf": "application/pdf",
    ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    ".md": "text/markdown; charset=utf-8",
}


def _to_report_out(row: GeneratedReport) -> ReportSummaryOut:
    return ReportSummaryOut(
        id=row.id,
        task_id=row.task_id,
        title=row.title,
        category=row.category,
        format=row.format,
        file_name=row.file_name,
        summary=row.summary,
        sections=row.sections,
        is_demo=row.is_demo,
        is_unverified="[Unverified Draft]" in (row.title or ""),
        size_bytes=row.size_bytes,
        created_at=row.created_at,
        download_url=f"/api/reports/{row.id}/download",
    )


@router.get("", response_model=ReportListResponse)
def list_reports(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ReportListResponse:
    """List persisted report artifacts scoped to user tenant & ownership ordered newest first."""
    query = db.query(GeneratedReport).filter(GeneratedReport.tenant_id == current_user.tenant_id)
    if current_user.role != "admin":
        query = query.filter((GeneratedReport.owner_id == current_user.id) | (GeneratedReport.owner_id.is_(None)))
    rows = query.order_by(desc(GeneratedReport.created_at)).all()
    return ReportListResponse(reports=[_to_report_out(r) for r in rows], total=len(rows))


@router.get("/charts/{file_name}")
def get_chart_image(
    file_name: str,
    _current_user: User = Depends(get_current_user),
) -> FileResponse:
    """Safely serve a generated Matplotlib chart PNG image to authenticated workspace users."""
    charts_dir = (get_output_root() / "charts").resolve()
    file_path = resolve_safe_path(charts_dir, file_name)
    if file_path.suffix.lower() != ".png" or not file_path.exists() or not file_path.is_file():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Chart image not found.")
    return FileResponse(
        path=str(file_path),
        media_type="image/png",
        headers={"X-Content-Type-Options": "nosniff", "Cache-Control": "private, max-age=300"},
    )


def build_report_file_response(file_name: str, *, inline: bool = False) -> FileResponse:
    """Validate storage path & extension and return a security-hardened FileResponse."""
    file_path = resolve_safe_path(get_output_root(), file_name)
    ext = file_path.suffix.lower()
    if ext not in MEDIA_TYPES:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Report file type is not permitted.")
    if not file_path.exists() or not file_path.is_file():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Report artifact file missing from storage.",
        )

    media_type = MEDIA_TYPES[ext]
    headers = {
        "X-Content-Type-Options": "nosniff",
        "Cache-Control": "private, no-store",
    }
    disposition = "attachment"
    if inline and ext == ".pdf":
        disposition = "inline"
        headers["X-Frame-Options"] = "SAMEORIGIN"

    return FileResponse(
        path=str(file_path),
        filename=file_name,
        media_type=media_type,
        content_disposition_type=disposition,
        headers=headers,
    )


@router.get("/{report_id}/download")
def download_report(
    report_id: str,
    inline: bool = False,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> FileResponse:
    """Safely stream an authorized PDF, Excel, or Markdown report artifact."""
    row = db.get(GeneratedReport, report_id)
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Report not found.")
    assert_resource_access(
        current_user,
        owner_id=row.owner_id,
        tenant_id=row.tenant_id,
        allow_legacy_unowned=True,
        resource_label="report",
    )
    return build_report_file_response(row.file_name, inline=inline)
