"""SQLite database engine, session management, and initialization helpers."""

from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Generator

from sqlalchemy import create_engine, event, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from config import get_settings

BACKEND_DIR = Path(__file__).resolve().parent.parent


class Base(DeclarativeBase):
    """Base class for all SQLAlchemy ORM models."""


def resolve_database_url(raw_url: str | None = None) -> str:
    """Resolve sqlite:/// and postgresql:// URLs safely (normalizing Neon/Render URLs for psycopg)."""
    url = (raw_url or get_settings().database_url).strip()
    if url.startswith("postgres://"):
        url = "postgresql+psycopg://" + url.removeprefix("postgres://")
    elif url.startswith("postgresql://"):
        url = "postgresql+psycopg://" + url.removeprefix("postgresql://")
    elif url.startswith("sqlite:///./"):
        rel = url.removeprefix("sqlite:///./")
        abs_path = (BACKEND_DIR / rel).resolve()
        abs_path.parent.mkdir(parents=True, exist_ok=True)
        return f"sqlite:///{abs_path.as_posix()}"
    elif url.startswith("sqlite:///") and not url.startswith("sqlite:///:memory:"):
        raw_path = url.removeprefix("sqlite:///")
        Path(raw_path).parent.mkdir(parents=True, exist_ok=True)
    return url


def _build_engine(db_url: str) -> Engine:
    if db_url.startswith("sqlite"):
        eng = create_engine(db_url, connect_args={"check_same_thread": False}, future=True)

        @event.listens_for(eng, "connect")
        def _set_sqlite_pragmas(dbapi_connection, _connection_record) -> None:
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON;")
            cursor.execute("PRAGMA journal_mode=WAL;")
            cursor.execute("PRAGMA synchronous=NORMAL;")
            cursor.execute("PRAGMA busy_timeout=5000;")
            cursor.close()

        return eng

    # Managed PostgreSQL (e.g. Neon serverless scale-to-zero): enable pre-ping and bounded pooling.
    return create_engine(
        db_url,
        pool_pre_ping=True,
        pool_recycle=300,
        pool_size=5,
        max_overflow=5,
        future=True,
    )


engine: Engine = _build_engine(resolve_database_url())
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)


def configure_database(db_url: str) -> None:
    """Reconfigure engine and SessionLocal (used in isolated tests)."""
    global engine, SessionLocal
    engine.dispose()
    engine = _build_engine(resolve_database_url(db_url))
    SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)


def _ensure_sqlite_columns() -> None:
    """Safely add Phase 4-8 nullable/default columns & indexes to existing SQLite databases without losing data."""
    if not str(engine.url).startswith("sqlite"):
        return
    task_columns = {
        "owner_id": "VARCHAR(64)",
        "tenant_id": "VARCHAR(64) NOT NULL DEFAULT 'default'",
        "selected_agents": "JSON",
        "selected_tools": "JSON",
        "research_sources": "JSON",
        "analysis_results": "JSON",
        "charts_metadata": "JSON",
        "verification_result": "JSON",
        "model_usage": "JSON",
        "workflow_state": "JSON",
        "approval_reason": "TEXT",
    }
    tool_exec_columns = {
        "transport": "VARCHAR(32) NOT NULL DEFAULT 'local'",
        "risk_level": "VARCHAR(16) NOT NULL DEFAULT 'low'",
        "approval_status": "VARCHAR(32)",
    }
    ownership_tables = (
        "uploaded_files",
        "generated_reports",
        "approval_requests",
        "audit_logs",
    )
    with engine.begin() as conn:
        rows = conn.execute(text("PRAGMA table_info(tasks)")).fetchall()
        existing_tasks = {row[1] for row in rows}
        for col_name, col_type in task_columns.items():
            if col_name not in existing_tasks:
                conn.execute(text(f"ALTER TABLE tasks ADD COLUMN {col_name} {col_type}"))

        te_rows = conn.execute(text("PRAGMA table_info(tool_executions)")).fetchall()
        existing_te = {row[1] for row in te_rows}
        for col_name, col_type in tool_exec_columns.items():
            if col_name not in existing_te:
                conn.execute(text(f"ALTER TABLE tool_executions ADD COLUMN {col_name} {col_type}"))

        for tbl in ownership_tables:
            tbl_rows = conn.execute(text(f"PRAGMA table_info({tbl})")).fetchall()
            existing_cols = {row[1] for row in tbl_rows}
            if "owner_id" not in existing_cols:
                conn.execute(text(f"ALTER TABLE {tbl} ADD COLUMN owner_id VARCHAR(64)"))
            if "tenant_id" not in existing_cols:
                conn.execute(text(f"ALTER TABLE {tbl} ADD COLUMN tenant_id VARCHAR(64) NOT NULL DEFAULT 'default'"))

        # Performance indexes for tenant/owner filtering
        for tbl in ("tasks", *ownership_tables):
            conn.execute(text(f"CREATE INDEX IF NOT EXISTS ix_{tbl}_owner_id ON {tbl} (owner_id)"))
            conn.execute(text(f"CREATE INDEX IF NOT EXISTS ix_{tbl}_tenant_id ON {tbl} (tenant_id)"))


def init_db() -> None:
    """Create database tables and seed default application settings if absent."""
    from database import models  # noqa: F401

    Base.metadata.create_all(bind=engine)
    _ensure_sqlite_columns()

    settings = get_settings()
    defaults = [
        ("execution_mode", "demo" if settings.is_demo_mode else "live", "Active orchestration mode"),
        ("human_approval_required", str(settings.enable_human_approval).lower(), "Require operator approval before external actions"),
        ("max_upload_size_mb", str(settings.max_upload_size_mb), "Maximum allowed upload file size in MB"),
        ("allowed_upload_extensions", settings.allowed_upload_extensions, "Permitted file extensions"),
    ]
    with SessionLocal() as db:
        for key, value, desc in defaults:
            existing = db.get(models.ApplicationSetting, key)
            if existing is None:
                db.add(
                    models.ApplicationSetting(
                        key=key,
                        value=value,
                        description=desc,
                        updated_at=datetime.now(timezone.utc),
                    )
                )
        db.commit()


def get_db() -> Generator[Session, None, None]:
    """FastAPI dependency yielding a database session with safe rollback/close."""
    db = SessionLocal()
    try:
        yield db
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


@contextmanager
def db_session_scope() -> Generator[Session, None, None]:
    """Context manager for background workers outside FastAPI request lifecycle."""
    db = SessionLocal()
    try:
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()
