"""AI agent and allowlisted tool catalog endpoints with runtime stats and MCP status."""

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from config import get_settings
from database.models import Task, ToolExecution, User
from database.session import get_db
from models.schemas import AgentRegistryResponse
from services.agent_registry import list_agent_definitions
from services.auth import get_current_user
from services.mcp_service import mcp_service
from tools import tool_registry

router = APIRouter(prefix="/api", tags=["agents"])


@router.get("/agents", response_model=AgentRegistryResponse)
def get_agents(_current_user: User = Depends(get_current_user)) -> AgentRegistryResponse:
    """Return the five specialized agents reflecting active live LangGraph vs demo status."""
    settings = get_settings()
    live_enabled = not settings.is_demo_mode
    return AgentRegistryResponse(
        agents=list_agent_definitions(live_ai_enabled=live_enabled),
        execution_mode="live" if live_enabled else "demo",
        note=(
            f"Live LangGraph orchestration active on Gemini ({settings.gemini_model}). Demo fallback remains available."
            if live_enabled
            else "Demo mode active. Configure GEMINI_API_KEY and DEMO_MODE=false for live LangGraph execution."
        ),
    )


@router.get("/tools")
def get_tools(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    """Return allowlisted tool definitions, schemas, risk levels, MCP status, and scoped DB runtime metrics."""
    mcp_status = mcp_service.get_status()
    tools = tool_registry.list_tools(mcp_status=mcp_status)

    query = db.query(
        ToolExecution.tool_name,
        ToolExecution.status,
        ToolExecution.duration_ms,
    ).join(Task, ToolExecution.task_id == Task.id).filter(Task.tenant_id == current_user.tenant_id)
    if current_user.role != "admin":
        query = query.filter((Task.owner_id == current_user.id) | (Task.owner_id.is_(None)))
    rows = query.all()
    stats_map: dict[str, dict] = {}
    for row in rows:
        bucket = stats_map.setdefault(
            row.tool_name,
            {"total": 0, "success": 0, "failed": 0, "durations": []},
        )
        if row.status in {"completed", "failed"}:
            bucket["total"] += 1
        if row.status == "completed":
            bucket["success"] += 1
        elif row.status == "failed":
            bucket["failed"] += 1
        if row.duration_ms is not None:
            bucket["durations"].append(row.duration_ms)

    for t in tools:
        st = stats_map.get(t["name"], {"total": 0, "success": 0, "failed": 0, "durations": []})
        durs = st["durations"]
        t["success_count"] = st["success"]
        t["failure_count"] = st["failed"]
        t["total_executions"] = st["total"]
        t["avg_duration_ms"] = round(sum(durs) / len(durs), 1) if durs else None

    return {
        "tools": tools,
        "total": len(tools),
        "mcp": {
            "enabled": mcp_status["enabled"],
            "connected": mcp_status["connected"],
            "status": mcp_status["status"],
            "transport": mcp_status["transport"],
            "fallback_active": mcp_status["fallback_active"],
        },
    }
