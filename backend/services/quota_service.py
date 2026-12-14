"""Atomic persistent daily quota enforcement for live AI task executions."""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session

from database.models import DailyLiveQuota, utc_now


def _utc_today_str() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")


def _ensure_today_row(db: Session, today: str) -> None:
    bind = db.get_bind()
    dialect = bind.dialect.name if bind is not None else "sqlite"
    values = {"quota_date": today, "used_count": 0, "updated_at": utc_now()}
    if dialect == "postgresql":
        stmt = pg_insert(DailyLiveQuota).values(**values).on_conflict_do_nothing(index_elements=["quota_date"])
        db.execute(stmt)
    elif dialect == "sqlite":
        stmt = sqlite_insert(DailyLiveQuota).values(**values).on_conflict_do_nothing(index_elements=["quota_date"])
        db.execute(stmt)
    else:
        if db.get(DailyLiveQuota, today) is None:
            db.add(DailyLiveQuota(**values))
            db.flush()


def consume_daily_live_quota(db: Session, limit: int) -> tuple[bool, int, int]:
    """Atomically reserve one live task slot for today's UTC date.

    Returns ``(allowed, used_count, remaining_count)``. Does not commit on its own
    when inside a larger transaction; callers commit or rollback together with the task.
    """
    safe_limit = max(1, int(limit))
    today = _utc_today_str()
    _ensure_today_row(db, today)

    stmt = (
        update(DailyLiveQuota)
        .where(DailyLiveQuota.quota_date == today, DailyLiveQuota.used_count < safe_limit)
        .values(used_count=DailyLiveQuota.used_count + 1, updated_at=utc_now())
    )
    res = db.execute(stmt)
    if (res.rowcount or 0) == 0:
        row = db.get(DailyLiveQuota, today)
        used = int(row.used_count if row is not None else safe_limit)
        return False, used, max(0, safe_limit - used)

    db.flush()
    row = db.get(DailyLiveQuota, today)
    if row is not None:
        db.refresh(row)
        used = int(row.used_count)
    else:
        used = 1
    return True, used, max(0, safe_limit - used)


def get_daily_live_quota_status(db: Session, limit: int) -> dict[str, int | str]:
    """Return current UTC daily live quota usage without incrementing."""
    safe_limit = max(1, int(limit))
    today = _utc_today_str()
    row = db.get(DailyLiveQuota, today)
    used = int(row.used_count) if row is not None else 0
    return {
        "quota_date": today,
        "used": used,
        "limit": safe_limit,
        "remaining": max(0, safe_limit - used),
    }
