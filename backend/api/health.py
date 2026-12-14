"""Health check routes for service, database, and Gemini AI status."""

from datetime import datetime, timezone

from fastapi import APIRouter, Depends
from sqlalchemy import text
from sqlalchemy.orm import Session

from config import get_settings
from database.session import get_db
from models.schemas import HealthResponse

router = APIRouter(prefix="/api", tags=["health"])


@router.get("/health", response_model=HealthResponse)
def health_check(db: Session = Depends(get_db)) -> HealthResponse:
    """Return service status, DB health, and Gemini/LangGraph mode without exposing secrets."""
    settings = get_settings()
    db_status = "ok"
    try:
        db.execute(text("SELECT 1"))
    except Exception:
        db_status = "error"

    return HealthResponse(
        status="ok" if db_status == "ok" else "degraded",
        service=settings.app_name,
        environment=settings.app_env,
        mode="demo" if settings.is_demo_mode else "live",
        database=db_status,
        gemini_configured=settings.has_gemini_key,
        gemini_model=settings.gemini_model,
        langgraph_enabled=True,
        mcp_enabled=settings.effective_mcp_enabled,
        timestamp=datetime.now(timezone.utc),
    )
