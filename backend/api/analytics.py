"""Real database-backed analytics endpoints (zero fabricated metrics)."""

from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from database.models import Task, User
from database.session import get_db
from models.schemas import AnalyticsOut, CategoryMetricPoint, DailyMetricPoint
from services.agent_registry import AGENT_CATALOG
from services.auth import get_current_user

router = APIRouter(prefix="/api", tags=["analytics"])

CATEGORIES = ["Research", "Data Analysis", "Report Generation", "Project Planning"]


@router.get("/analytics", response_model=AnalyticsOut)
def get_analytics(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> AnalyticsOut:
    """Compute real execution metrics directly from tenant/owner-scoped SQLite task records."""
    query = db.query(
        Task.execution_mode,
        Task.status,
        Task.category,
        Task.duration_seconds,
        Task.created_at,
    ).filter(Task.tenant_id == current_user.tenant_id)
    if current_user.role != "admin":
        query = query.filter((Task.owner_id == current_user.id) | (Task.owner_id.is_(None)))
    tasks = query.all()

    total_tasks = len(tasks)
    demo_tasks = sum(1 for t in tasks if t.execution_mode == "demo")
    live_tasks = sum(1 for t in tasks if t.execution_mode == "live")
    running_tasks = sum(1 for t in tasks if t.status in {"pending", "running"})
    completed_tasks = sum(1 for t in tasks if t.status == "completed")
    failed_tasks = sum(1 for t in tasks if t.status == "failed")
    cancelled_tasks = sum(1 for t in tasks if t.status == "cancelled")

    durations = [
        t.duration_seconds
        for t in tasks
        if t.status == "completed" and t.duration_seconds is not None
    ]
    avg_duration = round(sum(durations) / len(durations), 2) if durations else None

    finished_count = completed_tasks + failed_tasks
    success_rate = round((completed_tasks / finished_count) * 100, 1) if finished_count > 0 else None

    # Last 7 days breakdown anchored to UTC today
    today = datetime.now(timezone.utc).date()
    day_buckets = {
        (today - timedelta(days=offset)).strftime("%Y-%m-%d"): {
            "day": (today - timedelta(days=offset)).strftime("%a"),
            "demo": 0,
            "live": 0,
        }
        for offset in range(6, -1, -1)
    }

    for t in tasks:
        key = t.created_at.strftime("%Y-%m-%d")
        if key in day_buckets:
            if t.execution_mode == "live":
                day_buckets[key]["live"] += 1
            else:
                day_buckets[key]["demo"] += 1

    daily_counts = [
        DailyMetricPoint(
            date=date_str,
            day=vals["day"],
            demo_tasks=vals["demo"],
            live_tasks=vals["live"],
            total_tasks=vals["demo"] + vals["live"],
        )
        for date_str, vals in day_buckets.items()
    ]

    cat_map = {cat: {"demo": 0, "live": 0} for cat in CATEGORIES}
    for t in tasks:
        bucket = cat_map.setdefault(t.category, {"demo": 0, "live": 0})
        if t.execution_mode == "live":
            bucket["live"] += 1
        else:
            bucket["demo"] += 1

    category_distribution = [
        CategoryMetricPoint(
            category=cat,
            demo_count=counts["demo"],
            live_count=counts["live"],
            total_count=counts["demo"] + counts["live"],
        )
        for cat, counts in cat_map.items()
    ]

    return AnalyticsOut(
        total_agents=len(AGENT_CATALOG),
        total_tasks=total_tasks,
        demo_tasks=demo_tasks,
        live_tasks=live_tasks,
        running_tasks=running_tasks,
        completed_tasks=completed_tasks,
        failed_tasks=failed_tasks,
        cancelled_tasks=cancelled_tasks,
        avg_execution_seconds=avg_duration,
        success_rate=success_rate,
        daily_counts=daily_counts,
        category_distribution=category_distribution,
    )
